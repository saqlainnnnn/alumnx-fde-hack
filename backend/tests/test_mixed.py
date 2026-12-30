import json

from app.jobs import NOT_PERSONALISED
from app.matches import GOOD_MATCHES
from tests.test_jobs import listing
from tests.test_matches import ranking, resume_listing
from tests.test_planner import plan
from tests.test_resumes import profile, read, run_all_jobs, start_chat, upload


def mixed_plan(keywords: list[str], question: str, sections: list[str]) -> str:
    data = json.loads(
        plan(
            ["find_jobs", "answer_from_kb"],
            category="programs_curriculum",
            question=question,
            kb_sections=sections,
        )
    )
    data["job_search"] = {"keywords": keywords, "location": None, "years_of_experience": None}
    return json.dumps(data)


async def test_mixed_request_with_resume_sends_program_advice_first_then_ranked_jobs(
    signed_in, running_app, fake_gemini, portal
):
    pool = running_app.state.pool
    portal.resume_jobs = [resume_listing("AI Engineer", "aa11", skills="Python, FastAPI")]
    fake_gemini.ranking = ranking(("aa11", "strong", "Matches your Python and FastAPI skills."))

    client = await signed_in("asha@example.com")
    chat_one = await start_chat(client)
    fake_gemini.plan = profile(skills=["Python", "FastAPI"], years_of_experience=3, location="Pune")
    await upload(client, chat_one)
    await run_all_jobs(pool)

    fake_gemini.plan = plan(["answer_from_kb"], goals=["Move into an FDE role"])
    await client.post(f"{chat_one}/messages", json={"content": "I want to move into an FDE role"})

    # New chat: asks for both program advice and matching jobs in one message.
    chat_two = await start_chat(client)
    fake_gemini.reply = [
        "The AI FDE Accelerator fits your 3 years of Python and FastAPI experience."
    ]
    fake_gemini.plan = mixed_plan(
        keywords=[],
        question="Which program suits my resume?",
        sections=["3_programs_overview_fees", "3.1_accelerator"],
    )
    response = await client.post(
        f"{chat_two}/messages",
        json={"content": "Which program suits my resume, and what jobs fit me now?"},
    )
    assert response.text.count("event: reply") == 2
    assert response.text.count("event: done") == 1

    question, advice, jobs = await read(client, chat_two)
    assert question["reply_status"] == "done"
    assert [stage["stage"] for stage in question["usage"]] == ["planning", "answer", "ranking"]

    # First reply is program advice, grounded in KB + saved resume profile + goals.
    assert "AI FDE Accelerator" in advice["content"]
    answer_req = fake_gemini.requests[-1]
    assert "recommend one with a clear reason" in answer_req["config"].system_instruction
    assert "Never promise a job" in answer_req["config"].system_instruction
    sent_text = " ".join(part.text for turn in answer_req["contents"] for part in turn.parts)
    assert "Which program suits my resume?" in sent_text
    assert "FastAPI" in sent_text
    assert "Move into an FDE role" in sent_text

    # Second reply is ranked job matches with portal link.
    assert jobs["content"].startswith(GOOD_MATCHES)
    assert "AI Engineer" in jobs["content"]
    assert "https://alumnx.com/jobs/aa11" in jobs["content"]


async def test_mixed_request_without_resume_sends_answer_then_keyword_jobs(
    signed_in, fake_gemini, portal
):
    portal.jobs["Python"] = [listing("Python Developer", "bb22")]
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.plan = mixed_plan(
        keywords=["Python"],
        question="How much is the placement plan?",
        sections=["3_programs_overview_fees"],
    )
    await client.post(
        f"{chat}/messages",
        json={"content": "How much is the placement plan? Also show me Python jobs."},
    )
    _, advice, jobs = await read(client, chat)
    assert "₹20,060" in advice["content"]
    assert "Python Developer" in jobs["content"]
    assert "https://alumnx.com/jobs/bb22" in jobs["content"]
    assert NOT_PERSONALISED in jobs["content"]


async def test_mixed_request_retry_only_runs_the_failed_second_tool(
    signed_in, running_app, fake_gemini, portal
):
    pool = running_app.state.pool
    portal.resume_jobs = [resume_listing("AI Engineer", "aa11")]
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.plan = profile(skills=["Python"])
    await upload(client, chat)
    await run_all_jobs(pool)

    chat_two = await start_chat(client)
    fake_gemini.plan = mixed_plan(
        keywords=[],
        question="Which program suits my resume?",
        sections=["3_programs_overview_fees"],
    )
    # First attempt: answer succeeds, ranking fails on invalid JSON.
    fake_gemini.ranking = "not json"
    await client.post(
        f"{chat_two}/messages",
        json={"content": "Which program suits my resume, and what jobs fit me?"},
    )
    question, advice = await read(client, chat_two)
    assert question["reply_status"] == "failed"

    # Retry: answer is not duplicated; only ranking runs and succeeds.
    fake_gemini.ranking = ranking(("aa11", "strong", "Matches your Python skills."))
    retry = await client.post(f"{chat_two}/messages/{question['id']}/retry")
    assert retry.status_code == 200
    question, advice_after, jobs = await read(client, chat_two)
    assert question["reply_status"] == "done"
    assert advice_after["id"] == advice["id"]
    assert "https://alumnx.com/jobs/aa11" in jobs["content"]
