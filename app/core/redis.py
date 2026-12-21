"""Optional Redis client and reusable caching helpers."""

from redis.asyncio import Redis

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_redis_client: Redis | None = None


async def init_redis() -> Redis | None:
    """Initialize the optional async Redis client."""
    global _redis_client
    if not settings.REDIS_ENABLED:
        logger.info("Redis is disabled; running without distributed cache or rate limiting.")
        return None

    client = Redis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
    await client.ping()
    _redis_client = client
    logger.info("Redis connection initialized.")
    return _redis_client


async def close_redis() -> None:
    """Close the Redis connection if open."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
        logger.info("Redis connection closed.")


def get_redis() -> Redis | None:
    """Return the active Redis client, or None if Redis is disabled."""
    return _redis_client


async def cache_get(key: str) -> str | None:
    """Fetch a value from Redis cache if enabled."""
    if _redis_client is None:
        return None
    return await _redis_client.get(key)


async def cache_set(key: str, value: str, ttl_seconds: int = 300) -> None:
    """Store a value in Redis cache with expiration if enabled."""
    if _redis_client is None:
        return
    await _redis_client.set(key, value, ex=ttl_seconds)


async def cache_delete(key: str) -> None:
    """Delete a single cache key if Redis is enabled."""
    if _redis_client is None:
        return
    await _redis_client.delete(key)


async def cache_invalidate_prefix(prefix: str) -> int:
    """Delete all keys matching a prefix using SCAN when Redis is enabled."""
    if _redis_client is None:
        return 0
    deleted = 0
    async for key in _redis_client.scan_iter(match=f"{prefix}*"):
        deleted += await _redis_client.delete(key)
    return deleted
