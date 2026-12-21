"""Rate limiting dependency with Redis support and local in-memory fallback.

Note on local fallback:
When Redis is disabled (`REDIS_ENABLED=false`), rate limiting uses an in-memory
per-process dictionary. In multi-worker deployments (e.g., `WORKERS > 1`), each
worker maintains its own independent counter, so effective limits scale by the
number of workers. Enable Redis for accurate distributed rate limiting.
"""

import asyncio
import time
from collections import defaultdict

from fastapi import Request

from app.core.config import settings
from app.core.exceptions import RateLimitException
from app.core.logging import get_logger
from app.core.redis import get_redis

logger = get_logger(__name__)


class _InMemoryRateLimitStore:
    """Thread/async-safe per-process fixed-window counter store."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[int, float]] = defaultdict(lambda: (0, 0.0))
        self._lock = asyncio.Lock()

    async def increment(self, key: str, window_seconds: int) -> int:
        now = time.monotonic()
        async with self._lock:
            count, expires_at = self._buckets[key]
            if now >= expires_at:
                count = 1
                expires_at = now + window_seconds
            else:
                count += 1
            self._buckets[key] = (count, expires_at)

            # Opportunistic cleanup when store grows
            if len(self._buckets) > 10_000:
                expired = [k for k, (_, exp) in self._buckets.items() if now >= exp]
                for k in expired:
                    del self._buckets[k]
            return count


_local_store = _InMemoryRateLimitStore()


class RateLimiter:
    """FastAPI dependency enforcing per-IP request rate limits."""

    def __init__(
        self,
        max_requests: int | None = None,
        window_seconds: int | None = None,
        key_prefix: str = "auth",
    ) -> None:
        self.max_requests = max_requests or settings.RATE_LIMIT_AUTH_REQUESTS
        self.window_seconds = window_seconds or settings.RATE_LIMIT_AUTH_WINDOW_SECONDS
        self.key_prefix = key_prefix

    async def __call__(self, request: Request) -> None:
        if not settings.RATE_LIMIT_ENABLED or settings.is_testing:
            return

        client_ip = request.client.host if request.client else "unknown"
        bucket_key = f"ratelimit:{self.key_prefix}:{client_ip}:{request.url.path}"

        redis_client = get_redis()
        if redis_client is not None:
            current = await redis_client.incr(bucket_key)
            if current == 1:
                await redis_client.expire(bucket_key, self.window_seconds)
        else:
            current = await _local_store.increment(bucket_key, self.window_seconds)

        if current > self.max_requests:
            logger.warning(
                "Rate limit exceeded",
                extra={
                    "extra_fields": {
                        "client_ip": client_ip,
                        "path": request.url.path,
                        "count": current,
                    }
                },
            )
            raise RateLimitException()
