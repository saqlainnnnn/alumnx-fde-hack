"""The only place that talks to Gemini."""

import time
from collections.abc import AsyncIterator
from functools import cache

import asyncpg
from google import genai
from google.genai import types

from app.config import settings
from app.usage import MODELS, Call, count_tokens, save_usage


class EmptyReplyError(Exception):
    """Gemini finished without writing any text."""


@cache
def get_client() -> genai.client.AsyncClient:
    options = types.HttpOptions(timeout=settings.gemini_timeout_seconds * 1000)
    client = genai.Client(api_key=settings.gemini_api_key.get_secret_value(), http_options=options)
    return client.aio


def build_config(
    stage: str, instructions: str, cache_name: str | None
) -> types.GenerateContentConfig:
    options = MODELS["stages"][stage]
    config = types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=options["thinking_level"]),
        max_output_tokens=options["max_output_tokens"],
    )
    # A cache already contains the instructions, and Gemini rejects sending both.
    if cache_name:
        config.cached_content = cache_name
    else:
        config.system_instruction = instructions
    return config


async def stream_text(
    pool: asyncpg.Pool,
    call: Call,
    instructions: str,
    contents: list[types.Content],
    cache_name: str | None = None,
) -> AsyncIterator[str]:
    """Yields the reply in pieces, then saves the token usage, even if the call fails midway."""
    model = MODELS["stages"][call.stage]["model"]
    config = build_config(call.stage, instructions, cache_name)
    started = time.perf_counter()
    usage = None
    has_text = False
    try:
        chunks = await get_client().models.generate_content_stream(
            model=model, contents=contents, config=config
        )
        async for chunk in chunks:
            usage = chunk.usage_metadata or usage
            if chunk.text:
                has_text = True
                yield chunk.text
    finally:
        if usage:
            duration_ms = round((time.perf_counter() - started) * 1000)
            await save_usage(pool, call, model, count_tokens(usage), duration_ms)
    if not has_text:
        raise EmptyReplyError
