"""Runs background jobs inside the API process."""

import asyncio
import logging
import time

import asyncpg

from app.config import settings
from app.limits import spend_cap_reached
from app.matches import give_up_on_matching, run_match_job
from app.memory import delete_expired_resumes
from app.queue import (
    JOB_TIMEOUT_SECONDS,
    MAX_ATTEMPTS,
    Job,
    fail_job,
    finish_job,
    return_job,
    take_job,
)
from app.resumes import MATCH_JOB, RESUME_JOB, give_up_on_resume, run_resume_job
from app.summaries import SUMMARY_JOB, run_summary_job

logger = logging.getLogger(__name__)

CHECK_EVERY_SECONDS = 2
CLEANUP_EVERY_SECONDS = 3600

HANDLERS = {
    SUMMARY_JOB: run_summary_job,
    RESUME_JOB: run_resume_job,
    MATCH_JOB: run_match_job,
}
# What to do when a job has used its last attempt.
GIVE_UP_HANDLERS = {RESUME_JOB: give_up_on_resume, MATCH_JOB: give_up_on_matching}


async def handle_failure(pool: asyncpg.Pool, job: Job) -> None:
    if job.attempts >= MAX_ATTEMPTS and job.kind in GIVE_UP_HANDLERS:
        await GIVE_UP_HANDLERS[job.kind](pool, job)
    await fail_job(pool, job)


async def run_job(pool: asyncpg.Pool, job: Job) -> None:
    if job.attempts > MAX_ATTEMPTS:
        # The server died during every attempt, so this job may be the cause.
        await handle_failure(pool, job)
        return
    try:
        async with asyncio.timeout(JOB_TIMEOUT_SECONDS):
            await HANDLERS[job.kind](pool, job)
        await finish_job(pool, job)
    except asyncio.CancelledError:
        await return_job(pool, job)
        raise
    except Exception as error:
        # The error text can quote private messages, so only its type is logged.
        logger.warning("Job %s (%s) failed: %s", job.id, job.kind, type(error).__name__)
        await handle_failure(pool, job)


async def run_next_job(pool: asyncpg.Pool) -> bool:
    """Returns False if there was nothing to do."""
    job = await take_job(pool)
    if job is None:
        return False
    await run_job(pool, job)
    return True


async def work(pool: asyncpg.Pool) -> None:
    next_cleanup = 0.0
    while True:
        try:
            now = time.monotonic()
            if now >= next_cleanup:
                await delete_expired_resumes(pool)
                next_cleanup = now + CLEANUP_EVERY_SECONDS
            # Jobs wait in the queue while the budget is used up.
            has_budget = not await spend_cap_reached(pool)
            found_job = has_budget and await run_next_job(pool)
        except Exception:
            logger.exception("The worker could not reach the queue")
            found_job = False
        if not found_job:
            await asyncio.sleep(CHECK_EVERY_SECONDS)


def start_workers(pool: asyncpg.Pool) -> list[asyncio.Task]:
    return [asyncio.create_task(work(pool)) for _ in range(settings.worker_count)]


async def stop_workers(workers: list[asyncio.Task]) -> None:
    for worker in workers:
        worker.cancel()
    await asyncio.gather(*workers, return_exceptions=True)
