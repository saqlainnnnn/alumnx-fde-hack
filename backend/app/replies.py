import asyncio
from collections.abc import AsyncIterator

PLACEHOLDER = (
    "Your message is saved. The AI is not connected yet, "
    "so this is a placeholder reply that tests streaming."
)
SECONDS_BETWEEN_WORDS = 0.05


async def stream_reply() -> AsyncIterator[str]:
    """Placeholder until Gemini is connected in ticket 02."""
    for word in PLACEHOLDER.split(" "):
        yield word + " "
        await asyncio.sleep(SECONDS_BETWEEN_WORDS)
