from pathlib import Path

import asyncpg
from fastapi import Request

from app.config import settings

SCHEMA_FILE = Path(__file__).parent / "schema.sql"
SCHEMA_LOCK = 20270103


async def open_pool() -> asyncpg.Pool:
    # The statement cache is off because hosted Postgres poolers can reject it.
    return await asyncpg.create_pool(
        settings.database_url,
        min_size=1,
        max_size=settings.database_pool_size,
        statement_cache_size=0,
        command_timeout=15,
    )


async def create_tables(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as connection:
        async with connection.transaction():
            # The lock stops two servers from creating tables at the same time.
            await connection.execute("SELECT pg_advisory_xact_lock($1)", SCHEMA_LOCK)
            await connection.execute(SCHEMA_FILE.read_text())


def get_pool(request: Request) -> asyncpg.Pool:
    return request.app.state.pool
