"""缓存存储：优先 Redis，失败回退进程内内存。"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Optional

from app.config import get_settings

logger = logging.getLogger(__name__)

try:
    from redis.asyncio import Redis  # type: ignore
except Exception:  # pragma: no cover
    Redis = None  # type: ignore


class CacheStore:
    _mem: dict[str, tuple[float, str]] = {}
    _redis_client: Optional["Redis"] = None
    _redis_ready: bool = False

    @classmethod
    async def _redis(cls) -> Optional["Redis"]:
        if cls._redis_ready:
            return cls._redis_client
        cls._redis_ready = True
        url = getattr(get_settings(), "redis_url", "").strip()
        if not url or Redis is None:
            cls._redis_client = None
            return None
        try:
            cli = Redis.from_url(url, decode_responses=True)
            await cli.ping()
            cls._redis_client = cli
        except Exception as exc:  # pragma: no cover
            logger.warning("Redis 不可用，回退内存缓存: %s", exc)
            cls._redis_client = None
        return cls._redis_client

    @classmethod
    async def get_json(cls, key: str) -> Optional[Any]:
        redis_cli = await cls._redis()
        if redis_cli is not None:
            try:
                raw = await redis_cli.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                return None
        item = cls._mem.get(key)
        if not item:
            return None
        expires_at, raw = item
        if expires_at < time.time():
            cls._mem.pop(key, None)
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    @classmethod
    async def set_json(cls, key: str, value: Any, ttl_seconds: int) -> None:
        payload = json.dumps(value, ensure_ascii=False, default=str)
        redis_cli = await cls._redis()
        if redis_cli is not None:
            try:
                await redis_cli.setex(key, ttl_seconds, payload)
                return
            except Exception:
                pass
        cls._mem[key] = (time.time() + ttl_seconds, payload)

    @classmethod
    async def delete(cls, key: str) -> None:
        redis_cli = await cls._redis()
        if redis_cli is not None:
            try:
                await redis_cli.delete(key)
            except Exception:
                pass
        cls._mem.pop(key, None)
