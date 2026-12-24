"""Modular LLM provider abstraction with Gemini implementation.

Supports structured tool calling, bounded retries with exponential backoff,
timeouts, and real token usage reporting (never fabricating cost metrics).
"""

import asyncio
import base64
import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass
class ToolCallRequest:
    id: str
    name: str
    arguments: Dict[str, Any]
    thought_signature: Optional[str] = None  # base64-encoded bytes required by Gemini 3.x models


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: List[ToolCallRequest] = field(default_factory=list)
    usage: TokenUsage = field(default_factory=TokenUsage)
    model: str = ""
    raw_content: Any = None


class LLMProvider(ABC):
    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
    ) -> LLMResponse:
        """Send conversation history + tool schemas and return assistant text or tool calls."""


class GeminiProvider(LLMProvider):
    """Gemini provider backed by the official `google-genai` SDK."""

    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. Set it in backend/.env before invoking the Genie agent."
            )
        from google import genai
        from google.genai import types

        self._types = types
        self._client = genai.Client(api_key=settings.gemini_api_key)
        self._model = settings.gemini_model
        self._timeout = settings.llm_timeout_seconds
        self._max_retries = settings.llm_max_retries

    def _to_gemini_tools(self, tools: List[Dict[str, Any]]):
        declarations = []
        for tool in tools:
            declarations.append(
                self._types.FunctionDeclaration(
                    name=tool["name"],
                    description=tool.get("description", ""),
                    parameters_json_schema=tool.get("inputSchema") or {"type": "object", "properties": {}},
                )
            )
        return [self._types.Tool(function_declarations=declarations)] if declarations else None

    def _to_gemini_contents(self, messages: List[Dict[str, Any]]):
        contents = []
        for msg in messages:
            role = msg["role"]
            if role == "user":
                contents.append(
                    self._types.Content(
                        role="user",
                        parts=[self._types.Part.from_text(text=str(msg.get("content", "")))],
                    )
                )
            elif role == "assistant":
                parts = []
                if msg.get("content"):
                    parts.append(self._types.Part.from_text(text=str(msg["content"])))
                for tc in msg.get("tool_calls", []):
                    fc_kwargs: Dict[str, Any] = {
                        "function_call": self._types.FunctionCall(
                            name=tc["name"],
                            args=tc.get("arguments", {}),
                        )
                    }
                    sig_b64 = tc.get("thought_signature")
                    if sig_b64:
                        fc_kwargs["thought_signature"] = base64.b64decode(sig_b64.encode("ascii"))
                    parts.append(self._types.Part(**fc_kwargs))
                if parts:
                    contents.append(self._types.Content(role="model", parts=parts))
            elif role == "tool":
                payload = msg.get("content")
                if not isinstance(payload, dict):
                    try:
                        payload = json.loads(str(payload))
                    except Exception:
                        payload = {"result": str(payload)}
                contents.append(
                    self._types.Content(
                        role="user",
                        parts=[
                            self._types.Part.from_function_response(
                                name=msg["name"],
                                response=payload,
                            )
                        ],
                    )
                )
        return contents

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
    ) -> LLMResponse:
        config = self._types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=self._to_gemini_tools(tools),
            temperature=0.2,
        )
        contents = self._to_gemini_contents(messages)

        last_exc: Optional[Exception] = None
        for attempt in range(4):
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._client.models.generate_content,
                        model=self._model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=self._timeout,
                )
                break
            except Exception as exc:
                last_exc = exc
                err_text = str(exc)
                is_rate_limit = "429" in err_text or "RESOURCE_EXHAUSTED" in err_text
                max_attempts = max(self._max_retries + 1, 4 if is_rate_limit else self._max_retries + 1)
                if attempt + 1 >= max_attempts:
                    raise
                if is_rate_limit:
                    backoff = min(35.0, 10.0 * (attempt + 1))
                else:
                    backoff = min(4.0, 0.5 * (2**attempt))
                logger.warning(
                    "LLM call failed (attempt %d/%d, rate_limit=%s), retrying in %.1fs: %s",
                    attempt + 1,
                    max_attempts,
                    is_rate_limit,
                    backoff,
                    exc,
                )
                await asyncio.sleep(backoff)
        else:
            raise RuntimeError(f"LLM generation failed: {last_exc}")

        text_parts: List[str] = []
        tool_calls: List[ToolCallRequest] = []

        if response.candidates:
            candidate = response.candidates[0]
            content = getattr(candidate, "content", None)
            for idx, part in enumerate(getattr(content, "parts", None) or []):
                if getattr(part, "text", None):
                    text_parts.append(part.text)
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    raw_args = getattr(fc, "args", None) or {}
                    raw_sig = getattr(part, "thought_signature", None)
                    sig_b64 = base64.b64encode(raw_sig).decode("ascii") if raw_sig else None
                    tool_calls.append(
                        ToolCallRequest(
                            id=f"tc_{idx}_{fc.name}",
                            name=fc.name,
                            arguments=dict(raw_args),
                            thought_signature=sig_b64,
                        )
                    )

        usage_meta = getattr(response, "usage_metadata", None)
        usage = TokenUsage(
            input_tokens=int(getattr(usage_meta, "prompt_token_count", 0) or 0),
            output_tokens=int(getattr(usage_meta, "candidates_token_count", 0) or 0),
        )
        return LLMResponse(
            text="\n".join(text_parts).strip(),
            tool_calls=tool_calls,
            usage=usage,
            model=self._model,
            raw_content=response,
        )


def build_llm_provider(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider.strip().lower()
    if provider == "gemini":
        return GeminiProvider(settings)
    raise ValueError(
        f"Unsupported LLM_PROVIDER={settings.llm_provider!r}. Add an adapter in app/agent/llm_provider.py."
    )
