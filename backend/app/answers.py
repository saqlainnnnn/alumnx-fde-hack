"""Answers a question from the Knowledge Base."""

from collections.abc import AsyncIterator
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import asyncpg
from google.genai import types

from app.config import settings
from app.gemini import stream_text
from app.history import recent_messages
from app.knowledge import INSTRUCTIONS, knowledge_cache
from app.usage import Call

INDIA = ZoneInfo("Asia/Kolkata")
GEMINI_ROLES = {"user": "user", "assistant": "model"}


def build_contents(messages: list[asyncpg.Record], question: str | None) -> list[types.Content]:
    contents = []
    for message in messages:
        part = types.Part(text=message["content"])
        contents.append(types.Content(role=GEMINI_ROLES[message["role"]], parts=[part]))
    newest = contents[-1].parts
    if question:
        newest[0].text = question
    # The date goes in the newest turn, so the cached instructions never change.
    today = datetime.now(INDIA).strftime("%A, %d %B %Y")
    newest.append(types.Part(text=f"\n\n[From the app: today is {today}, in India.]"))
    return contents


async def stream_answer(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int, question: str | None
) -> AsyncIterator[str]:
    """Answers the newest message, or `question` in its place if one is given."""
    messages = await recent_messages(
        pool, conversation_id, message_id, settings.recent_message_count
    )
    call = Call(stage="answer", conversation_id=conversation_id, message_id=message_id)
    cache_name = await knowledge_cache.get_name()
    contents = build_contents(messages, question)
    async for text in stream_text(pool, call, INSTRUCTIONS, contents, cache_name):
        yield text
