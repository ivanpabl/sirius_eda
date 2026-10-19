"""
Cache-Aside на Redis (инфраструктурный слой).

Алгоритм чтения get_or_load:
  1. ищем ключ в Redis — hit: возвращаем;
  2. miss: идём в источник (PostgreSQL), кладём результат в Redis с TTL.

Защита от cache stampede: при промахе в БД идёт только один запрос —
тот, кто взял блокировку lock:<ключ> в Redis. Остальные не идут в БД,
а ждут, пока лидер заполнит кеш, и читают уже из него. Блокировка в Redis,
а не asyncio.Lock/threading.Lock: она общая для всех процессов и реплик.

Redis недоступен — кеш пропускается, данные читаются из БД: сервис
работает медленнее, но работает (кеш — ускоритель, а не источник истины).
"""
import json
import logging
import time
from collections.abc import Callable
from typing import Any, TypeVar

from redis import Redis
from redis.exceptions import LockError, RedisError

logger = logging.getLogger(__name__)

T = TypeVar("T")

# Блокировка снимается сама, если лидер упал, не дописав кеш.
LOCK_TIMEOUT = 5.0
# Сколько остальные запросы ждут лидера, прежде чем пойти в БД сами.
WAIT_TIMEOUT = 2.0
POLL_INTERVAL = 0.02


class RedisCache:
    def __init__(
        self,
        redis: Redis,
        lock_timeout: float = LOCK_TIMEOUT,
        wait_timeout: float = WAIT_TIMEOUT,
        poll_interval: float = POLL_INTERVAL,
    ):
        self.redis = redis
        self.lock_timeout = lock_timeout
        self.wait_timeout = wait_timeout
        self.poll_interval = poll_interval

    def get_or_load(
        self,
        key: str,
        ttl: int,
        loader: Callable[[], T],
        dump: Callable[[T], Any],
        load: Callable[[Any], T],
    ) -> T:
        """
        loader — чтение из БД; dump/load — преобразование значения в JSON-совместимый
        вид и обратно. None от loader («не найдено») не кешируется.
        """
        try:
            return self._get_or_load(key, ttl, loader, dump, load)
        except RedisError:
            logger.warning("Кеш недоступен, чтение %s из БД", key)
            return loader()

    def _get_or_load(self, key, ttl, loader, dump, load):
        cached = self.redis.get(key)
        if cached is not None:
            logger.debug("cache hit %s", key)
            return load(json.loads(cached))

        logger.debug("cache miss %s", key)
        lock = self.redis.lock(f"lock:{key}", timeout=self.lock_timeout)
        deadline = time.monotonic() + self.wait_timeout
        while True:
            if lock.acquire(blocking=False):
                try:
                    # Пока ждали, кеш мог заполнить предыдущий лидер.
                    cached = self.redis.get(key)
                    if cached is not None:
                        return load(json.loads(cached))
                    value = loader()
                    if value is not None:
                        self.redis.set(key, json.dumps(dump(value)), ex=ttl)
                    return value
                finally:
                    try:
                        lock.release()
                    except LockError:
                        # Блокировка истекла по таймауту — её уже нет.
                        pass

            time.sleep(self.poll_interval)
            cached = self.redis.get(key)
            if cached is not None:
                return load(json.loads(cached))
            if time.monotonic() >= deadline:
                # Лидер слишком долго не заполняет кеш: читаем сами, не кешируя.
                logger.warning("Не дождались заполнения кеша %s", key)
                return loader()

    def set(self, key: str, ttl: int, value: Any) -> None:
        """Запись готового значения (прогрев кеша)."""
        try:
            self.redis.set(key, json.dumps(value), ex=ttl)
        except RedisError:
            logger.warning("Кеш недоступен, %s не записан", key)

    def invalidate(self, *keys: str) -> None:
        """Событийная инвалидация: удаление ключей после изменения данных."""
        try:
            self.redis.delete(*keys)
        except RedisError:
            # Ключ доживёт до конца TTL — это предел устаревания данных.
            logger.warning("Кеш недоступен, ключи %s не сброшены", keys)
