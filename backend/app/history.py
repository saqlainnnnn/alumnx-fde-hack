from uuid import UUID

import asyncpg

from app.config import settings

# Keeps a call small even if summaries fall far behind.
MOST_MESSAGES_SENT = 30


async def recent_messages(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int, limit: int
) -> list[asyncpg.Record]:
    """The latest messages up to and including this one, oldest first."""
    rows = await pool.fetch(
        """
        SELECT id, role, content FROM messages
        WHERE conversation_id = $1 AND id <= $2
        ORDER BY id DESC
        LIMIT $3
        """,
        conversation_id,
        message_id,
        limit,
    )
    return list(reversed(rows))


async def messages_since_summary(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int
) -> tuple[str, list[asyncpg.Record]]:
    """The summary and the recent messages, plus any older ones the summary is yet to cover."""
    chat = await pool.fetchrow(
        "SELECT summary, summary_until FROM conversations WHERE id = $1", conversation_id
    )
    messages = await recent_messages(pool, conversation_id, message_id, MOST_MESSAGES_SENT)
    recent_ids = {message["id"] for message in messages[-settings.recent_message_count :]}
    needed = []
    for message in messages:
        if message["id"] in recent_ids or message["id"] > chat["summary_until"]:
            needed.append(message)
    return chat["summary"], needed
