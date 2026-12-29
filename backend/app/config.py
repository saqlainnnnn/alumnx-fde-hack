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


settings = Settings()
