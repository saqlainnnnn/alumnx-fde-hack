from decimal import Decimal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings come from environment variables. See .env.example."""

    model_config = SettingsConfigDict(env_file="../.env", extra="ignore")

    database_url: str
    database_pool_size: int = 10
    cookie_secure: bool = True
    session_days: int = 30
    max_message_characters: int = 4000
    page_size: int = 30

    gemini_api_key: SecretStr
    gemini_timeout_seconds: int = 30
    planning_timeout_seconds: float = 6
    # Needs a paid Gemini key. Creating a cache fails on a free one.
    knowledge_cache_enabled: bool = False
    recent_message_count: int = 10

    # Treat it like a password. Without it, job search is unavailable and chat still works.
    alumnx_mcp_url: SecretStr = SecretStr("")
    jobs_timeout_seconds: float = 10

    max_resume_bytes: int = 5_000_000

    daily_message_limit: int = 30
    daily_resume_limit: int = 5
    # For the whole app. Reaching it stops all AI calls until midnight in India.
    # Sized for the ₹50 credit budget; override with DAILY_SPEND_CAP_USD.
    daily_spend_cap_usd: Decimal = Decimal("0.50")

    # How many background jobs run at once.
    worker_count: int = 2


settings = Settings()
