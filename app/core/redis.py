"""
Клиент Redis — общий для кеша (лабораторная № 4) и rate limiting (№ 3).

decode_responses=True: из Redis приходят строки, а не байты — удобно для JSON.
Короткие таймауты и без повторов: если Redis упал или «завис», запрос
не ждёт его секундами, а сразу уходит в PostgreSQL (кеш — ускоритель,
а не обязательная зависимость). По умолчанию redis-py повторяет неудачную
операцию с паузами — это ~3,5 с задержки на каждый запрос при упавшем Redis.
"""
from functools import lru_cache

import redis
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import settings


def create_redis(url: str) -> Redis:
    return redis.from_url(
        url,
        decode_responses=True,
        socket_timeout=1,
        socket_connect_timeout=1,
        retry=Retry(NoBackoff(), 0),
    )


@lru_cache
def get_redis() -> Redis:
    """Клиент Redis (один на процесс). В тестах подменяется через dependency_overrides."""
    return create_redis(settings.REDIS_URL)


def check_redis_connection() -> bool:
    """Проверка соединения с Redis."""
    try:
        return bool(get_redis().ping())
    except redis.RedisError:
        return False
