import asyncio
import json
from decimal import Decimal

import pytest
from google.genai import errors

from app.config import settings
from app.worker import run_next_job, start_workers, stop_workers

BUSY_ERROR = errors.ServerError(503, {"error": {"status": "UNAVAILABLE"}})
BOTH_TOOLS = json.dumps(
    {
        "tools": ["answer_from_kb", "find_jobs"],
        "kb_sections": ["3_programs_overview_fees"],
        "question_without_jobs": "What does it cost?",
        "job_search": None,
        "category": "fees_plans",
        "goals": None,
    }
)


async def start_chat(client) -> str:
    conversation = (await client.post("/api/conversations")).json()
    return f"/api/conversations/{conversation['id']}"


async def ask(client, chat: str, content: str = "What does it cost?"):
    return await client.post(f"{chat}/messages", json={"content": content})


async def read(client, chat: str) -> list[dict]:
    return (await client.get(f"{chat}/messages")).json()


async def test_failed_message_can_be_retried_without_a_duplicate(signed_in, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.error = BUSY_ERROR
    response = await ask(client, chat)
    assert "The AI is very busy" in response.text
    [question] = await read(client, chat)
    assert question["reply_status"] == "failed"

    fake_gemini.error = None
    await client.post(f"{chat}/messages/{question['id']}/retry")
    question, reply = await read(client, chat)
    assert question["reply_status"] == "done"
    assert reply["content"] == "The Standard plan costs ₹20,060."


async def test_answered_or_older_messages_cannot_be_retried(signed_in, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.error = BUSY_ERROR
    await ask(client, chat)
    fake_gemini.error = None
    await ask(client, chat)
    for message in await read(client, chat):
        response = await client.post(f"{chat}/messages/{message['id']}/retry")
        assert response.status_code == 409


async def test_two_retries_at_once_give_one_reply(signed_in, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.error = BUSY_ERROR
    await ask(client, chat)
    fake_gemini.error = None
    [question] = await read(client, chat)
    retry = f"{chat}/messages/{question['id']}/retry"
    responses = await asyncio.gather(client.post(retry), client.post(retry))
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert len(await read(client, chat)) == 2


async def test_users_cannot_retry_each_others_messages(signed_in, fake_gemini):
    asha = await signed_in("asha@example.com")
    ravi = await signed_in("ravi@example.com")
    chat = await start_chat(asha)
    fake_gemini.error = BUSY_ERROR
    await ask(asha, chat)
    [question] = await read(asha, chat)
    assert (await ravi.post(f"{chat}/messages/{question['id']}/retry")).status_code == 404


async def test_one_failing_tool_does_not_stop_the_other(signed_in, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.plan = BOTH_TOOLS
    fake_gemini.error = BUSY_ERROR
    response = await ask(client, chat)
    assert "event: discard" in response.text
    question, jobs = await read(client, chat)
    assert question["reply_status"] == "failed"

    # The retry writes only the missing answer.
    fake_gemini.error = None
    await client.post(f"{chat}/messages/{question['id']}/retry")
    contents = [message["content"] for message in await read(client, chat)]
    assert contents[1:] == [jobs["content"], "The Standard plan costs ₹20,060."]


async def test_reply_lost_in_a_crash_can_be_retried(signed_in, running_app):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    pool = running_app.state.pool
    await pool.execute(
        """
        INSERT INTO messages (conversation_id, role, content, reply_status)
        VALUES ($1, 'user', 'Hello', 'replying')
        """,
        chat.split("/")[-1],
    )
    [question] = await read(client, chat)
    assert question["reply_status"] == "replying"
    retry = f"{chat}/messages/{question['id']}/retry"
    assert (await client.post(retry)).status_code == 409

    await pool.execute("UPDATE messages SET reply_started_at = now() - interval '3 minutes'")
    assert (await read(client, chat))[0]["reply_status"] == "failed"
    assert (await client.post(retry)).status_code == 200
    assert len(await read(client, chat)) == 2


async def test_message_limit(signed_in, monkeypatch, running_app):
    monkeypatch.setattr(settings, "daily_message_limit", 3)
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    responses = await asyncio.gather(*(ask(client, chat) for _ in range(5)))
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 200, 200, 429, 429]
    refused = next(response for response in responses if response.status_code == 429)
    assert "limit of 3 messages" in refused.json()["detail"]
    assert len(await read(client, chat)) == 6

    # Deleting the chat does not reset the limit, and other users are not affected.
    await client.delete(chat)
    assert (await ask(client, await start_chat(client))).status_code == 429
    ravi = await signed_in("ravi@example.com")
    assert (await ask(ravi, await start_chat(ravi))).status_code == 200

    # A new day starts from zero.
    await running_app.state.pool.execute("UPDATE daily_use SET day = day - 1")
    assert (await ask(client, await start_chat(client))).status_code == 200


async def test_spend_cap_stops_ai_calls_but_not_reading(
    signed_in, monkeypatch, fake_gemini, running_app
):
    monkeypatch.setattr(settings, "daily_spend_cap_usd", Decimal("0.0005"))
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    assert (await ask(client, chat)).status_code == 200
    calls = len(fake_gemini.requests)
    response = await ask(client, chat)
    assert response.status_code == 429
    assert "AI budget for today" in response.json()["detail"]
    assert len(fake_gemini.requests) == calls
    assert len(await read(client, chat)) == 2

    # Yesterday's spending does not count.
    await running_app.state.pool.execute(
        "UPDATE llm_calls SET created_at = created_at - interval '1 day'"
    )
    assert (await ask(client, chat)).status_code == 200


async def test_background_jobs_wait_while_the_budget_is_used_up(
    signed_in, monkeypatch, running_app
):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    for _ in range(9):
        await ask(client, chat)
    monkeypatch.setattr(settings, "daily_spend_cap_usd", Decimal(0))
    monkeypatch.setattr(settings, "worker_count", 1)
    workers = start_workers(running_app.state.pool)
    await asyncio.sleep(0.2)
    await stop_workers(workers)
    status = "SELECT status FROM background_jobs"
    assert await running_app.state.pool.fetchval(status) == "queued"
    assert await run_next_job(running_app.state.pool)


@pytest.mark.parametrize("status", ["done", "failed"])
async def test_final_event_always_has_the_cost(signed_in, fake_gemini, status):
    if status == "failed":
        fake_gemini.error = BUSY_ERROR
    client = await signed_in("asha@example.com")
    response = await ask(client, await start_chat(client))
    done = json.loads(response.text.strip().split("data: ")[-1])
    assert [stage["stage"] for stage in done["chat_usage"]] == ["planning", "answer"]
    assert (done["failure"] is None) == (status == "done")
