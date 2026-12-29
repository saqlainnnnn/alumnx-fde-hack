from datetime import datetime
from typing import Annotated
from uuid import UUID

import asyncpg
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints

from app.auth import CurrentUser, Pool
from app.config import settings
from app.limits import count_use, require_budget
from app.messages import Message, message_page, reopen_failed_message, save_message
from app.replies import stream_replies
from app.usage import StageUsage, usage_of_chat

router = APIRouter(prefix="/api/conversations")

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
    return await message_page(pool, conversation_id, before)


@router.get("/{conversation_id}/usage")
async def get_usage(conversation_id: UUID, user: CurrentUser, pool: Pool) -> list[StageUsage]:
    await require_conversation(pool, conversation_id, user.id)
    return await usage_of_chat(pool, conversation_id)


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID, new_message: NewMessage, user: CurrentUser, pool: Pool
) -> StreamingResponse:
    await require_conversation(pool, conversation_id, user.id)
    await require_budget(pool)
    await count_use(pool, user.id, "messages")
    message = await save_message(pool, conversation_id, "user", new_message.content)
    return stream_replies(pool, user.id, conversation_id, message)


@router.post("/{conversation_id}/messages/{message_id}/retry")
async def retry_message(
    conversation_id: UUID, message_id: int, user: CurrentUser, pool: Pool
) -> StreamingResponse:
    """Answers a failed message again, without saving or counting it twice."""
    await require_conversation(pool, conversation_id, user.id)
    await require_budget(pool)
    message = await reopen_failed_message(pool, conversation_id, message_id)
    if message is None:
        raise HTTPException(409, "This message can't be retried. Please send it again.")
    return stream_replies(pool, user.id, conversation_id, message)
