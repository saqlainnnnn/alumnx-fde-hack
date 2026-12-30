"""What the agent remembers across chats (resume profile and stated goals) and how users clear it."""

import re
from datetime import datetime
from uuid import UUID

import asyncpg
from fastapi import APIRouter
from pydantic import BaseModel

from app.auth import CurrentUser, Pool
from app.config import settings
from app.planner import Tool
from app.resumes import MATCH_JOB, RESUME_JOB, RESUME_TOOL, Profile

router = APIRouter(prefix="/api/memory", tags=["memory"])

REASON_LINE = re.compile(r"\nWhy: [^\n]*")


class SavedResume(BaseModel):
    skills: list[str]
    years_of_experience: int | None
    experience: list[str]
    qualifications: list[str]
    location: str | None
    job_titles: list[str]
    created_at: datetime


class Memory(BaseModel):
    goals: list[str]
    resume: SavedResume | None


def strip_job_reasons(content: str) -> str:
    """Removes the one-line resume match reasons while keeping job titles, details and links."""
    return REASON_LINE.sub("", content)


async def delete_resume_for_user(pool: asyncpg.Pool, user_id: UUID) -> None:
    """Deletes the user's resume, any in-flight upload, resume summaries, job match reasons,
    and chat summaries (which may repeat resume details). Job titles and links stay."""
    async with pool.acquire() as connection, connection.transaction():
        await connection.execute("DELETE FROM resume_uploads WHERE user_id = $1", user_id)
        await connection.execute("DELETE FROM resumes WHERE user_id = $1", user_id)
        # Cancel any in-flight resume/matching jobs and unstick their messages.
        cancelled = await connection.fetch(
            """
            UPDATE background_jobs SET status = 'failed', lease_until = NULL
            WHERE kind IN ($2, $3)
              AND status IN ('queued', 'running')
              AND conversation_id IN (SELECT id FROM conversations WHERE user_id = $1)
            RETURNING message_id
            """,
            user_id,
            RESUME_JOB,
            MATCH_JOB,
        )
        message_ids = [row["message_id"] for row in cancelled if row["message_id"] is not None]
        if message_ids:
            await connection.execute(
                """
                UPDATE messages SET reply_status = 'done', progress = NULL
                WHERE id = ANY($1::bigint[])
                """,
                message_ids,
            )
        # Remove resume summary replies.
        await connection.execute(
            """
            DELETE FROM messages
            WHERE tool = $2
              AND conversation_id IN (SELECT id FROM conversations WHERE user_id = $1)
            """,
            user_id,
            RESUME_TOOL,
        )
        # Strip one-line reasons from job match replies, keeping titles and links.
        job_replies = await connection.fetch(
            """
            SELECT id, content FROM messages
            WHERE tool = $2
              AND conversation_id IN (SELECT id FROM conversations WHERE user_id = $1)
            """,
            user_id,
            Tool.FIND_JOBS.value,
        )
        for row in job_replies:
            cleaned = strip_job_reasons(row["content"])
            if cleaned != row["content"]:
                await connection.execute(
                    "UPDATE messages SET content = $2 WHERE id = $1", row["id"], cleaned
                )
        # Chat summaries can repeat resume details, so clear them too.
        await connection.execute(
            "UPDATE conversations SET summary = '', summary_until = 0 WHERE user_id = $1",
            user_id,
        )


async def delete_expired_resumes(pool: asyncpg.Pool) -> int:
    """Deletes resumes older than the retention period. Returns how many were removed."""
    rows = await pool.fetch(
        """
        SELECT user_id FROM resumes
        WHERE created_at < now() - make_interval(days => $1)
        """,
        settings.resume_retention_days,
    )
    for row in rows:
        await delete_resume_for_user(pool, row["user_id"])
    return len(rows)


@router.get("")
async def get_memory(user: CurrentUser, pool: Pool) -> Memory:
    goals = await pool.fetchval("SELECT goals FROM users WHERE id = $1", user.id) or []
    row = await pool.fetchrow(
        "SELECT profile, created_at FROM resumes WHERE user_id = $1", user.id
    )
    resume = None
    if row is not None:
        profile = Profile.model_validate_json(row["profile"])
        resume = SavedResume(
            skills=profile.skills,
            years_of_experience=profile.years_of_experience,
            experience=profile.experience,
            qualifications=profile.qualifications,
            location=profile.location,
            job_titles=profile.job_titles,
            created_at=row["created_at"],
        )
    return Memory(goals=goals, resume=resume)


@router.delete("/goals", status_code=204)
async def clear_goals(user: CurrentUser, pool: Pool) -> None:
    await pool.execute("UPDATE users SET goals = '{}' WHERE id = $1", user.id)


@router.delete("/resume", status_code=204)
async def delete_resume(user: CurrentUser, pool: Pool) -> None:
    await delete_resume_for_user(pool, user.id)


@router.delete("", status_code=204)
async def clear_memory(user: CurrentUser, pool: Pool) -> None:
    await pool.execute("UPDATE users SET goals = '{}' WHERE id = $1", user.id)
    await delete_resume_for_user(pool, user.id)
