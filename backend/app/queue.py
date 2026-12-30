"""A job queue in Postgres. Jobs survive a restart and are retried if they fail."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import asyncpg

MAX_ATTEMPTS = 3
JOB_TIMEOUT_SECONDS = 90
# Longer than the timeout, so a job is never taken over while it is still running.
LEASE = timedelta(seconds=JOB_TIMEOUT_SECONDS + 30)
RETRY_DELAY = timedelta(seconds=10)


@dataclass
class Job:
    id: int
    kind: str
    conversation_id: UUID
    message_id: int | None
    attempts: int


async def add_job(
    database: asyncpg.Pool | asyncpg.Connection,
    kind: str,
    conversation_id: UUID,
    message_id: int | None = None,
) -> None:
    """Does nothing if the same job is already waiting or running."""
    await database.execute(
        """
        INSERT INTO background_jobs (kind, conversation_id, message_id) VALUES ($1, $2, $3)
        ON CONFLICT DO NOTHING
        """,
        kind,
        conversation_id,
        message_id,
    )


async def take_job(pool: asyncpg.Pool) -> Job | None:
    """Claims the next job. SKIP LOCKED means two workers never take the same one."""
    row = await pool.fetchrow(
        """
        UPDATE background_jobs
        SET status = 'running', attempts = attempts + 1, lease_until = now() + $1
        WHERE id = (
            SELECT id FROM background_jobs
            WHERE (status = 'queued' AND run_at <= now())
                OR (status = 'running' AND lease_until < now())
            ORDER BY run_at
            LIMIT 1
            FOR UPDATE SKIP LOCKED
        )
        RETURNING id, kind, conversation_id, message_id, attempts
        """,
        LEASE,
    )
    return Job(**row) if row else None


async def finish_job(pool: asyncpg.Pool, job: Job) -> None:
    await pool.execute("UPDATE background_jobs SET status = 'done' WHERE id = $1", job.id)


async def fail_job(pool: asyncpg.Pool, job: Job) -> None:
    """Queues the job again after a growing delay, or gives up after the last attempt."""
    if job.attempts >= MAX_ATTEMPTS:
        await pool.execute("UPDATE background_jobs SET status = 'failed' WHERE id = $1", job.id)
        return
    await pool.execute(
        "UPDATE background_jobs SET status = 'queued', run_at = now() + $2 WHERE id = $1",
        job.id,
        RETRY_DELAY * job.attempts,
    )


async def return_job(pool: asyncpg.Pool, job: Job) -> None:
    """Puts back a job that a shutdown interrupted, without using up an attempt."""
    await pool.execute(
        "UPDATE background_jobs SET status = 'queued', attempts = attempts - 1 WHERE id = $1",
        job.id,
    )
