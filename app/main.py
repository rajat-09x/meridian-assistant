import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.chat import router as chat
from app.chat.service import TriageService
from app.config import Settings
from app.llm import create_provider
from app.llm.base import LLMProvider

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, llm: LLMProvider | None = None) -> FastAPI:
    settings = settings or Settings()
    llm = llm or create_provider(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("using LLM provider %s", type(llm).__name__)
        yield
        await llm.aclose()

    app = FastAPI(title="Meridian Assistant", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.triage = TriageService(llm, timeout=settings.chat_timeout_seconds)
    app.include_router(chat.router)

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
