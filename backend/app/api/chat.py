"""Genie conversational chat API streaming SSE events from the real MCP-backed agent."""

import json
import logging
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.llm_provider import build_llm_provider
from app.agent.orchestrator import AgentTurnResult, GenieAgentOrchestrator
from app.agent.state import AgentState
from app.auth.deps import get_bearer_token, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import NotFoundError
from app.database.session import get_db
from app.models.base_entities import User
from app.models.commerce import ConversationSession

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    explicit_ui_approval: bool = False
    session_id: Optional[str] = None


class ChatSessionSummary(BaseModel):
    session_id: str
    title: str
    agent_state: str
    message_count: int
    updated_at: str


class ChatSessionResponse(BaseModel):
    session_id: str
    agent_state: str
    pending_confirmation_id: Optional[str] = None
    pending_total_amount: Optional[float] = None
    requires_high_value_approval: bool = False
    messages: List[Dict[str, Any]] = Field(default_factory=list)


def _session_title(messages: List[Dict[str, Any]]) -> str:
    for m in messages:
        if m.get("role") == "user" and isinstance(m.get("content"), str) and m["content"].strip():
            txt = m["content"].strip()
            return txt[:55] + ("…" if len(txt) > 55 else "")
    return "New conversation"


def _visible_message_count(messages: List[Dict[str, Any]]) -> int:
    return sum(
        1
        for m in messages
        if m.get("role") in {"user", "assistant"} and isinstance(m.get("content"), str) and m["content"].strip()
    )


def _get_or_create_session(
    db: Session,
    user_id: str,
    session_id: Optional[str] = None,
) -> ConversationSession:
    if session_id:
        cvs = db.scalar(
            select(ConversationSession).where(
                ConversationSession.id == session_id,
                ConversationSession.user_id == user_id,
            )
        )
        if not cvs:
            raise NotFoundError("Conversation session not found.", code="CHAT_SESSION_NOT_FOUND")
        return cvs
    cvs = db.scalar(
        select(ConversationSession)
        .where(ConversationSession.user_id == user_id)
        .order_by(ConversationSession.updated_at.desc())
    )
    if not cvs:
        cvs = ConversationSession(user_id=user_id, agent_state=AgentState.IDLE.value, messages_json=[])
        db.add(cvs)
        db.commit()
        db.refresh(cvs)
    return cvs


@router.get("/api/chat/sessions", response_model=List[ChatSessionSummary])
def list_chat_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ChatSessionSummary]:
    rows = list(
        db.scalars(
            select(ConversationSession)
            .where(ConversationSession.user_id == current_user.id)
            .order_by(ConversationSession.updated_at.desc())
            .limit(30)
        ).all()
    )
    summaries: List[ChatSessionSummary] = []
    for row in rows:
        msgs = list(row.messages_json or [])
        summaries.append(
            ChatSessionSummary(
                session_id=row.id,
                title=_session_title(msgs),
                agent_state=row.agent_state,
                message_count=_visible_message_count(msgs),
                updated_at=row.updated_at.isoformat() if row.updated_at else "",
            )
        )
    return summaries


@router.post("/api/chat/sessions/new", response_model=ChatSessionResponse, status_code=201)
def create_new_chat_session(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionResponse:
    """Start a fresh conversation while keeping all previous chats saved in history."""
    cvs = ConversationSession(user_id=current_user.id, agent_state=AgentState.IDLE.value, messages_json=[])
    db.add(cvs)
    db.commit()
    db.refresh(cvs)
    return ChatSessionResponse(session_id=cvs.id, agent_state=cvs.agent_state, messages=[])


@router.get("/api/chat/session", response_model=ChatSessionResponse)
def get_chat_session(
    session_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionResponse:
    cvs = _get_or_create_session(db, current_user.id, session_id=session_id)
    return ChatSessionResponse(
        session_id=cvs.id,
        agent_state=cvs.agent_state,
        pending_confirmation_id=cvs.pending_confirmation_id,
        pending_total_amount=cvs.pending_total_amount,
        requires_high_value_approval=cvs.requires_high_value_approval,
        messages=list(cvs.messages_json or []),
    )


@router.delete("/api/chat/sessions/{session_id}", status_code=204)
def delete_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    cvs = db.scalar(
        select(ConversationSession).where(
            ConversationSession.id == session_id,
            ConversationSession.user_id == current_user.id,
        )
    )
    if not cvs:
        raise NotFoundError("Conversation session not found.", code="CHAT_SESSION_NOT_FOUND")
    db.delete(cvs)
    db.commit()


@router.delete("/api/chat/session", response_model=ChatSessionResponse)
def reset_chat_session(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionResponse:
    """Backward-compatible endpoint: creates a fresh conversation instead of wiping history."""
    return create_new_chat_session(current_user=current_user, db=db)


@router.post("/api/chat/stream")
async def chat_stream(
    req: ChatRequest,
    raw_token: str | None = Depends(get_bearer_token),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Stream tool-call traces and Genie assistant replies via SSE."""
    cvs = _get_or_create_session(db, current_user.id, session_id=req.session_id)
    active_session_id = cvs.id
    history = list(cvs.messages_json or [])
    state = AgentState(cvs.agent_state) if cvs.agent_state in AgentState._value2member_map_ else AgentState.IDLE
    profile_summary = {
        "diet": current_user.profile.diet,
        "allergens": list(current_user.profile.allergens or []),
        "city": current_user.profile.city,
        "budget": current_user.profile.default_budget,
    }

    # Snapshot scalar values before streaming generator runs
    user_id = current_user.id
    pending_cid = cvs.pending_confirmation_id
    pending_total = cvs.pending_total_amount
    pending_hv = cvs.requires_high_value_approval

    def _sse(event: str, payload: Any) -> str:
        return f"event: {event}\ndata: {json.dumps(payload, default=str, ensure_ascii=False)}\n\n"

    async def stream_events() -> AsyncIterator[str]:
        try:
            llm_provider = build_llm_provider(settings)
        except Exception as exc:
            yield _sse("error", {"code": "LLM_NOT_CONFIGURED", "message": str(exc)})
            return

        orchestrator = GenieAgentOrchestrator(
            llm_provider=llm_provider,
            mcp_url=settings.mcp_server_url,
            max_tool_steps=settings.agent_max_tool_steps,
            mcp_timeout_seconds=settings.mcp_request_timeout_seconds,
        )

        try:
            async for ev in orchestrator.run_turn_stream(
                bearer_token=raw_token or "",
                user_message=req.message,
                history=history[-24:],
                state=state,
                pending_confirmation_id=pending_cid,
                pending_total_amount=pending_total,
                requires_high_value_approval=pending_hv,
                explicit_ui_approval=req.explicit_ui_approval,
                user_profile_summary=profile_summary,
            ):
                ev_type = ev["type"]
                if ev_type == "done":
                    result: AgentTurnResult = ev["result"]
                    # Persist conversation state in the exact active session DB row
                    s = db.scalar(
                        select(ConversationSession).where(
                            ConversationSession.id == active_session_id,
                            ConversationSession.user_id == user_id,
                        )
                    )
                    if s:
                        s.agent_state = result.state.value
                        s.messages_json = result.messages[-30:]
                        s.pending_confirmation_id = result.pending_confirmation_id
                        s.pending_total_amount = result.pending_total_amount
                        s.requires_high_value_approval = result.requires_high_value_approval
                        db.commit()
                    yield _sse(
                        "done",
                        {
                            "session_id": active_session_id,
                            "reply": result.reply,
                            "state": result.state.value,
                            "pending_confirmation_id": result.pending_confirmation_id,
                            "pending_total_amount": result.pending_total_amount,
                            "requires_high_value_approval": result.requires_high_value_approval,
                            "last_order_id": result.last_order_id,
                            "tool_calls": len(result.tool_trace),
                            "latency_ms": result.total_latency_ms,
                            "input_tokens": result.input_tokens,
                            "output_tokens": result.output_tokens,
                            "model": result.model,
                        },
                    )
                else:
                    yield _sse(ev_type, ev)
        except Exception as exc:
            # Unwrap Python 3.11+ ExceptionGroup / TaskGroup exceptions so users & evals see the root cause.
            root_exc = exc
            while isinstance(root_exc, BaseExceptionGroup) and root_exc.exceptions:
                root_exc = root_exc.exceptions[0]
            logger.exception("Chat stream failed: %s", root_exc)
            yield _sse("error", {"code": "AGENT_ERROR", "message": f"Agent error: {root_exc}"})

    return StreamingResponse(
        stream_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
