"""
Общее поведение задач заказа: ретраи с экспоненциальной задержкой,
Dead Letter Queue, журнал выполнения, идемпотентность.
"""
import logging
from datetime import datetime, timezone

from celery import Task

from app.core.celery_app import DEAD_LETTER_QUEUE, celery_app
from app.core.config import settings
from app.core.redis import get_redis
from app.database import SessionLocal
from app.infrastructure.idempotency import IdempotencyGuard, OperationInProgress
from app.infrastructure.notifications import ExternalServiceError
from app.infrastructure.task_log import add_task_log

logger = logging.getLogger(__name__)

# Статусы в журнале задач (таблица task_logs).
SUCCESS = "success"
SKIPPED = "skipped"
RETRY = "retry"
FAILED = "failed"


def guard() -> IdempotencyGuard:
    return IdempotencyGuard(get_redis())


def record(task_id: str, task_name: str, order_id: int | None, status: str, detail: str | None = None):
    """Запись в журнал. Сбой журнала не должен ронять саму задачу."""
    try:
        with SessionLocal() as db:
            add_task_log(db, task_id, task_name, order_id, status, detail)
    except Exception:
        logger.warning("Журнал задач недоступен: %s %s %s", task_name, task_id, status)


class OrderTask(Task):
    """
    Базовый класс задач заказа.

    Ретраи: только на временные ошибки (внешний сервис недоступен, ту же
    операцию выполняет другой воркер). Ошибка в коде ретраем не лечится —
    такая задача сразу уходит в DLQ. Задержка 1, 2, 4 с (retry_backoff=1,
    удваивается), не больше 10 минут; jitter разносит повторы разных задач,
    чтобы восстановившийся сервис не получил их все в одну секунду.
    """

    autoretry_for = (ExternalServiceError, OperationInProgress)
    retry_backoff = 1
    retry_backoff_max = 600
    retry_jitter = settings.TASK_RETRY_JITTER
    max_retries = settings.TASK_MAX_RETRIES

    @staticmethod
    def _order_id(args, kwargs) -> int | None:
        event = args[0] if args else kwargs.get("event")
        return event.get("order_id") if isinstance(event, dict) else None

    def on_success(self, retval, task_id, args, kwargs):
        status = SKIPPED if isinstance(retval, str) and retval.startswith("skipped") else SUCCESS
        record(task_id, self.name, self._order_id(args, kwargs), status, retval)

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        attempt = self.request.retries + 1
        record(task_id, self.name, self._order_id(args, kwargs), RETRY, f"попытка {attempt}: {exc}")

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Ретраи исчерпаны (или ошибка не временная): задача — в Dead Letter Queue."""
        order_id = self._order_id(args, kwargs)
        logger.error(
            "Задача %s[%s] не выполнена после %s повторов, отправлена в %s: %r",
            self.name, task_id, self.request.retries, DEAD_LETTER_QUEUE, exc,
        )
        record(task_id, self.name, order_id, FAILED, f"{type(exc).__name__}: {exc}")
        send_to_dead_letter_queue(self.name, task_id, args, kwargs, exc)


def send_to_dead_letter_queue(task_name, task_id, args, kwargs, exc) -> None:
    """
    Кладёт копию задачи в очередь dlq (Redis-список dlq). Воркер её не
    слушает, поэтому задача лежит там, пока её не разберут:
    python -m scripts.dlq list / replay.
    """
    try:
        celery_app.send_task(
            task_name,
            args=list(args),
            kwargs=dict(kwargs or {}),
            queue=DEAD_LETTER_QUEUE,
            headers={
                "x-original-task-id": task_id,
                "x-error": f"{type(exc).__name__}: {exc}"[:500],
                "x-failed-at": datetime.now(timezone.utc).isoformat(),
            },
        )
    except Exception:
        # Брокер недоступен — задача остаётся в журнале (status=failed) и в backend.
        logger.exception("Не удалось положить задачу %s в DLQ", task_id)
