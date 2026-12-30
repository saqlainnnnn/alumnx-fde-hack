import asyncio
from decimal import Decimal
from pathlib import Path

import pytest
from google.genai import errors

from app.config import settings
from app.history import MOST_MESSAGES_SENT
from app.knowledge import INSTRUCTIONS, KNOWLEDGE_BASE, KnowledgeCache
from app.replies import finish_replies
from app.usage import Tokens, cost_in_usd

FLASH_LITE = "gemini-3.1-flash-lite"


async def start_chat(client) -> str:
    conversation = (await client.post("/api/conversations")).json()
    return f"/api/conversations/{conversation['id']}"


async def ask(client, chat: str, question: str):
    return await client.post(f"{chat}/messages", json={"content": question})


def sent_texts(request) -> list[tuple[str, str]]:
    return [(turn.role, turn.parts[0].text) for turn in request["contents"]]


def test_bundled_knowledge_base_matches_the_docs_copy():
    docs_copy = Path(__file__).parents[2] / "docs" / "knowledge-base.txt"
    assert docs_copy.read_text(encoding="utf-8-sig") == KNOWLEDGE_BASE


def test_cost_counts_cached_tokens_once():
    tokens = Tokens(input=8000, cached=7000, output=200)
    # 1000 x 0.25 + 7000 x 0.025 + 200 x 1.50, per million
    assert cost_in_usd(FLASH_LITE, tokens) == Decimal("0.000725")


async def test_answer_gets_the_rules_the_date_and_earlier_messages(signed_in, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await ask(client, chat, "What does it cost?")
    await ask(client, chat, "And with placement support?")
    request = fake_gemini.requests[-1]
    assert request["config"].system_instruction == INSTRUCTIONS
    note = request["contents"][-1].parts[-1].text
    assert "today is" in note
    assert sent_texts(request) == [
        ("user", "What does it cost?"),
        ("model", "The Standard plan costs ₹20,060."),
        ("user", "And with placement support?"),
    ]


async def test_messages_sent_have_an_upper_limit(signed_in, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    # No summary runs here, as if the worker had fallen behind.
    for number in range(18):
        await ask(client, chat, f"Question {number}")
    texts = sent_texts(fake_gemini.requests[-1])
    assert len(texts) == MOST_MESSAGES_SENT
    assert texts[-1] == ("user", "Question 17")


async def test_usage_is_saved_and_outlives_the_chat(signed_in, running_app):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await ask(client, chat, "What does it cost?")
    pool = running_app.state.pool
    row = await pool.fetchrow("SELECT * FROM llm_calls WHERE stage = 'answer'")
    assert (row["stage"], row["model"]) == ("answer", FLASH_LITE)
    assert (row["input_tokens"], row["cached_tokens"], row["output_tokens"]) == (8000, 7000, 200)
    assert row["cost_usd"] == Decimal("0.000725")
    assert row["conversation_id"] is not None and row["message_id"] is not None

    await client.delete(chat)
    row = await pool.fetchrow("SELECT * FROM llm_calls WHERE stage = 'answer'")
    assert row["conversation_id"] is None and row["message_id"] is None
    assert row["cost_usd"] == Decimal("0.000725")


async def test_failed_call_still_saves_its_usage(signed_in, running_app, fake_gemini):
    fake_gemini.error = RuntimeError("connection lost")
    client = await signed_in("asha@example.com")
    await ask(client, await start_chat(client), "What does it cost?")
    stages = await running_app.state.pool.fetch("SELECT stage FROM llm_calls ORDER BY id")
    assert [row["stage"] for row in stages] == ["planning", "answer"]


async def test_empty_reply_is_an_error(signed_in, fake_gemini):
    fake_gemini.reply = []
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    assert "Something went wrong" in (await ask(client, chat, "Hello")).text
    assert len((await client.get(f"{chat}/messages")).json()) == 1


async def test_reply_is_saved_when_the_user_leaves(signed_in, fake_gemini):
    fake_gemini.wait_for = asyncio.Event()
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    request = asyncio.create_task(ask(client, chat, "Hello"))
    while not fake_gemini.requests:
        await asyncio.sleep(0.01)
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request

    fake_gemini.wait_for.set()
    await finish_replies()
    messages = (await client.get(f"{chat}/messages")).json()
    assert [message["role"] for message in messages] == ["user", "assistant"]


async def test_cache_is_created_once_and_replaces_the_instructions(
    signed_in, fake_gemini, monkeypatch
):
    monkeypatch.setattr(settings, "knowledge_cache_enabled", True)
    monkeypatch.setattr("app.answers.knowledge_cache", KnowledgeCache())
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await ask(client, chat, "One")
    await ask(client, chat, "Two")
    config = fake_gemini.requests[-1]["config"]
    assert fake_gemini.cache_requests == 1
    assert config.cached_content == "cachedContents/test"
    assert config.system_instruction is None


async def test_answers_work_when_caching_fails(signed_in, fake_gemini, monkeypatch):
    monkeypatch.setattr(settings, "knowledge_cache_enabled", True)
    monkeypatch.setattr("app.answers.knowledge_cache", KnowledgeCache())
    fake_gemini.cache_error = errors.ClientError(404, {"error": {"status": "NOT_FOUND"}})
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    assert "event: done" in (await ask(client, chat, "One")).text
    assert "event: done" in (await ask(client, chat, "Two")).text
    assert fake_gemini.cache_requests == 1
    assert fake_gemini.requests[-1]["config"].system_instruction == INSTRUCTIONS
