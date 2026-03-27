"""
Config
------
All environment settings loaded via pydantic-settings.
Copy .env.example to .env and fill in values before running.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Database: SQLite by default (zero setup), swap to PostgreSQL for production
    DATABASE_URL: str = "sqlite:///./workflow.db"

    # Optional: add your Gemini API key for LLM-powered explanations
    # Without this, the /explain endpoint uses a rule-based fallback
    GEMINI_API_KEY: str = ""

    # App metadata
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
