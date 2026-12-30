import json

import pytest

from app.worker import run_next_job


async def start_chat(client) -> str:
    conversation = (await client.post("/api/conversations")).json()
    return f"/api/conversations/{conversation['id']}"


async def ask(client, chat: str) -> dict:
    """Sends a message and returns the data of the final stream event."""
    response = await client.post(f"{chat}/messages", json={"content": "What does it cost?"})
    last_event = response.text.strip().split("\n\n")[-1]
    assert last_event.startswith("event: done")
    return json.loads(last_event.split("data: ")[1])


def total(usage: list[dict], field: str) -> float:
    return sum(stage[field] for stage in usage)


async def test_each_message_shows_its_own_stages(signed_in):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    done = await ask(client, chat)
    question, reply = (await client.get(f"{chat}/messages")).json()

    assert [stage["stage"] for stage in question["usage"]] == ["planning", "answer"]
    assert question["usage"][1]["input_tokens"] == 8000
    assert question["usage"][1]["cached_tokens"] == 7000
    assert question["usage"][1]["cost_usd"] == pytest.approx(0.000725)
    assert reply["usage"] == []
    assert done["message_id"] == question["id"]
    assert done["message_usage"] == question["usage"]


async def test_chat_total_matches_the_usage_log(signed_in, running_app):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    other_chat = await start_chat(client)
    await ask(client, other_chat)
    for _ in range(9):
        done = await ask(client, chat)
    assert done["chat_usage"] == (await client.get(f"{chat}/usage")).json()

    await run_next_job(running_app.state.pool)
    usage = (await client.get(f"{chat}/usage")).json()
    assert [stage["stage"] for stage in usage] == ["planning", "answer", "summary"]
    logged = await running_app.state.pool.fetchrow(
        """
        SELECT sum(cost_usd)::float AS cost, sum(input_tokens) AS input FROM llm_calls
        WHERE conversation_id = $1
        """,
        chat.split("/")[-1],
    )
    assert total(usage, "cost_usd") == pytest.approx(logged["cost"])
    assert total(usage, "input_tokens") == logged["input"]


async def test_users_cannot_see_each_others_usage(signed_in):
    asha = await signed_in("asha@example.com")
    ravi = await signed_in("ravi@example.com")
    chat = await start_chat(asha)
    assert (await ravi.get(f"{chat}/usage")).status_code == 404
    assert (await asha.get(f"{chat}/usage")).json() == []
