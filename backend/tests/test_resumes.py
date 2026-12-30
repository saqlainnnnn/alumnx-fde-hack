import asyncio
import io
import json
import logging

import pytest
from docx import Document

from app import resume_files
from app.config import settings
from app.jobs import UNAVAILABLE
from app.resume_files import UnreadableFileError, extract_text
from app.resumes import FINDING_SKILLS, GAVE_UP, NO_TEXT, NOT_A_RESUME, READING_FILE
from app.worker import run_next_job

RESUME_TEXT = (
    "Asha Test, Hyderabad. Backend developer at Example Labs since 2023, working mostly with "
    "Python and FastAPI. B.Tech in Computer Science, 2023. Secret marker: kiwi-pancake."
)


def make_pdf(text: str) -> bytes:
    """A small PDF with one line of text."""
    page = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 2000 800] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(page), page),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = b"%PDF-1.4\n"
    for number, content in enumerate(objects, start=1):
        data += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    return data + b"trailer << /Root 1 0 R /Size 6 >>\n%%EOF"


def make_docx() -> bytes:
    document = Document()
    document.add_paragraph("Asha Test. Backend developer with experience building web services.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Skills"
    table.cell(0, 1).text = "Python, FastAPI, PostgreSQL, Docker and testing"
    file = io.BytesIO()
    document.save(file)
    return file.getvalue()


def profile(**changes) -> str:
    details = {
        "is_resume": True,
        "skills": ["Python", "FastAPI"],
        "years_of_experience": 3,
        "experience": ["Backend Developer at Example Labs (2023 to now)"],
        "qualifications": ["B.Tech in Computer Science, 2023"],
        "location": "Hyderabad",
        "job_titles": ["backend developer"],
    }
    return json.dumps(details | changes)


@pytest.fixture
def pool(running_app):
    return running_app.state.pool


async def start_chat(client) -> str:
    conversation = (await client.post("/api/conversations")).json()
    return f"/api/conversations/{conversation['id']}"


async def upload(client, chat: str, data: bytes | None = None):
    return await client.post(f"{chat}/resume", content=data or make_pdf(RESUME_TEXT))


async def read(client, chat: str) -> list[dict]:
    return (await client.get(f"{chat}/messages")).json()


async def run_all_jobs(pool) -> None:
    await pool.execute("UPDATE background_jobs SET run_at = now()")
    while await run_next_job(pool):
        await pool.execute("UPDATE background_jobs SET run_at = now()")


async def test_pdf_becomes_a_summary_and_the_file_is_deleted(signed_in, pool, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    response = await upload(client, chat)
    assert response.status_code == 202
    assert response.json()["progress"] == READING_FILE
    [message] = await read(client, chat)
    assert (message["reply_status"], message["progress"]) == ("replying", READING_FILE)

    fake_gemini.plan = profile()
    await run_all_jobs(pool)
    message, reply, jobs = await read(client, chat)
    assert jobs["content"] == UNAVAILABLE
    assert (message["reply_status"], message["progress"]) == ("done", None)
    assert [stage["stage"] for stage in message["usage"]] == ["resume"]
    assert "Skills: Python, FastAPI\n" in reply["content"]
    assert "Experience: about 3 years\n- Backend Developer at Example Labs" in reply["content"]
    assert "- B.Tech in Computer Science, 2023" in reply["content"]
    assert await pool.fetchval("SELECT count(*) FROM resume_uploads") == 0
    assert "kiwi-pancake" in await pool.fetchval("SELECT text FROM resumes")


async def test_file_is_deleted_as_soon_as_its_text_is_out(
    signed_in, pool, fake_gemini, monkeypatch
):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat)
    fake_gemini.plan_error = RuntimeError("AI is down")
    await run_next_job(pool)
    row = await pool.fetchrow("SELECT file, text FROM resume_uploads")
    assert row["file"] is None and "kiwi-pancake" in row["text"]
    assert (await read(client, chat))[0]["progress"] == FINDING_SKILLS

    # The retry works from the text.
    fake_gemini.plan_error = None
    fake_gemini.plan = profile()
    monkeypatch.setattr(resume_files, "EXTRACTOR", "missing")
    await run_all_jobs(pool)
    assert "I've read your resume" in (await read(client, chat))[1]["content"]


async def test_docx_text_includes_tables():
    text = await extract_text(make_docx(), "docx")
    assert "Backend developer" in text and "PostgreSQL" in text


@pytest.mark.parametrize("data", [make_pdf(""), make_pdf("Page 1"), b"%PDF-1.7 broken"])
async def test_files_without_text_get_a_helpful_message(signed_in, pool, fake_gemini, data):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat, data)
    await run_all_jobs(pool)
    message, reply = await read(client, chat)
    assert (message["reply_status"], reply["content"]) == ("done", NO_TEXT)
    assert fake_gemini.plan_requests == []
    assert await pool.fetchval("SELECT count(*) FROM resume_uploads") == 0


async def test_slow_extraction_is_stopped(monkeypatch, tmp_path):
    sleeper = tmp_path / "sleeper.py"
    sleeper.write_text("import time\ntime.sleep(30)")
    monkeypatch.setattr(resume_files, "EXTRACTOR", sleeper)
    monkeypatch.setattr(resume_files, "EXTRACT_TIMEOUT_SECONDS", 0.2)
    with pytest.raises(UnreadableFileError):
        await asyncio.wait_for(extract_text(b"", "pdf"), timeout=5)


async def test_wrong_types_and_large_files_are_refused(signed_in, pool, monkeypatch):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    for data in [b"plain text", b"\xd0\xcf\x11\xe0 old Word file", b"PK\x03\x04 broken zip"]:
        response = await upload(client, chat, data)
        assert response.status_code == 415
        assert "PDF and DOCX" in response.json()["detail"]
    assert (await upload(client, chat, b"%PDF-" + b"x" * 5_000_000)).status_code == 413
    # Refused files leave nothing behind and do not count towards the daily limit.
    assert await read(client, chat) == []
    assert await pool.fetchval("SELECT count(*) FROM daily_use") == 0


async def test_daily_limit(signed_in, pool, fake_gemini, monkeypatch):
    monkeypatch.setattr(settings, "daily_resume_limit", 1)
    fake_gemini.plan = profile()
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat)
    await run_all_jobs(pool)
    response = await upload(client, chat)
    assert response.status_code == 429
    assert "limit of 1 resume" in response.json()["detail"]


async def test_new_resume_replaces_the_old_one_only_when_it_works(signed_in, pool, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    fake_gemini.plan = profile(skills=["Python"])
    await upload(client, chat)
    await run_all_jobs(pool)
    await upload(client, chat, make_pdf(""))
    await run_all_jobs(pool)
    fake_gemini.plan = profile(is_resume=False)
    await upload(client, chat)
    await run_all_jobs(pool)
    assert (await read(client, chat))[-1]["content"] == NOT_A_RESUME
    [saved] = await pool.fetch("SELECT profile FROM resumes")
    assert json.loads(saved["profile"])["skills"] == ["Python"]

    fake_gemini.plan = profile(skills=["React"])
    await upload(client, chat)
    await run_all_jobs(pool)
    [saved] = await pool.fetch("SELECT profile FROM resumes")
    assert json.loads(saved["profile"])["skills"] == ["React"]


async def test_two_uploads_at_once_keep_only_one(signed_in, pool):
    client = await signed_in("asha@example.com")
    chats = [await start_chat(client), await start_chat(client)]
    responses = await asyncio.gather(*(upload(client, chat) for chat in chats))
    assert sorted(response.status_code for response in responses) == [202, 409]
    assert await pool.fetchval("SELECT count(*) FROM messages") == 1


async def test_giving_up_tells_the_user_and_deletes_everything(
    signed_in, pool, fake_gemini, caplog
):
    caplog.set_level(logging.INFO)
    fake_gemini.plan_error = RuntimeError(RESUME_TEXT)
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat)
    await run_all_jobs(pool)
    message, reply = await read(client, chat)
    assert (message["reply_status"], reply["content"]) == ("done", GAVE_UP)
    assert len(fake_gemini.plan_requests) == 3
    assert await pool.fetchval("SELECT count(*) FROM resume_uploads") == 0
    assert "RuntimeError" in caplog.text
    assert "kiwi-pancake" not in caplog.text


async def test_upload_waiting_in_the_queue_is_not_shown_as_failed(signed_in, pool):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    message = (await upload(client, chat)).json()
    await pool.execute("UPDATE messages SET reply_started_at = now() - interval '5 minutes'")
    assert (await read(client, chat))[0]["reply_status"] == "replying"
    assert (await client.post(f"{chat}/messages/{message['id']}/retry")).status_code == 409


async def test_deleting_the_chat_deletes_an_unfinished_upload(signed_in, pool, fake_gemini):
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat)
    await client.delete(chat)
    assert await pool.fetchval("SELECT count(*) FROM resume_uploads") == 0


async def test_finished_resume_outlives_the_chat(signed_in, pool, fake_gemini):
    fake_gemini.plan = profile()
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat)
    await run_all_jobs(pool)
    await client.delete(chat)
    assert await pool.fetchval("SELECT count(*) FROM resumes") == 1


async def test_users_cannot_upload_to_each_others_chats(signed_in):
    asha = await signed_in("asha@example.com")
    ravi = await signed_in("ravi@example.com")
    assert (await upload(ravi, await start_chat(asha))).status_code == 404


async def test_resume_goes_to_the_ai_as_data(signed_in, pool, fake_gemini):
    fake_gemini.plan = profile()
    client = await signed_in("asha@example.com")
    await upload(client, await start_chat(client))
    await run_all_jobs(pool)
    [request] = fake_gemini.plan_requests
    prompt = request["contents"][0].parts[0].text
    assert "<resume>\nAsha Test" in prompt and prompt.endswith("</resume>")
    assert "Asha Test" not in request["config"].system_instruction
