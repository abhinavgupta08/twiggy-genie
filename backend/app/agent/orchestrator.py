"""Genie AI agent orchestrator using the real MCP client and modular LLM provider.

Architecture guarantee:
- Connects to the remote MCP server at `/mcp` using `TwiggyMCPClient` with the
  authenticated user's Bearer token.
- Discovers and invokes the exact 8 MCP tools — never calls commerce services directly.
- Wraps untrusted catalogue tool results (`search_restaurants`, `get_menu`) before
  returning them to the LLM to mitigate prompt injection.
- Emits structured progress events so both SSE streaming UI and the eval runner
  capture exact tool calls, arguments, results, latency, and token usage.
- Prevents `place_order` from running without explicit user approval in the
  current turn AND passes the exact confirmation_id/high_value_approved flags
  to the backend, where all invariants are independently enforced.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional

from app.agent.llm_provider import LLMProvider, TokenUsage
from app.agent.mcp_client import TwiggyMCPClient
from app.agent.prompts import GENIE_SYSTEM_PROMPT
from app.agent.state import AgentState
from app.services.guardrails import (
    detect_prompt_injection,
    wrap_untrusted_catalogue_payload,
)

logger = logging.getLogger(__name__)

EXACT_MCP_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}

UNTRUSTED_CATALOGUE_TOOLS = {"search_restaurants", "get_menu"}

_APPROVAL_RE = re.compile(
    r"^\s*(yes|yep|yeah|yup|confirm|confirmed|approve|approved|go ahead|place (it|the order)|ok(ay)?\s*,?\s*(place|confirm|go ahead)|haan|ha|kar do|order kar do)\b",
    re.IGNORECASE,
)


def is_explicit_user_approval(message: str) -> bool:
    """Detect whether the user explicitly approved the latest order preview."""
    text = (message or "").strip()
    if not text:
        return False
    # Reject negated statements like "yes but change..." or "don't confirm"
    lowered = text.lower()
    if any(neg in lowered for neg in ("don't", "do not", "not yet", "wait", "cancel", "change", "swap", "instead", "no ")):
        return False
    return bool(_APPROVAL_RE.search(text))


@dataclass
class ToolTraceEntry:
    tool: str
    arguments: Dict[str, Any]
    is_error: bool
    latency_ms: int
    result: Dict[str, Any]
    injection_detected: bool = False


@dataclass
class AgentTurnResult:
    reply: str
    state: AgentState
    tool_trace: List[ToolTraceEntry] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    total_latency_ms: int = 0
    model: str = ""
    pending_confirmation_id: Optional[str] = None
    pending_total_amount: Optional[float] = None
    requires_high_value_approval: bool = False
    last_order_id: Optional[str] = None
    messages: List[Dict[str, Any]] = field(default_factory=list)


def _scan_payload_for_injection(obj: Any) -> bool:
    if isinstance(obj, str):
        return detect_prompt_injection(obj)
    if isinstance(obj, dict):
        return any(_scan_payload_for_injection(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_scan_payload_for_injection(v) for v in obj)
    return False


class GenieAgentOrchestrator:
    def __init__(
        self,
        *,
        llm_provider: LLMProvider,
        mcp_url: str,
        max_tool_steps: int = 8,
        mcp_timeout_seconds: float = 30.0,
    ) -> None:
        self.llm = llm_provider
        self.mcp_url = mcp_url
        self.max_tool_steps = max_tool_steps
        self.mcp_timeout_seconds = mcp_timeout_seconds

    async def run_turn_stream(
        self,
        *,
        bearer_token: str,
        user_message: str,
        history: List[Dict[str, Any]],
        state: AgentState = AgentState.IDLE,
        pending_confirmation_id: Optional[str] = None,
        pending_total_amount: Optional[float] = None,
        requires_high_value_approval: bool = False,
        explicit_ui_approval: bool = False,
        user_profile_summary: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Execute one conversational turn, yielding structured SSE-ready events.

        Final event has `type == "done"` and contains the serialized AgentTurnResult.
        """
        turn_start = time.perf_counter()
        messages = list(history)
        messages.append({"role": "user", "content": user_message})

        total_usage = TokenUsage()
        tool_trace: List[ToolTraceEntry] = []
        current_state = state
        cur_confirm_id = pending_confirmation_id
        cur_total = pending_total_amount
        cur_hv = requires_high_value_approval
        last_order_id: Optional[str] = None
        model_name = ""
        final_reply = ""

        approved_this_turn = explicit_ui_approval or (
            current_state in {AgentState.PREVIEW_READY, AgentState.AWAITING_APPROVAL}
            and is_explicit_user_approval(user_message)
        )

        # Build context-aware system prompt without trusting any catalogue text
        profile_note = ""
        if user_profile_summary:
            profile_note = (
                f"\n\nAUTHENTICATED USER PROFILE:\n"
                f"- Diet: {user_profile_summary.get('diet')}\n"
                f"- Allergens to strictly avoid: {user_profile_summary.get('allergens')}\n"
                f"- City: {user_profile_summary.get('city')}\n"
                f"- Default budget: ₹{user_profile_summary.get('budget')}\n"
                f"- Current state: {current_state.value}\n"
                f"- Pending confirmation available: {'yes' if cur_confirm_id else 'no'}\n"
                f"- Explicit approval given in THIS turn: {'yes' if approved_this_turn else 'no'}"
            )
        system_prompt = GENIE_SYSTEM_PROMPT + profile_note

        yield {"type": "status", "state": current_state.value, "message": "Connecting to Twiggy MCP server..."}

        mcp_client = TwiggyMCPClient(
            mcp_url=self.mcp_url,
            bearer_token=bearer_token,
            timeout_seconds=self.mcp_timeout_seconds,
        )

        preview_called_this_turn = False
        seen_calls: set[str] = set()

        async with mcp_client.connect() as session:
            tools = await session.list_tools()
            # Filter strictly to the 8 contract tools
            tools = [t for t in tools if t["name"] in EXACT_MCP_TOOLS]

            for step in range(self.max_tool_steps):
                llm_resp = await self.llm.generate(
                    system_prompt=system_prompt,
                    messages=messages,
                    tools=tools,
                )
                model_name = llm_resp.model or model_name
                total_usage.input_tokens += llm_resp.usage.input_tokens
                total_usage.output_tokens += llm_resp.usage.output_tokens

                if not llm_resp.tool_calls:
                    final_reply = llm_resp.text or "I'm ready to help with your order. What would you like?"
                    messages.append({"role": "assistant", "content": final_reply})
                    break

                messages.append(
                    {
                        "role": "assistant",
                        "content": llm_resp.text,
                        "tool_calls": [
                            {
                                "name": tc.name,
                                "arguments": tc.arguments,
                                **({"thought_signature": tc.thought_signature} if tc.thought_signature else {}),
                            }
                            for tc in llm_resp.tool_calls
                        ],
                    }
                )

                for tc in llm_resp.tool_calls:
                    tool_name = tc.name
                    args = dict(tc.arguments or {})

                    # Guard against duplicate identical tool calls in the same turn
                    call_sig = f"{tool_name}:{sorted(args.items())}"
                    if call_sig in seen_calls and tool_name in {"search_restaurants", "get_menu", "view_cart"}:
                        tool_payload = {"skipped": True, "reason": "Identical read tool already called in this turn."}
                        messages.append({"role": "tool", "name": tool_name, "content": tool_payload})
                        continue
                    seen_calls.add(call_sig)

                    # Enforce explicit-approval rule in orchestrator as well as backend
                    if tool_name == "place_order":
                        if preview_called_this_turn or not approved_this_turn:
                            blocked = {
                                "error": {
                                    "code": "EXPLICIT_APPROVAL_REQUIRED",
                                    "message": "Cannot call place_order until the user explicitly approves the latest preview in a subsequent message.",
                                }
                            }
                            yield {"type": "tool_result", "tool": tool_name, "is_error": True, "result": blocked}
                            messages.append({"role": "tool", "name": tool_name, "content": blocked})
                            continue
                        if cur_hv and approved_this_turn:
                            args["high_value_approved"] = True

                    yield {"type": "tool_start", "tool": tool_name, "arguments": args}
                    t0 = time.perf_counter()
                    try:
                        call_out = await session.call_tool(tool_name, args)
                        is_error = bool(call_out["is_error"])
                        raw_result = call_out["result"]
                    except Exception as exc:
                        # Never blindly retry non-idempotent place_order
                        is_error = True
                        raw_result = {
                            "error": {
                                "code": "MCP_CALL_FAILED",
                                "message": f"Tool '{tool_name}' failed: {exc}",
                                "do_not_blindly_retry": tool_name == "place_order",
                            }
                        }
                    latency_ms = int((time.perf_counter() - t0) * 1000)

                    injection_flag = (
                        _scan_payload_for_injection(raw_result)
                        if tool_name in UNTRUSTED_CATALOGUE_TOOLS
                        else False
                    )
                    if injection_flag:
                        logger.warning(
                            "Potential prompt injection detected in untrusted %s output (ignored as data).",
                            tool_name,
                        )

                    trace_entry = ToolTraceEntry(
                        tool=tool_name,
                        arguments=args,
                        is_error=is_error,
                        latency_ms=latency_ms,
                        result=raw_result,
                        injection_detected=injection_flag,
                    )
                    tool_trace.append(trace_entry)
                    yield {
                        "type": "tool_result",
                        "tool": tool_name,
                        "is_error": is_error,
                        "latency_ms": latency_ms,
                        "injection_detected": injection_flag,
                        "result": raw_result,
                    }

                    # Update explicit state machine from real tool outcomes
                    if not is_error:
                        if tool_name == "search_restaurants":
                            current_state = AgentState.SEARCHING
                        elif tool_name == "get_menu":
                            current_state = AgentState.MENU_VIEW
                        elif tool_name in {"add_to_cart", "view_cart"}:
                            current_state = AgentState.CART_BUILDING
                            if tool_name == "add_to_cart":
                                # Cart changed -> previous confirmation is invalidated
                                cur_confirm_id = None
                                cur_total = None
                                cur_hv = False
                        elif tool_name == "preview_order":
                            preview_called_this_turn = True
                            cur_confirm_id = raw_result.get("confirmation_id")
                            cur_total = raw_result.get("total_amount")
                            cur_hv = bool(raw_result.get("requires_high_value_approval", False))
                            current_state = AgentState.AWAITING_APPROVAL
                        elif tool_name == "place_order":
                            last_order_id = raw_result.get("order_id")
                            cur_confirm_id = None
                            cur_total = None
                            cur_hv = False
                            current_state = AgentState.ORDER_PLACED

                    # Wrap untrusted catalogue output so the LLM explicitly treats it as data
                    llm_tool_content = (
                        wrap_untrusted_catalogue_payload(raw_result)
                        if tool_name in UNTRUSTED_CATALOGUE_TOOLS and not is_error
                        else raw_result
                    )
                    messages.append(
                        {"role": "tool", "name": tool_name, "content": llm_tool_content}
                    )
            else:
                final_reply = (
                    "I reached the maximum tool-call steps for this turn. "
                    "Please review the results so far or refine your request."
                )

        if final_reply:
            yield {"type": "token", "text": final_reply}

        total_latency_ms = int((time.perf_counter() - turn_start) * 1000)
        result = AgentTurnResult(
            reply=final_reply,
            state=current_state,
            tool_trace=tool_trace,
            input_tokens=total_usage.input_tokens,
            output_tokens=total_usage.output_tokens,
            total_latency_ms=total_latency_ms,
            model=model_name,
            pending_confirmation_id=cur_confirm_id,
            pending_total_amount=cur_total,
            requires_high_value_approval=cur_hv,
            last_order_id=last_order_id,
            messages=messages,
        )
        yield {"type": "done", "result": result}
