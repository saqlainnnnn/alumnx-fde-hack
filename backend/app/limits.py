"""Daily limits. Days start at midnight in India."""

from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import HTTPException

from app.config import settings

START_OF_DAY = "date_trunc('day', now() AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata'"

LIMIT_REACHED = {
    "messages": "You've reached today's limit of {limit} messages. You can still read your chats, "
    "and send more after midnight, India time.",
    "resumes": "You've reached today's limit of {limit} resume uploads. "
    "You can upload another after midnight, India time.",
}
SPEND_CAP_REACHED = (
    "Alumnx Agent has reached its AI budget for today. You can still read your chats. "
    "Please come back after midnight, India time."
)


async def count_use(
    pool: asyncpg.Pool, user_id: UUID, kind: Literal["messages", "resumes"]
) -> None:
    """Counts one use, or refuses it. Counts are kept apart from chats, so deleting a chat
    does not reset them. It is one statement, so requests at the same moment can't slip past."""
    limits = {"messages": settings.daily_message_limit, "resumes": settings.daily_resume_limit}
    limit = limits[kind]
    counted = await pool.fetchval(
        f"""
        INSERT INTO daily_use (user_id, day, {kind})
        SELECT $1, (now() AT TIME ZONE 'Asia/Kolkata')::date, 1 WHERE $2 > 0
        ON CONFLICT (user_id, day) DO UPDATE SET {kind} = daily_use.{kind} + 1
        WHERE daily_use.{kind} < $2
        RETURNING {kind}
        """,
        user_id,
        limit,
    )
    if counted is None:
        raise HTTPException(429, LIMIT_REACHED[kind].format(limit=limit))


async def spend_cap_reached(pool: asyncpg.Pool) -> bool:
    spent = await pool.fetchval(
        f"SELECT coalesce(sum(cost_usd), 0) FROM llm_calls WHERE created_at >= {START_OF_DAY}"
    )
    return spent >= settings.daily_spend_cap_usd


async def require_budget(pool: asyncpg.Pool) -> None:
    if await spend_cap_reached(pool):
        raise HTTPException(429, SPEND_CAP_REACHED)
