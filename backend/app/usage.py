"""Works out what each AI call costs and saves it."""

import tomllib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import asyncpg
from google.genai import types
from pydantic import BaseModel

MODELS = tomllib.loads((Path(__file__).parent / "models.toml").read_text())
ONE_MILLION = Decimal(1_000_000)


@dataclass
class Call:
    """What an AI call was for."""

    stage: str
    conversation_id: UUID
    # Empty for background work that no single message asked for.
    message_id: int | None


@dataclass
class Tokens:
    input: int
    cached: int
    output: int


def count_tokens(usage: types.GenerateContentResponseUsageMetadata) -> Tokens:
    written = usage.candidates_token_count or 0
    # Thinking is billed at the output price.
    thinking = usage.thoughts_token_count or 0
    return Tokens(
        input=usage.prompt_token_count or 0,
        cached=usage.cached_content_token_count or 0,
        output=written + thinking,
    )


def cost_in_usd(model: str, tokens: Tokens) -> Decimal:
    prices = MODELS["prices"][model]
    # Gemini counts cached tokens as part of the input.
    uncached = tokens.input - tokens.cached
    input_cost = uncached * Decimal(prices["input"])
    cached_cost = tokens.cached * Decimal(prices["cached_input"])
    output_cost = tokens.output * Decimal(prices["output"])
    return (input_cost + cached_cost + output_cost) / ONE_MILLION


async def save_usage(
    pool: asyncpg.Pool, call: Call, model: str, tokens: Tokens, duration_ms: int
) -> None:
    # Looking the ids up keeps the record even if the chat was deleted during the call.
    await pool.execute(
        """
        INSERT INTO llm_calls (
            conversation_id, message_id, stage, model,
            input_tokens, cached_tokens, output_tokens, cost_usd, duration_ms
        )
        VALUES (
            (SELECT id FROM conversations WHERE id = $1),
            (SELECT id FROM messages WHERE id = $2),
            $3, $4, $5, $6, $7, $8, $9
        )
        """,
        call.conversation_id,
        call.message_id,
        call.stage,
        model,
        tokens.input,
        tokens.cached,
        tokens.output,
        cost_in_usd(model, tokens),
        duration_ms,
    )


class StageUsage(BaseModel):
    """Tokens and estimated cost of one stage, such as planning or writing the answer."""

    stage: str
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    cost_usd: float


STAGE_TOTALS = """
    stage,
    sum(input_tokens)::int AS input_tokens,
    sum(cached_tokens)::int AS cached_tokens,
    sum(output_tokens)::int AS output_tokens,
    sum(cost_usd)::float AS cost_usd
"""


async def usage_by_message(
    pool: asyncpg.Pool, message_ids: list[int]
) -> dict[int, list[StageUsage]]:
    rows = await pool.fetch(
        f"""
        SELECT message_id, {STAGE_TOTALS} FROM llm_calls
        WHERE message_id = ANY($1::bigint[])
        GROUP BY message_id, stage
        ORDER BY message_id, min(id)
        """,
        message_ids,
    )
    usage = {}
    for row in rows:
        usage.setdefault(row["message_id"], []).append(StageUsage(**row))
    return usage


async def usage_of_chat(pool: asyncpg.Pool, conversation_id: UUID) -> list[StageUsage]:
    rows = await pool.fetch(
        f"""
        SELECT {STAGE_TOTALS} FROM llm_calls
        WHERE conversation_id = $1
        GROUP BY stage
        ORDER BY min(id)
        """,
        conversation_id,
    )
    return [StageUsage(**row) for row in rows]
