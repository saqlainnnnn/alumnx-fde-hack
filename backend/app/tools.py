"""Runs the tool the planner picked."""

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg

from app.answers import stream_answer
from app.planner import Plan, Tool

JOBS_NOT_READY = (
    "I can't search for jobs in this chat yet. You can browse current openings at alumnx.com/jobs."
)


async def run_tool(
    tool: Tool, plan: Plan, pool: asyncpg.Pool, conversation_id: UUID, message_id: int
) -> AsyncIterator[str]:
    if tool == Tool.ANSWER_FROM_KB:
        async for text in stream_answer(
            pool, conversation_id, message_id, plan.question_without_jobs
        ):
            yield text
    if tool == Tool.FIND_JOBS:
        # Ticket 08 replaces this with a real search.
        yield JOBS_NOT_READY
