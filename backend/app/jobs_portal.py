"""The only place that talks to the Alumnx Jobs portal."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import settings

logger = logging.getLogger(__name__)

# The portal also has post_job, which publishes a real job. Never add it here.
ALLOWED_TOOLS = frozenset({"search_jobs_by_keyword", "search_jobs_by_resume"})
# More than the portal has, because filtering by place and experience happens here.
RESULTS_PER_KEYWORD = 500

JOBS_FOUND = "Here are jobs matching"
NO_JOBS_FOUND = "No active jobs found"
# docs/jobs-portal.md shows the text this reads.
JOB_PATTERN = re.compile(
    r"^\d+\. \*\*(?P<title>.+)\*\*\s*\n"
    r"\s+Mode: (?P<mode>.*?) \| Location: (?P<location>.*) \| Experience: (?P<experience>.*?)\s*\n"
    r"\s+Apply: (?P<link>https://alumnx\.com/jobs/\S+)",
    re.MULTILINE,
)


class ToolNotAllowedError(Exception):
    """Something tried to use a portal tool other than the two searches."""


class PortalError(Exception):
    """The portal could not be reached, or sent something unexpected."""


@dataclass(frozen=True)
class Job:
    title: str
    mode: str
    location: str
    experience: str
    link: str


@asynccontextmanager
async def open_session() -> AsyncIterator[ClientSession]:
    link = settings.alumnx_mcp_url.get_secret_value()
    async with streamable_http_client(link) as (read_stream, write_stream, *_):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


async def call_tool(session: ClientSession, name: str, arguments: dict) -> str:
    if name not in ALLOWED_TOOLS:
        raise ToolNotAllowedError(name)
    result = await session.call_tool(name, arguments)
    if result.is_error:
        raise PortalError("The portal reported an error")
    return "\n".join(part.text for part in result.content if part.type == "text")


def read_jobs(text: str) -> list[Job]:
    if text.startswith(NO_JOBS_FOUND):
        return []
    jobs = [Job(**match.groupdict()) for match in JOB_PATTERN.finditer(text)]
    if not text.startswith(JOBS_FOUND) or not jobs:
        raise PortalError("The portal's reply had an unexpected format")
    return jobs


async def search_by_keywords(keywords: list[str]) -> list[list[Job]]:
    """One list of jobs for each keyword. Raises PortalError if the portal can't be used."""
    if not settings.alumnx_mcp_url.get_secret_value():
        logger.warning("Job search is off because ALUMNX_MCP_URL is not set")
        raise PortalError("No portal link")
    results = []
    try:
        async with asyncio.timeout(settings.jobs_timeout_seconds), open_session() as session:
            for keyword in keywords:
                arguments = {"keyword": keyword, "topN": RESULTS_PER_KEYWORD}
                text = await call_tool(session, "search_jobs_by_keyword", arguments)
                results.append(read_jobs(text))
    except Exception as error:
        # The error text can contain the portal link, so only its type is logged.
        logger.warning("The jobs portal failed: %s", describe(error))
        raise PortalError("The jobs portal failed") from None
    return results


def describe(error: Exception) -> str:
    """The MCP library wraps errors in groups, so this names what is inside."""
    if isinstance(error, ExceptionGroup):
        return ", ".join(describe(inner) for inner in error.exceptions)
    return type(error).__name__
