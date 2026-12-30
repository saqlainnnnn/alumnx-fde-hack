import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app import auth, chats, memory
from app.auth import Pool
from app.database import create_tables, open_pool
from app.replies import finish_replies
from app.worker import start_workers, stop_workers

logging.basicConfig(level=logging.INFO)
# These log every web address they call, and the jobs link must never be logged.
for name in ("httpx", "httpx2", "google_genai"):
    logging.getLogger(name).setLevel(logging.WARNING)
# The MCP library also puts addresses and replies in its warnings. jobs_portal.py logs failures.
for name in ("mcp", "client"):
    logging.getLogger(name).setLevel(logging.CRITICAL)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.pool = await open_pool()
    await create_tables(app.state.pool)
    workers = start_workers(app.state.pool)
    yield
    await finish_replies()
    await stop_workers(workers)
    await app.state.pool.close()


app = FastAPI(title="Alumnx Agent", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(chats.router)
app.include_router(memory.router)


@app.api_route("/health", methods=["GET", "HEAD"])
async def health(pool: Pool) -> dict[str, str]:
    try:
        await pool.fetchval("SELECT 1", timeout=5)
    except Exception:
        logger.exception("Health check could not reach the database")
        raise HTTPException(503, "Database unavailable.") from None
    return {"status": "ok"}
