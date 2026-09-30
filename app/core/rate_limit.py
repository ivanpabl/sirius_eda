"""
Rate limiting на Redis (фиксированное окно).

Счётчик хранится в Redis, а не в памяти процесса: при нескольких репликах
приложения все они видят общий счётчик, и лимит нельзя обойти, попадая
запросами на разные реплики.
"""
import logging
from functools import lru_cache

from fastapi import Depends, HTTPException, Request
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)


@lru_cache
def get_redis() -> Redis:
    """Клиент Redis (один на процесс). В тестах подменяется через dependency_overrides."""
    return Redis.from_url(settings.REDIS_URL, socket_timeout=1, socket_connect_timeout=1)


def rate_limit(max_requests: int = 5, window: int = 60, scope: str | None = None):
    """
    Dependency для ограничения частоты запросов с одного IP.
    scope — имя общего счётчика для нескольких эндпоинтов (например, два
    эндпоинта входа делят одну квоту попыток). По умолчанию — путь запроса.
    Возбуждает HTTPException 429 при превышении лимита.
    """

    def checker(request: Request, redis: Redis = Depends(get_redis)) -> None:
        ip = request.client.host if request.client else "unknown"
        key = f"rate_limit:{scope or request.url.path}:{ip}"
        try:
            # INCR и EXPIRE в одной транзакции: ключ не останется без TTL.
            # nx=True — TTL ставится только при создании окна и не продлевается.
            pipe = redis.pipeline()
            pipe.incr(key)
            pipe.expire(key, window, nx=True)
            pipe.ttl(key)
            current, _, ttl = pipe.execute()
        except RedisError:
            # Redis недоступен: не блокируем сервис целиком, но пишем в лог.
            logger.warning("Rate limit не применён: Redis недоступен")
            return
        if current > max_requests:
            raise HTTPException(
                status_code=429,
                detail="Слишком много запросов. Повторите позже",
                headers={"Retry-After": str(max(ttl, 1))},
            )

    return checker
