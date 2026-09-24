from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.chat.service import TriageService
from app.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_triage(request: Request) -> TriageService:
    return request.app.state.triage


@router.post("/chat")
async def chat(
    body: ChatRequest, triage: Annotated[TriageService, Depends(get_triage)]
) -> ChatResponse:
    return await triage.handle(body)
