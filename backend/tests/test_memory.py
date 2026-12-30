from app.memory import delete_expired_resumes
from tests.test_matches import ranking, resume_listing
from tests.test_planner import plan
from tests.test_resumes import profile, read, run_all_jobs, start_chat, upload


async def test_new_chat_remembers_profile_and_goals_and_nothing_else(
    signed_in, running_app, fake_gemini, portal
):
    pool = running_app.state.pool
    client = await signed_in("asha@example.com")
    chat_one = await start_chat(client)
    fake_gemini.plan = profile(skills=["Python", "FastAPI"], location="Pune")
    await upload(client, chat_one)
    await run_all_jobs(pool)

    fake_gemini.plan = plan(["answer_from_kb"], goals=["Wants an FDE role in Pune"])
    await client.post(f"{chat_one}/messages", json={"content": "Secret chat-one topic: xylophone"})

    chat_two = await start_chat(client)
    fake_gemini.plan = plan(["answer_from_kb"])
    await client.post(f"{chat_two}/messages", json={"content": "Which program fits me?"})

    sent = " ".join(part.text for turn in fake_gemini.requests[-1]["contents"] for part in turn.parts)
    assert "Wants an FDE role in Pune" in sent
    assert "FastAPI" in sent
    assert "xylophone" not in sent


async def test_user_can_view_and_clear_goals(signed_in, fake_gemini):
    client = await signed_in("asha@example.com")
    assert (await client.get("/api/memory")).json() == {"goals": [], "resume": None}

    chat = await start_chat(client)
    fake_gemini.plan = plan(["answer_from_kb"], goals=["Become an FDE"])
    await client.post(f"{chat}/messages", json={"content": "I want to become an FDE"})
    assert (await client.get("/api/memory")).json()["goals"] == ["Become an FDE"]

    assert (await client.delete("/api/memory/goals")).status_code == 204
    assert (await client.get("/api/memory")).json()["goals"] == []


async def test_deleting_resume_cleans_text_profile_summaries_and_job_reasons_but_keeps_links(
    signed_in, running_app, fake_gemini, portal
):
    pool = running_app.state.pool
    portal.resume_jobs = [resume_listing("API Engineer", "aa11")]
    fake_gemini.ranking = ranking(("aa11", "strong", "You use FastAPI every day."))

    asha = await signed_in("asha@example.com")
    asha_chat = await start_chat(asha)
    fake_gemini.plan = profile(skills=["Python", "FastAPI"])
    await upload(asha, asha_chat)
    await run_all_jobs(pool)

    # Simulate a chat summary that repeated resume details.
    asha_chat_id = asha_chat.split("/")[-1]
    await pool.execute(
        "UPDATE conversations SET summary = 'Asha knows FastAPI', summary_until = 5 WHERE id = $1",
        asha_chat_id,
    )

    # Ravi also has a resume; deleting Asha's must never touch Ravi's.
    ravi = await signed_in("ravi@example.com")
    ravi_chat = await start_chat(ravi)
    fake_gemini.plan = profile(skills=["Rust"])
    await upload(ravi, ravi_chat)
    await run_all_jobs(pool)

    assert (await asha.get("/api/memory")).json()["resume"]["skills"] == ["Python", "FastAPI"]
    assert (await asha.delete("/api/memory/resume")).status_code == 204

    assert (await asha.get("/api/memory")).json()["resume"] is None
    assert await pool.fetchval(
        "SELECT count(*) FROM resumes WHERE user_id = (SELECT user_id FROM conversations WHERE id = $1)",
        asha_chat_id,
    ) == 0
    row = await pool.fetchrow(
        "SELECT summary, summary_until FROM conversations WHERE id = $1", asha_chat_id
    )
    assert (row["summary"], row["summary_until"]) == ("", 0)

    messages = await read(asha, asha_chat)
    contents = [message["content"] for message in messages]
    assert not any("I've read your resume" in text for text in contents)
    job_reply = contents[-1]
    assert "API Engineer" in job_reply
    assert "https://alumnx.com/jobs/aa11" in job_reply
    assert "Why:" not in job_reply
    assert "You use FastAPI every day." not in job_reply

    # Ravi's resume and messages stay intact.
    assert (await ravi.get("/api/memory")).json()["resume"]["skills"] == ["Rust"]
    assert any("I've read your resume" in m["content"] for m in await read(ravi, ravi_chat))


async def test_deleting_resume_cancels_in_flight_upload(signed_in, running_app, fake_gemini):
    pool = running_app.state.pool
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat)
    assert await pool.fetchval("SELECT count(*) FROM resume_uploads") == 1

    assert (await client.delete("/api/memory/resume")).status_code == 204
    assert await pool.fetchval("SELECT count(*) FROM resume_uploads") == 0
    [question] = await read(client, chat)
    assert (question["reply_status"], question["progress"]) == ("done", None)


async def test_clear_all_memory_removes_both_goals_and_resume(
    signed_in, running_app, fake_gemini, portal
):
    pool = running_app.state.pool
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.plan = profile(skills=["Python"])
    await upload(client, chat)
    await run_all_jobs(pool)
    fake_gemini.plan = plan(["answer_from_kb"], goals=["Move into AI"])
    await client.post(f"{chat}/messages", json={"content": "I want to move into AI"})

    assert (await client.delete("/api/memory")).status_code == 204
    assert (await client.get("/api/memory")).json() == {"goals": [], "resume": None}


async def test_resumes_expire_after_30_days(signed_in, running_app, fake_gemini, portal):
    pool = running_app.state.pool
    portal.resume_jobs = [resume_listing("API Engineer", "aa11")]
    fake_gemini.ranking = ranking(("aa11", "strong", "Matches your Python skills."))

    asha = await signed_in("asha@example.com")
    asha_chat = await start_chat(asha)
    fake_gemini.plan = profile(skills=["Python"])
    await upload(asha, asha_chat)
    await run_all_jobs(pool)

    ravi = await signed_in("ravi@example.com")
    ravi_chat = await start_chat(ravi)
    fake_gemini.plan = profile(skills=["Go"])
    await upload(ravi, ravi_chat)
    await run_all_jobs(pool)

    # Age Asha's resume past 30 days; keep Ravi's recent.
    await pool.execute(
        """
        UPDATE resumes SET created_at = now() - interval '31 days'
        WHERE user_id = (SELECT id FROM users WHERE email = 'asha@example.com')
        """
    )
    removed = await delete_expired_resumes(pool)
    assert removed == 1
    assert (await asha.get("/api/memory")).json()["resume"] is None
    assert (await ravi.get("/api/memory")).json()["resume"]["skills"] == ["Go"]
    asha_contents = [m["content"] for m in await read(asha, asha_chat)]
    assert not any("I've read your resume" in text for text in asha_contents)
    assert "Why:" not in asha_contents[-1]
    assert "https://alumnx.com/jobs/aa11" in asha_contents[-1]
