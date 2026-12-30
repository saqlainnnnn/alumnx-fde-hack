"""Saves and reads chat messages."""

from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

import asyncpg
from pydantic import BaseModel

from app.config import settings
from app.usage import StageUsage, usage_by_message

TITLE_LENGTH = 60
# A reply always ends before this. If one is still open, the server stopped while writing it.
REPLY_ABANDONED_AFTER = timedelta(minutes=2)

# The queue has its own retries, so a message it is working on is never abandoned.
IN_QUEUE = """
    EXISTS (
        SELECT 1 FROM background_jobs
        WHERE message_id = messages.id AND status IN ('queued', 'running')
    )
"""

COLUMNS = f"""
    id, role, content, created_at, progress,
    CASE
        WHEN reply_status = 'replying' AND reply_started_at < now() - $1::interval
            AND NOT {IN_QUEUE}
        THEN 'failed'
        ELSE reply_status
    END AS reply_status
"""


class Message(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    # These only matter on user messages: whether it was answered, how far a slow reply has got,
    # and what it cost.
    reply_status: Literal["replying", "done", "failed"]
    progress: str | None = None
    usage: list[StageUsage] = []


async def insert_message(
    connection: asyncpg.Connection,
    conversation_id: UUID,
    role: str,
    content: str,
    tool: str | None = None,
) -> Message:
    """Must run inside a transaction."""
    row = await connection.fetchrow(
        f"""
        INSERT INTO messages (conversation_id, role, content, tool, reply_status)
        VALUES ($2, $3, $4, $5, CASE WHEN $3 = 'user' THEN 'replying' ELSE 'done' END)
        RETURNING {COLUMNS}
        """,
        REPLY_ABANDONED_AFTER,
        conversation_id,
        role,
        content,
        tool,
    )
    # The first message becomes the chat title.
    await connection.execute(
        """
        UPDATE conversations
        SET updated_at = now(),
            title = CASE WHEN title = 'New chat' THEN $2 ELSE title END
        WHERE id = $1
        """,
        conversation_id,
        content[:TITLE_LENGTH],
    )
    return Message(**row)


async def save_message(
    pool: asyncpg.Pool, conversation_id: UUID, role: str, content: str, tool: str | None = None
) -> Message:
    async with pool.acquire() as connection, connection.transaction():
        return await insert_message(connection, conversation_id, role, content, tool)


async def message_page(
    pool: asyncpg.Pool, conversation_id: UUID, before: int | None
) -> list[Message]:
    rows = await pool.fetch(
        f"""
        SELECT {COLUMNS} FROM messages
        WHERE conversation_id = $2 AND ($3::bigint IS NULL OR id < $3)
        ORDER BY id DESC
        LIMIT $4
        """,
        REPLY_ABANDONED_AFTER,
        conversation_id,
        before,
        settings.page_size,
    )
    usage = await usage_by_message(pool, [row["id"] for row in rows])
    return [Message(**row, usage=usage.get(row["id"], [])) for row in reversed(rows)]


async def reopen_failed_message(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int
) -> Message | None:
    """Marks a failed message as being answered again. Returns None if it can't be retried.
    It is one statement, so two retries at once can't both start."""
    row = await pool.fetchrow(
        f"""
        UPDATE messages SET reply_status = 'replying', reply_started_at = now()
        WHERE id = $2 AND conversation_id = $3 AND role = 'user'
            AND (
                reply_status = 'failed'
                OR (reply_status = 'replying' AND reply_started_at < now() - $1::interval)
            )
            AND NOT {IN_QUEUE}
            AND NOT EXISTS (
                SELECT 1 FROM messages AS later
                WHERE later.conversation_id = $3 AND later.role = 'user' AND later.id > $2
            )
        RETURNING {COLUMNS}
        """,
        REPLY_ABANDONED_AFTER,
        message_id,
        conversation_id,
    )
    return Message(**row) if row else None


async def set_reply_status(pool: asyncpg.Pool, message_id: int, status: str) -> None:
    await pool.execute("UPDATE messages SET reply_status = $2 WHERE id = $1", message_id, status)


async def set_progress(
    database: asyncpg.Pool | asyncpg.Connection, message_id: int, progress: str
) -> None:
    await database.execute("UPDATE messages SET progress = $2 WHERE id = $1", message_id, progress)


async def finished_tools(pool: asyncpg.Pool, conversation_id: UUID, message_id: int) -> set[str]:
    """Tools that already replied to this message, so a retry only runs the ones that failed."""
    rows = await pool.fetch(
        """
        SELECT tool FROM messages
        WHERE conversation_id = $1 AND id > $2 AND role = 'assistant' AND tool IS NOT NULL
        """,
        conversation_id,
        message_id,
    )
    return {row["tool"] for row in rows}
