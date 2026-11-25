"""
Идемпотентность фоновых задач: операция с данным ключом выполняется один раз,
сколько бы раз ни пришла задача (ретрай, повторная доставка после падения
воркера, повторный разбор DLQ).

Ключ в Redis проходит два состояния:
  running — операция выполняется (SET NX: захватить может только один);
  done    — выполнена, повтор пропускается.

Проверка «есть ли ключ» и запись — одна атомарная команда SET NX, а не
EXISTS + SETEX, как в методичке: иначе два одновременных повтора оба
увидели бы «ключа нет» и оба отправили письмо.
"""
from collections.abc import Callable

from redis import Redis

RUNNING = "running"
DONE = "done"


class OperationInProgress(Exception):
    """Ту же операцию прямо сейчас выполняет другой воркер — повторить позже."""


class IdempotencyGuard:
    def __init__(
        self,
        redis: Redis,
        done_ttl: int = 7 * 24 * 3600,
        running_ttl: int = 300,
    ):
        self.redis = redis
        # Сколько помнить выполненную операцию: дольше любого возможного повтора.
        self.done_ttl = done_ttl
        # Если воркер упал посреди операции, ключ освободится сам.
        self.running_ttl = running_ttl

    def run_once(self, key: str, operation: Callable[[], object]) -> bool:
        """
        Выполняет operation, если она ещё не выполнялась. True — выполнена
        сейчас, False — уже была выполнена раньше (повтор пропущен).
        Исключение operation пробрасывается, ключ освобождается для ретрая.
        """
        if not self.redis.set(key, RUNNING, nx=True, ex=self.running_ttl):
            state = self.redis.get(key)
            if state in (DONE, DONE.encode()):
                return False
            raise OperationInProgress(key)
        try:
            operation()
        except BaseException:
            self.redis.delete(key)
            raise
        self.redis.set(key, DONE, ex=self.done_ttl)
        return True
