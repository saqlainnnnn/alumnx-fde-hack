import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints

from app.auth import CurrentUser, Pool
from app.config import settings
from app.replies import stream_reply

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/conversations")

TITLE_LENGTH = 60
STREAM_HEADERS = {
    # no-transform and X-Accel-Buffering ask proxies not to hold back the stream.
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
}

MessageText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=settings.max_message_characters
    ),
]


class Conversation(BaseModel):
    id: UUID
    title: str
    updated_at: datetime


class Message(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class NewMessage(BaseModel):
    content: MessageText


async def require_conversation(pool: asyncpg.Pool, conversation_id: UUID, user_id: UUID) -> None:
    owned = await pool.fetchval(
        "SELECT 1 FROM conversations WHERE id = $1 AND user_id = $2",
        conversation_id,
        user_id,
    )
    if owned is None:
        raise HTTPException(404, "Chat not found.")


async def save_message(
    pool: asyncpg.Pool, conversation_id: UUID, role: str, content: str
) -> Message:
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                INSERT INTO messages (conversation_id, role, content) VALUES ($1, $2, $3)
                RETURNING id, role, content, created_at
                """,
                conversation_id,
                role,
                content,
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


@router.post("", status_code=201)
async def create_conversation(user: CurrentUser, pool: Pool) -> Conversation:
    row = await pool.fetchrow(
        "INSERT INTO conversations (user_id) VALUES ($1) RETURNING id, title, updated_at",
        user.id,
    )
    return Conversation(**row)


@router.get("")
async def list_conversations(
    user: CurrentUser, pool: Pool, offset: Annotated[int, Query(ge=0)] = 0
) -> list[Conversation]:
    rows = await pool.fetch(
        """
        SELECT id, title, updated_at FROM conversations
        WHERE user_id = $1
            AND EXISTS (SELECT 1 FROM messages WHERE conversation_id = conversations.id)
        ORDER BY updated_at DESC, id DESC
        LIMIT $2 OFFSET $3
        """,
        user.id,
        settings.page_size,
        offset,
    )
    return [Conversation(**row) for row in rows]


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: UUID, user: CurrentUser, pool: Pool) -> None:
    """Also deletes the chat's messages, through the foreign key."""
    await require_conversation(pool, conversation_id, user.id)
    await pool.execute("DELETE FROM conversations WHERE id = $1", conversation_id)


@router.get("/{conversation_id}/messages")
async def list_messages(
    conversation_id: UUID, user: CurrentUser, pool: Pool, before: int | None = None
) -> list[Message]:
    """Returns one page, oldest first. Pass the oldest id as `before` for the page above."""
    await require_conversation(pool, conversation_id, user.id)
    rows = await pool.fetch(
        """
        SELECT id, role, content, created_at FROM messages
        WHERE conversation_id = $1 AND ($2::bigint IS NULL OR id < $2)
        ORDER BY id DESC
        LIMIT $3
        """,
        conversation_id,
        before,
        settings.page_size,
    )
    return [Message(**row) for row in reversed(rows)]


def stream_event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def reply_events(
    pool: asyncpg.Pool, conversation_id: UUID, user_message: Message
) -> AsyncIterator[str]:
    yield stream_event("saved", user_message.model_dump(mode="json"))
    try:
        parts = []
        async for part in stream_reply():
            parts.append(part)
            yield stream_event("text", {"text": part})
        reply = await save_message(pool, conversation_id, "assistant", "".join(parts).strip())
        yield stream_event("done", reply.model_dump(mode="json"))
    except Exception:
        logger.exception("Reply failed for conversation %s", conversation_id)
        yield stream_event("error", {"message": "Something went wrong. Your message is saved."})


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID, new_message: NewMessage, user: CurrentUser, pool: Pool
) -> StreamingResponse:
    await require_conversation(pool, conversation_id, user.id)
    user_message = await save_message(pool, conversation_id, "user", new_message.content)
    events = reply_events(pool, conversation_id, user_message)
    return StreamingResponse(events, media_type="text/event-stream", headers=STREAM_HEADERS)
