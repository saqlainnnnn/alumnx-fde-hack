"""Answers a question from the Knowledge Base."""

from collections.abc import AsyncIterator
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import asyncpg
from google.genai import types

from app.config import settings
from app.gemini import stream_text
from app.knowledge import INSTRUCTIONS, knowledge_cache
from app.usage import Call

INDIA = ZoneInfo("Asia/Kolkata")
GEMINI_ROLES = {"user": "user", "assistant": "model"}


async def recent_messages(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int
) -> list[asyncpg.Record]:
    """The latest messages up to and including this one, oldest first."""
    rows = await pool.fetch(
        """
        SELECT role, content FROM messages
        WHERE conversation_id = $1 AND id <= $2
        ORDER BY id DESC
        LIMIT $3
        """,
        conversation_id,
        message_id,
        settings.recent_message_count,
    )
    return list(reversed(rows))


def build_contents(messages: list[asyncpg.Record]) -> list[types.Content]:
    contents = []
    for message in messages:
        part = types.Part(text=message["content"])
        contents.append(types.Content(role=GEMINI_ROLES[message["role"]], parts=[part]))
    # The date goes in the newest turn, so the cached instructions never change.
    today = datetime.now(INDIA).strftime("%A, %d %B %Y")
    contents[-1].parts.insert(0, types.Part(text=f"[From the app: today is {today}, in India.]"))
    return contents


async def stream_answer(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int
) -> AsyncIterator[str]:
    messages = await recent_messages(pool, conversation_id, message_id)
    call = Call(stage="answer", conversation_id=conversation_id, message_id=message_id)
    cache_name = await knowledge_cache.get_name()
    contents = build_contents(messages)
    async for text in stream_text(pool, call, INSTRUCTIONS, contents, cache_name):
        yield text
