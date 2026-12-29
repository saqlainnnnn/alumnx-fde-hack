import asyncio
import json
import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app import jobs_portal
from app.config import settings
from app.jobs import ASK_FOR_ROLE, NOT_PERSONALISED, UNAVAILABLE, find_jobs
from app.jobs_portal import PortalError, ToolNotAllowedError, call_tool, read_jobs
from app.planner import JobSearch

SECRET_PATH = "/mcp/secret-token"


def listing(title, link, mode="office", location="Pune, India", experience="2+ yrs") -> str:
    """One job, written exactly as the portal writes it."""
    return (
        f"1. **{title}**\n"
        f"   Mode: {mode} | Location: {location} | Experience: {experience}\n"
        f"   Apply: https://alumnx.com/jobs/{link}"
    )


class FakePortal:
    """Stands in for a connected MCP session and remembers what it was asked."""

    def __init__(self):
        self.jobs = {}
        self.calls = []
        self.is_error = False

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments["keyword"]))
        keyword = arguments["keyword"]
        text = f'No active jobs found matching "{keyword}".'
        if keyword in self.jobs:
            text = f'Here are jobs matching "{keyword}":\n\n' + "\n\n".join(self.jobs[keyword])
        content = [SimpleNamespace(type="text", text=text)]
        return SimpleNamespace(is_error=self.is_error, content=content)


@pytest.fixture
def portal(monkeypatch):
    fake = FakePortal()

    @asynccontextmanager
    async def open_session():
        yield fake

    monkeypatch.setattr(settings, "alumnx_mcp_url", SecretStr("https://portal.test/mcp"))
    monkeypatch.setattr(jobs_portal, "open_session", open_session)
    return fake


def search(*keywords, location=None, years=None) -> JobSearch:
    return JobSearch(keywords=list(keywords), location=location, years_of_experience=years)


def titles(reply: str) -> list[str]:
    return [line[3:] for line in reply.splitlines() if line[:1].isdigit()]


@pytest.mark.parametrize("name", ["post_job", "match_jobs", "get_recent_jobs", "POST_JOB", ""])
async def test_only_the_two_search_tools_can_be_called(portal, name):
    with pytest.raises(ToolNotAllowedError):
        await call_tool(portal, name, {"keyword": "React"})
    assert portal.calls == []


def test_the_allowlist_is_exactly_the_two_searches():
    assert jobs_portal.ALLOWED_TOOLS == {"search_jobs_by_keyword", "search_jobs_by_resume"}


async def test_reply_shows_title_reason_and_exact_link(portal):
    portal.jobs["React"] = [
        listing("React Developer", "aaaa1111", "hybrid", "Pune, India | India", "Fresher")
    ]
    reply = await find_jobs(search("React"))
    assert reply == (
        "Here are openings from the Alumnx Jobs portal for: React.\n\n"
        "1. React Developer\n"
        "Hybrid, Pune, India. Experience: Fresher\n"
        'Why: the title matches "React"\n'
        "https://alumnx.com/jobs/aaaa1111\n\n" + NOT_PERSONALISED
    )


async def test_results_are_merged_and_limited_to_five(portal):
    portal.jobs["Python"] = [listing(f"Python {n}", f"p{n}") for n in range(6)]
    portal.jobs["SQL"] = [listing("SQL Analyst", "s1"), listing("Python 0", "p0")]
    reply = await find_jobs(search("Python", "SQL"))
    assert titles(reply) == ["Python 0", "SQL Analyst", "Python 1", "Python 2", "Python 3"]


async def test_title_matches_come_first_and_only_match_whole_words(portal):
    portal.jobs["Java"] = [
        listing("JavaScript Developer", "j1"),
        listing("Senior Java Engineer", "j2"),
    ]
    reply = await find_jobs(search("Java"))
    assert titles(reply) == ["Senior Java Engineer", "JavaScript Developer"]
    assert "it came up in a search for Java" in reply


async def test_location_uses_old_and_new_city_names(portal):
    portal.jobs["React"] = [
        listing("Pune job", "r1"),
        listing("Bengaluru job", "r2", location="Bengaluru, India"),
    ]
    reply = await find_jobs(search("React", location="Bangalore"))
    assert titles(reply) == ["Bengaluru job"]


async def test_remote_and_experience_are_filtered(portal):
    portal.jobs["React"] = [
        listing("Senior remote", "r1", "remote", experience="10+ yrs"),
        listing("Junior office", "r2", experience="Fresher"),
        listing("Junior remote", "r3", "remote", "Remote, India", "0-2 yrs"),
    ]
    reply = await find_jobs(search("React", location="remote", years=0))
    assert "\nRemote, India. Experience: 0-2 yrs" in reply
    assert titles(reply) == ["Junior remote"]


async def test_senior_jobs_listed_as_fresher_come_last_for_freshers(portal):
    portal.jobs["Data"] = [
        listing("Lead Data Scientist", "d1", experience="Fresher"),
        listing("Data Analyst", "d2", experience="Fresher"),
    ]
    assert titles(await find_jobs(search("Data", years=0))) == [
        "Data Analyst",
        "Lead Data Scientist",
    ]


async def test_closest_jobs_are_labelled_when_none_fit(portal):
    portal.jobs["React"] = [listing("Pune job", "r1")]
    reply = await find_jobs(search("React", location="Kochi"))
    assert reply.startswith("No opening fits all of this: React, Kochi.")
    assert titles(reply) == ["Pune job"]


async def test_no_results_never_invents_a_job(portal):
    reply = await find_jobs(search("Astronaut"))
    assert reply.startswith("I found no openings")
    assert "https://" not in reply


async def test_general_endings_are_dropped_when_nothing_is_found(portal):
    portal.jobs["React"] = [listing("React job", "r1")]
    assert titles(await find_jobs(search("React developer"))) == ["React job"]
    assert [keyword for _, keyword in portal.calls] == ["React developer", "React"]


async def test_search_without_a_role(portal):
    portal.jobs["fresher"] = [listing("Trainee", "t1", experience="Fresher")]
    assert await find_jobs(None) == ASK_FOR_ROLE
    assert await find_jobs(search()) == ASK_FOR_ROLE
    assert titles(await find_jobs(search(years=0))) == ["Trainee"]


@pytest.mark.parametrize(
    "text",
    [
        "Internal error",
        "",
        "Here are jobs matching nothing",
        'Here are jobs matching "x":\n\n'
        + listing("Fake", "f1").replace("https://alumnx.com", "https://evil.test"),
    ],
)
def test_unexpected_portal_text_is_an_error(text):
    with pytest.raises(PortalError):
        read_jobs(text)


async def test_portal_errors_and_a_missing_link_are_explained(portal, monkeypatch):
    portal.is_error = True
    assert await find_jobs(search("React")) == UNAVAILABLE
    monkeypatch.setattr(settings, "alumnx_mcp_url", SecretStr(""))
    assert await find_jobs(search("React")) == UNAVAILABLE


@pytest.mark.parametrize("failure", ["refused", "error page", "too slow"])
async def test_chat_survives_a_broken_portal_and_never_logs_the_link(
    signed_in, fake_gemini, monkeypatch, caplog, failure
):
    async def answer(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        if failure == "error page":
            writer.write(b"HTTP/1.1 500 Oops\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        else:
            await asyncio.sleep(1)
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    if failure == "refused":
        server.close()
    link = f"http://127.0.0.1:{port}{SECRET_PATH}"
    monkeypatch.setattr(settings, "alumnx_mcp_url", SecretStr(link))
    monkeypatch.setattr(settings, "jobs_timeout_seconds", 0.5)
    caplog.set_level(logging.INFO)

    plan = json.loads(fake_gemini.plan)
    plan["tools"] = ["answer_from_kb", "find_jobs"]
    plan["job_search"] = {"keywords": ["React"], "location": None, "years_of_experience": None}
    fake_gemini.plan = json.dumps(plan)
    client = await signed_in("asha@example.com")
    chat = (await client.post("/api/conversations")).json()
    url = f"/api/conversations/{chat['id']}/messages"
    response = await client.post(url, json={"content": "What does it cost? Any React jobs?"})
    server.close()

    replies = [message["content"] for message in (await client.get(url)).json()[1:]]
    assert replies == ["The Standard plan costs ₹20,060.", UNAVAILABLE]
    assert "The jobs portal failed" in caplog.text
    assert "secret-token" not in caplog.text
    assert "secret-token" not in response.text
