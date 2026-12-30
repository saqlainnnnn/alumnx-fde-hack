import asyncio
import json

import pytest

from app.config import settings
from app.jobs import ASK_FOR_ROLE


def plan(tools, category="jobs_resume", goals=None, question=None, kb_sections=None) -> str:
    if kb_sections is None:
        kb_sections = ["3_programs_overview_fees"] if "answer_from_kb" in tools else []
    return json.dumps(
        {
            "tools": tools,
            "kb_sections": kb_sections,
            "question_without_jobs": question,
            "job_search": None,
            "category": category,
            "goals": goals,
        }
    )


async def ask(client, question: str):
    conversation = (await client.post("/api/conversations")).json()
    url = f"/api/conversations/{conversation['id']}/messages"
    response = await client.post(url, json={"content": question})
    return response, (await client.get(url)).json()


async def test_plan_labels_the_message(signed_in, running_app):
    client = await signed_in("asha@example.com")
    await ask(client, "What does it cost?")
    rows = await running_app.state.pool.fetch("SELECT role, category FROM messages ORDER BY id")
    assert [tuple(row) for row in rows] == [("user", "fees_plans"), ("assistant", None)]


async def test_job_request_does_not_ask_the_knowledge_base(signed_in, fake_gemini):
    fake_gemini.plan = plan(["find_jobs"])
    client = await signed_in("asha@example.com")
    _, messages = await ask(client, "Find React jobs")
    assert [message["content"] for message in messages[1:]] == [ASK_FOR_ROLE]
    assert fake_gemini.requests == []


async def test_mixed_request_gets_the_answer_first_then_jobs(signed_in, fake_gemini):
    fake_gemini.plan = plan(["find_jobs", "answer_from_kb"], question="What does it cost?")
    client = await signed_in("asha@example.com")
    response, messages = await ask(client, "What does it cost, and any React jobs?")
    contents = [message["content"] for message in messages[1:]]
    assert contents == ["The Standard plan costs ₹20,060.", ASK_FOR_ROLE]
    assert fake_gemini.requests[0]["contents"][-1].parts[0].text == "What does it cost?"
    assert messages[0]["content"] == "What does it cost, and any React jobs?"
    assert response.text.count("event: reply") == 2
    assert response.text.count("event: done") == 1


@pytest.mark.parametrize(
    "bad_plan",
    [
        "not json",
        plan([]),
        plan(["post_job"]),
        plan(["find_jobs"], category="unknown"),
        plan(["answer_from_kb"], kb_sections=["nonexistent"]),
    ],
)
async def test_bad_plan_falls_back_to_an_answer(signed_in, running_app, fake_gemini, bad_plan):
    fake_gemini.plan = bad_plan
    client = await signed_in("asha@example.com")
    _, messages = await ask(client, "Hello")
    assert messages[1]["content"] == "The Standard plan costs ₹20,060."
    assert await running_app.state.pool.fetchval("SELECT max(category) FROM messages") is None


async def test_planner_outage_falls_back_without_logging_the_message(
    signed_in, fake_gemini, caplog
):
    fake_gemini.plan_error = RuntimeError("private text")
    client = await signed_in("asha@example.com")
    response, _ = await ask(client, "Hello")
    assert "event: done" in response.text
    assert "Planning failed" in caplog.text
    assert "private text" not in caplog.text


async def test_slow_planner_falls_back_to_an_answer(signed_in, fake_gemini, monkeypatch):
    async def too_slow(**_):
        await asyncio.sleep(5)

    monkeypatch.setattr(settings, "planning_timeout_seconds", 0.05)
    monkeypatch.setattr(fake_gemini, "generate_content", too_slow)
    client = await signed_in("asha@example.com")
    _, messages = await ask(client, "Hello")
    assert messages[1]["content"] == "The Standard plan costs ₹20,060."


async def test_goals_are_kept_until_the_plan_changes_them(signed_in, running_app, fake_gemini):
    client = await signed_in("asha@example.com")
    await signed_in("ravi@example.com")
    fake_gemini.plan = plan(["answer_from_kb"], goals=["Wants an FDE role"])
    await ask(client, "I want to be an FDE")
    fake_gemini.plan = plan(["answer_from_kb"])
    await ask(client, "What does it cost?")

    assert "Wants an FDE role" in fake_gemini.plan_requests[-1]["contents"][0].parts[0].text
    rows = await running_app.state.pool.fetch("SELECT email, goals FROM users ORDER BY email")
    assert [tuple(row) for row in rows] == [
        ("asha@example.com", ["Wants an FDE role"]),
        ("ravi@example.com", []),
    ]
