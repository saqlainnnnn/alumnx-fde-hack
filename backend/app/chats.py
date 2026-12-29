import asyncio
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
from app.planner import Plan, Tool, make_plan
from app.summaries import queue_summary
from app.tools import run_tool
from app.usage import StageUsage, usage_by_message, usage_of_chat

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/conversations")

TITLE_LENGTH = 60
SHUTDOWN_WAIT_SECONDS = 20
REPLY_FAILED = "I couldn't answer just now. Your message is saved. Please try again in a moment."
STREAM_HEADERS = {
    # no-transform and X-Accel-Buffering ask proxies not to hold back the stream.
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
}

# Keeps running replies from being garbage collected.
reply_tasks: set[asyncio.Task] = set()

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
    # Only on user messages: what it cost to reply to them.
    usage: list[StageUsage] = []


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
    usage = await usage_by_message(pool, [row["id"] for row in rows])
    return [Message(**row, usage=usage.get(row["id"], [])) for row in reversed(rows)]


@router.get("/{conversation_id}/usage")
async def get_usage(conversation_id: UUID, user: CurrentUser, pool: Pool) -> list[StageUsage]:
    await require_conversation(pool, conversation_id, user.id)
    return await usage_of_chat(pool, conversation_id)


def stream_event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def done_event(pool: asyncpg.Pool, conversation_id: UUID, message_id: int) -> str:
    message_usage = (await usage_by_message(pool, [message_id])).get(message_id, [])
    chat_usage = await usage_of_chat(pool, conversation_id)
    data = {
        "message_id": message_id,
        "message_usage": [stage.model_dump() for stage in message_usage],
        "chat_usage": [stage.model_dump() for stage in chat_usage],
    }
    return stream_event("done", data)


async def write_one_reply(
    tool: Tool,
    plan: Plan,
    pool: asyncpg.Pool,
    conversation_id: UUID,
    message_id: int,
    events: asyncio.Queue,
) -> None:
    parts = []
    async for text in run_tool(tool, plan, pool, conversation_id, message_id):
        parts.append(text)
        events.put_nowait(stream_event("text", {"text": text}))
    reply = await save_message(pool, conversation_id, "assistant", "".join(parts).strip())
    events.put_nowait(stream_event("reply", reply.model_dump(mode="json")))


async def write_replies(
    pool: asyncpg.Pool,
    user_id: UUID,
    conversation_id: UUID,
    message_id: int,
    events: asyncio.Queue,
) -> None:
    """Plans, then saves one reply per tool. Puts stream events on the queue, then None."""
    try:
        plan = await make_plan(pool, user_id, conversation_id, message_id)
        for tool in plan.tools:
            await write_one_reply(tool, plan, pool, conversation_id, message_id, events)
        events.put_nowait(await done_event(pool, conversation_id, message_id))
        await queue_summary(pool, conversation_id)
    except Exception:
        logger.exception("Reply failed for message %s", message_id)
        events.put_nowait(stream_event("error", {"message": REPLY_FAILED}))
    finally:
        events.put_nowait(None)


async def reply_events(user_message: Message, events: asyncio.Queue) -> AsyncIterator[str]:
    yield stream_event("saved", user_message.model_dump(mode="json"))
    while (event := await events.get()) is not None:
        yield event


async def finish_replies() -> None:
    """Lets replies in progress finish when the server is shutting down."""
    if reply_tasks:
        await asyncio.wait(reply_tasks, timeout=SHUTDOWN_WAIT_SECONDS)


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID, new_message: NewMessage, user: CurrentUser, pool: Pool
) -> StreamingResponse:
    await require_conversation(pool, conversation_id, user.id)
    user_message = await save_message(pool, conversation_id, "user", new_message.content)
    events = asyncio.Queue()
    # A separate task, so the reply is still saved if the user closes the page.
    task = asyncio.create_task(
        write_replies(pool, user.id, conversation_id, user_message.id, events)
    )
    reply_tasks.add(task)
    task.add_done_callback(reply_tasks.discard)
    return StreamingResponse(
        reply_events(user_message, events),
        media_type="text/event-stream",
        headers=STREAM_HEADERS,
    )
