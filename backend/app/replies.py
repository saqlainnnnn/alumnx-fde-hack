"""Writes the replies to a message and streams them to the browser."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
from fastapi.responses import StreamingResponse
from google.genai import errors

from app.messages import Message, finished_tools, save_message, set_reply_status
from app.planner import Plan, Tool, make_plan
from app.summaries import queue_summary
from app.tools import run_tool
from app.usage import usage_by_message, usage_of_chat

logger = logging.getLogger(__name__)

# Covers planning and every tool. Must stay below REPLY_ABANDONED_AFTER.
REPLY_TIMEOUT_SECONDS = 90
SHUTDOWN_WAIT_SECONDS = 20
BUSY_CODES = {429, 503}
BUSY = "The AI is very busy right now, so I couldn't reply. Your message is saved."
FAILED = "Something went wrong and I couldn't reply. Your message is saved."
STREAM_HEADERS = {
    # no-transform and X-Accel-Buffering ask proxies not to hold back the stream.
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
}

# Keeps running replies from being garbage collected.
reply_tasks: set[asyncio.Task] = set()


def stream_event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


def explain_failure(error: Exception, message_id: int) -> str:
    """Logs what happened and returns a message for the user."""
    if isinstance(error, errors.APIError):
        logger.warning("Gemini failed for message %s: %s", message_id, error.code)
        return BUSY if error.code in BUSY_CODES else FAILED
    if isinstance(error, TimeoutError):
        logger.warning("Reply to message %s took too long", message_id)
        return BUSY
    logger.error("Reply failed for message %s", message_id, exc_info=error)
    return FAILED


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
    content = "".join(parts).strip()
    reply = await save_message(pool, conversation_id, "assistant", content, tool.value)
    events.put_nowait(stream_event("reply", reply.model_dump(mode="json")))


async def run_plan(
    pool: asyncpg.Pool,
    user_id: UUID,
    conversation_id: UUID,
    message_id: int,
    events: asyncio.Queue,
) -> str | None:
    """Runs every tool, even if one fails. Returns what to tell the user if any did."""
    failure = None
    already_done = await finished_tools(pool, conversation_id, message_id)
    plan = await make_plan(pool, user_id, conversation_id, message_id)
    for tool in plan.tools:
        if tool in already_done:
            continue
        try:
            await write_one_reply(tool, plan, pool, conversation_id, message_id, events)
        except Exception as error:
            failure = explain_failure(error, message_id)
            # Tells the browser to drop the half-written reply.
            events.put_nowait(stream_event("discard", {}))
    return failure


async def final_event(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int, failure: str | None
) -> str:
    message_usage = (await usage_by_message(pool, [message_id])).get(message_id, [])
    chat_usage = await usage_of_chat(pool, conversation_id)
    data = {
        "message_id": message_id,
        "message_usage": [stage.model_dump() for stage in message_usage],
        "chat_usage": [stage.model_dump() for stage in chat_usage],
        "failure": failure,
    }
    return stream_event("done", data)


async def write_replies(
    pool: asyncpg.Pool,
    user_id: UUID,
    conversation_id: UUID,
    message_id: int,
    events: asyncio.Queue,
) -> None:
    """Puts stream events on the queue, then None at the end."""
    try:
        try:
            async with asyncio.timeout(REPLY_TIMEOUT_SECONDS):
                failure = await run_plan(pool, user_id, conversation_id, message_id, events)
        except Exception as error:
            failure = explain_failure(error, message_id)
        await set_reply_status(pool, message_id, "failed" if failure else "done")
        events.put_nowait(await final_event(pool, conversation_id, message_id, failure))
        await queue_summary(pool, conversation_id)
    except Exception:
        # The stream ends without a final event, so the browser checks the saved status itself.
        logger.exception("Could not finish the reply to message %s", message_id)
    finally:
        events.put_nowait(None)


async def reply_events(user_message: Message, events: asyncio.Queue) -> AsyncIterator[str]:
    yield stream_event("saved", user_message.model_dump(mode="json"))
    while (event := await events.get()) is not None:
        yield event


def stream_replies(
    pool: asyncpg.Pool, user_id: UUID, conversation_id: UUID, message: Message
) -> StreamingResponse:
    events = asyncio.Queue()
    # A separate task, so the reply is still saved if the user closes the page.
    task = asyncio.create_task(write_replies(pool, user_id, conversation_id, message.id, events))
    reply_tasks.add(task)
    task.add_done_callback(reply_tasks.discard)
    return StreamingResponse(
        reply_events(message, events), media_type="text/event-stream", headers=STREAM_HEADERS
    )


async def finish_replies() -> None:
    """Lets replies in progress finish when the server is shutting down."""
    if reply_tasks:
        await asyncio.wait(reply_tasks, timeout=SHUTDOWN_WAIT_SECONDS)
