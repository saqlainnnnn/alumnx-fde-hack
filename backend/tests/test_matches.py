import json
import logging

import pytest

from app.jobs import UNAVAILABLE
from app.jobs_portal import read_jobs
from app.matches import GAVE_UP, GOOD_MATCHES, NO_MATCHES, WEAK_MATCHES, is_clear_mismatch
from app.resumes import FINDING_JOBS
from app.worker import run_next_job
from tests.test_jobs import listing
from tests.test_planner import plan
from tests.test_resumes import profile, read, run_all_jobs, start_chat, upload


def resume_listing(title, link, experience="2-4 yrs", skills="Python, FastAPI") -> str:
    """One job, written as the portal's resume search writes it."""
    return (
        f"1. **{title}** at Example Labs\n"
        f"   Experience: {experience} | Location: Pune, India | Skills: {skills}\n"
        f"   Apply: https://alumnx.com/jobs/{link}"
    )


def ranking(*matches) -> str:
    keys = ("job_id", "fit", "reason")
    return json.dumps({"matches": [dict(zip(keys, match, strict=True)) for match in matches]})


@pytest.fixture
def pool(running_app):
    return running_app.state.pool


@pytest.fixture
def upload_resume(signed_in, pool, fake_gemini, portal):
    """Uploads a resume and returns the client, the chat and the reply with the jobs."""

    async def run(**changes):
        fake_gemini.plan = profile(**changes)
        client = await signed_in("asha@example.com")
        chat = await start_chat(client)
        await upload(client, chat)
        await run_all_jobs(pool)
        return client, chat, (await read(client, chat))[-1]["content"]

    return run


def jobs_sent(fake_gemini) -> list[dict]:
    """The jobs in the newest ranking prompt."""
    prompt = fake_gemini.plan_requests[-1]["contents"][0].parts[0].text
    lines = prompt.split("<jobs>\n")[1].split("\n</jobs>")[0].splitlines()
    return [json.loads(line) for line in lines]


async def test_upload_leads_to_ranked_jobs(upload_resume, portal, fake_gemini):
    portal.resume_jobs = [resume_listing("API Engineer", "aa11")]
    portal.jobs["backend developer"] = [
        listing("Backend Developer", "bb22"),
        listing("API Engineer", "aa11", mode="hybrid"),
    ]
    fake_gemini.ranking = ranking(
        ("bb22", "good", "You know Python."), ("aa11", "strong", "You use FastAPI daily.")
    )
    client, chat, reply = await upload_resume()
    assert reply.startswith(
        f"{GOOD_MATCHES}\n\n"
        "1. API Engineer at Example Labs\n"
        "Hybrid, Pune, India. Experience: 2-4 yrs\n"
        "Why: You use FastAPI daily.\n"
        "https://alumnx.com/jobs/aa11\n\n"
        "2. Backend Developer\n"
    )
    # The job found by both searches is sent once, with the details from both.
    assert [job["job_id"] for job in jobs_sent(fake_gemini)] == ["aa11", "bb22"]
    [question, _, _] = await read(client, chat)
    assert question["reply_status"] == "done"
    assert [stage["stage"] for stage in question["usage"]] == ["resume", "ranking"]


async def test_summary_shows_while_jobs_are_being_matched(signed_in, pool, fake_gemini, portal):
    fake_gemini.plan = profile()
    client = await signed_in("asha@example.com")
    chat = await start_chat(client)
    await upload(client, chat)
    await run_next_job(pool)
    question, summary = await read(client, chat)
    assert (question["reply_status"], question["progress"]) == ("replying", FINDING_JOBS)
    assert "I've read your resume" in summary["content"]
    assert (await upload(client, chat)).status_code == 409


async def test_invented_repeated_and_unsafe_matches_are_dropped(upload_resume, portal, fake_gemini):
    portal.resume_jobs = [resume_listing("Real", "aa11"), resume_listing("Other", "bb22")]
    fake_gemini.ranking = ranking(
        ("ffff0000", "strong", "Invented."),
        ("aa11", "strong", "Fits."),
        ("aa11", "good", "Again."),
        ("bb22", "strong", "Apply at https://evil.test"),
    )
    *_, reply = await upload_resume()
    assert reply.count("https://") == 1
    assert "https://alumnx.com/jobs/aa11" in reply


async def test_weak_matches_are_labelled_and_never_pad_the_list(upload_resume, portal, fake_gemini):
    portal.resume_jobs = [resume_listing(f"Job {n}", f"a{n}") for n in range(6)]
    weak = [(f"a{n}", "weak", "Only Python in common.") for n in range(6)]
    fake_gemini.ranking = ranking(*weak)
    client, chat, reply = await upload_resume()
    assert reply.startswith(WEAK_MATCHES)
    assert reply.count("https://") == 3

    fake_gemini.plan = plan(["find_jobs"])
    fake_gemini.ranking = ranking(("a5", "good", "Fits."), *weak[:5])
    await client.post(f"{chat}/messages", json={"content": "Find jobs for me"})
    reply = (await read(client, chat))[-1]["content"]
    assert reply.startswith(GOOD_MATCHES)
    assert reply.count("https://") == 1


async def test_nothing_suitable_is_said_plainly(upload_resume, portal, fake_gemini):
    portal.resume_jobs = [resume_listing("Chef", "aa11", skills="")]
    fake_gemini.ranking = ranking(("aa11", "unsuitable", "No."))
    *_, reply = await upload_resume()
    assert reply.startswith(NO_MATCHES)


@pytest.mark.parametrize(
    ("title", "experience", "years", "is_mismatch"),
    [
        ("Engineer", "6+ yrs", 3, True),
        ("Engineer", "5+ yrs", 3, False),
        ("Engineer", "6+ yrs", None, False),
        ("Engineer", "Not listed", 3, False),
        ("Senior Engineer", "Fresher", 0, True),
        ("Senior Engineer", "Fresher", 6, False),
        ("AI Intern", "Fresher", 6, True),
        ("AI Engineer", "Fresher", 6, False),
        ("Internal Tools Engineer", "3+ yrs", 6, False),
    ],
)
def test_only_clear_mismatches_are_dropped(title, experience, years, is_mismatch):
    text = "Here are jobs matching:\n\n" + resume_listing(title, "aa11", experience)
    [job] = read_jobs(text)
    assert is_clear_mismatch(job, years) == is_mismatch


async def test_asking_for_a_role_keeps_only_that_role(upload_resume, portal, fake_gemini):
    portal.resume_jobs = [resume_listing("Python Developer", "aa11")]
    portal.jobs["React"] = [
        listing("React Pune", "bb22"),
        listing("React Delhi", "cc33", location="Delhi, India"),
    ]
    client, chat, _ = await upload_resume()
    request = json.loads(plan(["find_jobs"]))
    request["job_search"] = {
        "keywords": ["React"],
        "location": "Pune",
        "years_of_experience": None,
    }
    fake_gemini.plan = json.dumps(request)
    fake_gemini.ranking = ranking(("bb22", "good", "Fits."))
    await client.post(f"{chat}/messages", json={"content": "React jobs in Pune"})
    assert [job["job_id"] for job in jobs_sent(fake_gemini)] == ["bb22"]
    assert "React Pune" in (await read(client, chat))[-1]["content"]


async def test_ranking_never_sees_the_resume_text(upload_resume, portal, fake_gemini, caplog):
    caplog.set_level(logging.INFO)
    portal.resume_jobs = [resume_listing("API Engineer", "aa11")]
    await upload_resume()
    assert "kiwi-pancake" in portal.calls[0][1]
    assert "kiwi-pancake" not in str(fake_gemini.plan_requests[-1]["contents"])
    assert "kiwi-pancake" not in caplog.text


async def test_portal_down_after_an_upload(upload_resume, portal):
    portal.is_error = True
    client, chat, reply = await upload_resume()
    assert reply == UNAVAILABLE
    assert (await read(client, chat))[0]["reply_status"] == "done"


async def test_failed_ranking_is_retried_then_explained(upload_resume, portal, fake_gemini):
    portal.resume_jobs = [resume_listing("API Engineer", "aa11")]
    fake_gemini.ranking = "not json"
    client, chat, reply = await upload_resume()
    assert reply == GAVE_UP
    question, summary, _ = await read(client, chat)
    assert question["reply_status"] == "done"
    assert "I've read your resume" in summary["content"]


async def test_one_users_resume_is_never_used_for_another(
    upload_resume, signed_in, portal, fake_gemini
):
    await upload_resume()
    ravi = await signed_in("ravi@example.com")
    chat = await start_chat(ravi)
    fake_gemini.plan = plan(["find_jobs"])
    portal.calls.clear()
    await ravi.post(f"{chat}/messages", json={"content": "Find jobs for me"})
    assert portal.calls == []
