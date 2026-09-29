from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.chat.service import TriageService
from app.chat.store import ChatStore
from app.schemas import ChatRequest, ChatResponse, ChatSession, ChatSessionDetail, Identifier

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_triage(request: Request) -> TriageService:
    return request.app.state.triage


@router.post("/chat")
async def chat(
    body: ChatRequest, triage: Annotated[TriageService, Depends(get_triage)]
) -> ChatResponse:
    return await triage.handle(body)


def get_history(request: Request) -> ChatStore:
    return request.app.state.chat_history


@router.get("/sessions")
async def list_sessions(
    customer_id: Identifier,
    history: Annotated[ChatStore, Depends(get_history)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ChatSession]:
    return history.list_sessions(customer_id, limit, offset)


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: Identifier,
    customer_id: Identifier,
    history: Annotated[ChatStore, Depends(get_history)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: Annotated[int | None, Query(ge=1)] = None,
) -> ChatSessionDetail:
    session = history.get_session(customer_id, session_id, limit, before)
    if session is None:
        raise HTTPException(404, "chat session not found for this customer")
    return session
