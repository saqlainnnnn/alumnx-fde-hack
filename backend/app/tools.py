"""Runs the tool the planner picked."""

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg

from app.answers import stream_answer
from app.jobs import find_jobs
from app.matches import match_jobs
from app.planner import Plan, Tool
from app.resumes import saved_resume
from app.usage import Call


async def run_tool(
    tool: Tool, plan: Plan, pool: asyncpg.Pool, conversation_id: UUID, message_id: int
) -> AsyncIterator[str]:
    if tool == Tool.ANSWER_FROM_KB:
        async for text in stream_answer(
            pool, conversation_id, message_id, plan.question_without_jobs, plan.kb_sections
        ):
            yield text
    if tool == Tool.FIND_JOBS:
        resume = await saved_resume(pool, conversation_id)
        if resume:
            call = Call(stage="ranking", conversation_id=conversation_id, message_id=message_id)
            yield await match_jobs(pool, call, resume, plan.job_search)
        else:
            yield await find_jobs(plan.job_search)
