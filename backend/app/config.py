from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # PostgreSQL
    FRONTDESK_DATABASE_URL: str

    # Redis (DB 1 for FastAPI)
    FASTAPI_REDIS_URL: str = "redis://redis:6379/1"

    # Chatwoot
    FRONTEND_URL: str = "http://localhost:3000"
    CHATWOOT_BASE_URL: str = "http://chatwoot_rails:3000"
    CHATWOOT_ACCOUNT_ID: int = 1
    CHATWOOT_BOT_TOKEN: str = ""

    # Gemini
    GEMINI_API_KEY: str = ""
    GEMINI_CHAT_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBED_MODEL: str = "gemini-embedding-001"

    # Runtime Tuning
    DEBOUNCE_SECONDS: int = 5
    RAG_SIMILARITY_THRESHOLD: float = 0.65
    HUMAN_TICKET_COST_INR: float = 40.0
    STORE_MODE: str = "production"

    # n8n
    N8N_ESCALATION_WEBHOOK_URL: str = "http://n8n:5678/webhook/escalation-alert"


@lru_cache
def get_settings() -> Settings:
    return Settings()