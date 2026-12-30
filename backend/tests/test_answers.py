import asyncio
from decimal import Decimal
from pathlib import Path

import pytest

from app.history import MOST_MESSAGES_SENT
from app.knowledge import KNOWLEDGE_BASE, SECTIONS, Section, build_instructions
from app.replies import finish_replies
from app.usage import Tokens, cost_in_usd
from tests.test_planner import plan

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
    assert request["config"].system_instruction == build_instructions([Section.PROGRAMS_OVERVIEW])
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


def test_knowledge_base_splits_into_all_nine_sections_with_tables_intact():
    assert list(SECTIONS) == list(Section)
    for section, body in SECTIONS.items():
        assert body, f"Section {section} is empty"
    # Every non-blank line from Section 1 onward is preserved across the 9 sections.
    from_section_one = KNOWLEDGE_BASE[KNOWLEDGE_BASE.index("1.  About Alumnx AI Labs") :]
    expected_lines = [line.strip() for line in from_section_one.splitlines() if line.strip()]
    actual_lines = [
        line.strip()
        for body in SECTIONS.values()
        for line in body.splitlines()
        if line.strip()
    ]
    assert actual_lines == expected_lines
    assert "₹20,060 incl. GST" in SECTIONS[Section.PROGRAMS_OVERVIEW]
    assert "₹25,000 incl. GST" in SECTIONS[Section.PROGRAMS_OVERVIEW]
    assert "₹1,25,000" in SECTIONS[Section.PROGRAMS_OVERVIEW]
    assert "18 Jan to 26 Feb 2027" in SECTIONS[Section.ACCELERATOR]
    assert "support@alumnx.com" in SECTIONS[Section.ABOUT]


async def test_answer_gets_only_selected_kb_sections(signed_in, fake_gemini):
    fake_gemini.plan = plan(
        ["answer_from_kb"],
        category="fees_plans",
        kb_sections=["3_programs_overview_fees", "3.1_accelerator"],
    )
    client = await signed_in("asha@example.com")
    await ask(client, await start_chat(client), "What does the Accelerator cost?")
    instructions = fake_gemini.requests[-1]["config"].system_instruction
    assert "₹20,060 incl. GST" in instructions
    assert "18 Jan to 26 Feb 2027" in instructions
    assert "pet vet clinic" not in instructions
    assert "FDE Talent Hunt" not in instructions or "6.  FDE Talent Hunt" not in instructions


async def test_greeting_sends_zero_kb_sections(signed_in, fake_gemini):
    fake_gemini.plan = plan(["answer_from_kb"], category="other", kb_sections=[])
    client = await signed_in("asha@example.com")
    await ask(client, await start_chat(client), "Hi!")
    instructions = fake_gemini.requests[-1]["config"].system_instruction
    assert "No knowledge base sections needed" in instructions
    assert "₹20,060 incl. GST" not in instructions
    assert "About Vijender Pochampally" not in instructions


async def test_planner_failure_falls_back_to_full_knowledge_base(signed_in, fake_gemini):
    fake_gemini.plan_error = RuntimeError("planner down")
    client = await signed_in("asha@example.com")
    await ask(client, await start_chat(client), "What does the Accelerator cost?")
    instructions = fake_gemini.requests[-1]["config"].system_instruction
    assert KNOWLEDGE_BASE in instructions
