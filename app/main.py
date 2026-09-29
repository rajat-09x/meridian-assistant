import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.chat import router as chat
from app.chat.service import TriageService
from app.chat.store import ChatStore
from app.chat.tools import BankTools
from app.config import Settings
from app.customers import router as customers
from app.customers.store import CustomerStore
from app.db import Database
from app.disputes import router as disputes
from app.disputes.enrichment import DisputeEnricher
from app.disputes.service import DisputeService
from app.disputes.store import JobStore
from app.disputes.worker import WorkerPool
from app.llm import create_provider
from app.llm.base import LLMProvider

logger = logging.getLogger(__name__)

DEFAULT_UI_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def create_app(settings: Settings | None = None, llm: LLMProvider | None = None) -> FastAPI:
    settings = settings or Settings()
    llm = llm or create_provider(settings)
    ui_dist = Path(settings.ui_dist_path) if settings.ui_dist_path else DEFAULT_UI_DIST

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(settings.database_path)
        store = JobStore(db)
        customers = CustomerStore(db)
        history = ChatStore(db)
        history.recover()
        tools = BankTools(customers)
        app.state.chat_history = history
        app.state.customers = customers
        pool = WorkerPool(
            store,
            DisputeEnricher(llm, timeout=settings.llm_timeout_seconds),
            workers=settings.worker_count,
            max_attempts=settings.max_attempts,
            backoff_base=settings.retry_backoff_seconds,
        )
        app.state.triage = TriageService(llm, tools, history, timeout=settings.chat_timeout_seconds)
        app.state.disputes = DisputeService(store, pool)
        await pool.start()
        logger.info("started with %s and %d workers", type(llm).__name__, settings.worker_count)
        try:
            yield
        finally:
            await pool.stop()
            await tools.aclose()
            await llm.aclose()
            db.close()

    app = FastAPI(title="Meridian Assistant", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(chat.router)
    app.include_router(disputes.router)
    app.include_router(customers.router)

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    # Mounted last so API routes and /docs take precedence.
    if ui_dist.is_dir():
        app.mount("/", StaticFiles(directory=ui_dist, html=True), name="ui")
    else:
        logger.info("demo UI not built; run `npm run build` in frontend/ to serve it at /")

    return app
