import redis.asyncio as redis
from app.config import get_settings

_redis_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    """Return a shared async Redis client pinned to DB 1."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = redis.from_url(
            settings.FASTAPI_REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_client


async def close_redis() -> None:
    """Close the Redis connection pool cleanly on app shutdown."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None