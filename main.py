from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from core.database import get_database
from core.exceptions import register_exception_handlers
from controllers import hero_controller
from core.settings import get_settings
from observability.logging import setup_logging
from observability.middleware import TraceMiddleware

settings = get_settings()
database = get_database()
setup_logging(level=settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.settings = settings
    logger.info("starting %s", settings.app_name)
    # The schema is managed by Alembic: run `alembic upgrade head` before starting.
    yield
    logger.info("stopping %s", settings.app_name)
    await database.engine.dispose()


app = FastAPI(lifespan=lifespan)
app.add_middleware(TraceMiddleware)
register_exception_handlers(app)


app.include_router(hero_controller.router)

@app.get("/healthz")
def health():
    return {"status": "ok"}
