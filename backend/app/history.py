from uuid import UUID

import asyncpg


async def recent_messages(
    pool: asyncpg.Pool, conversation_id: UUID, message_id: int, limit: int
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
        limit,
    )
    return list(reversed(rows))
