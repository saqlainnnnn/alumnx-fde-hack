import asyncio

import pytest
import pytest_asyncio

from app import worker
from app.queue import MAX_ATTEMPTS, add_job, take_job
from app.worker import run_next_job, start_workers, stop_workers


@pytest.fixture
def pool(running_app):
    return running_app.state.pool


@pytest_asyncio.fixture
async def chat(signed_in, pool):
    await signed_in("asha@example.com")
    return await pool.fetchval(
        "INSERT INTO conversations (user_id) SELECT id FROM users RETURNING id"
    )


async def job_row(pool):
    return await pool.fetchrow("SELECT * FROM background_jobs")


async def make_due(pool):
    await pool.execute("UPDATE background_jobs SET run_at = now(), lease_until = now()")


async def test_job_runs_once(pool, chat, monkeypatch):
    seen = []

    async def handler(_, job):
        seen.append(job.conversation_id)

    monkeypatch.setitem(worker.HANDLERS, "test", handler)
    await add_job(pool, "test", chat)
    assert await run_next_job(pool)
    assert not await run_next_job(pool)
    assert seen == [chat]
    assert (await job_row(pool))["status"] == "done"


async def test_waiting_job_is_not_queued_twice(pool, chat):
    await add_job(pool, "test", chat)
    await add_job(pool, "test", chat)
    assert await pool.fetchval("SELECT count(*) FROM background_jobs") == 1


async def test_two_workers_never_take_the_same_job(pool, chat):
    await add_job(pool, "test", chat)
    jobs = await asyncio.gather(*(take_job(pool) for _ in range(5)))
    assert len([job for job in jobs if job]) == 1


async def test_failing_job_is_retried_then_given_up(pool, chat, monkeypatch, caplog):
    async def handler(_, job):
        raise RuntimeError("private text")

    monkeypatch.setitem(worker.HANDLERS, "test", handler)
    await add_job(pool, "test", chat)
    await run_next_job(pool)
    assert not await run_next_job(pool), "a retry should wait first"
    for _ in range(MAX_ATTEMPTS - 1):
        await make_due(pool)
        assert await run_next_job(pool)
    await make_due(pool)
    assert not await run_next_job(pool)
    assert (await job_row(pool))["status"] == "failed"
    assert "private text" not in caplog.text


async def test_job_is_taken_over_after_a_crash(pool, chat, monkeypatch):
    async def handler(_, job):
        pass

    monkeypatch.setitem(worker.HANDLERS, "test", handler)
    await add_job(pool, "test", chat)
    await take_job(pool)
    assert not await run_next_job(pool), "the first worker still holds the lease"
    await make_due(pool)
    assert await run_next_job(pool)
    assert (await job_row(pool))["status"] == "done"


async def test_job_that_always_crashes_the_server_is_given_up(pool, chat):
    await add_job(pool, "test", chat)
    for _ in range(MAX_ATTEMPTS):
        await take_job(pool)
        await make_due(pool)
    await run_next_job(pool)
    assert (await job_row(pool))["status"] == "failed"


async def test_shutdown_puts_the_job_back(pool, chat, monkeypatch):
    started = asyncio.Event()

    async def handler(_, job):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setitem(worker.HANDLERS, "test", handler)
    monkeypatch.setattr(worker.settings, "worker_count", 1)
    await add_job(pool, "test", chat)
    workers = start_workers(pool)
    await started.wait()
    await stop_workers(workers)
    row = await job_row(pool)
    assert (row["status"], row["attempts"]) == ("queued", 0)


async def test_deleting_a_chat_removes_its_jobs(pool, chat):
    await add_job(pool, "test", chat)
    await pool.execute("DELETE FROM conversations")
    assert await job_row(pool) is None
