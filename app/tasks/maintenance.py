"""
Периодические задачи Celery Beat.

Beat — отдельный процесс-планировщик: сам ничего не выполняет, а по
расписанию (celery_app.conf.beat_schedule) кладёт задачи в ту же очередь,
что и FastAPI. Выполняют их обычные воркеры. Beat должен быть запущен
в одном экземпляре, иначе каждая задача будет поставлена дважды.
"""
import logging
from datetime import datetime, timedelta, timezone

from app.core.celery_app import celery_app
from app.core.config import settings
from app.core.redis import get_redis
from app.database import SessionLocal
from app.infrastructure.task_log import delete_task_logs_older_than, order_stats_for_day

logger = logging.getLogger(__name__)


def stats_key(day) -> str:
    return f"stats:orders:{day.isoformat()}"


@celery_app.task(name="maintenance.update_daily_order_stats")
def update_daily_order_stats() -> dict:
    """
    Статистика заказов за сегодня (UTC) → Redis-хеш stats:orders:<дата>:
    total, processing, paid, delivered, cancelled, revenue, updated_at.
    Задача идемпотентна сама по себе: каждый запуск пересчитывает с нуля.
    """
    today = datetime.now(timezone.utc).date()
    with SessionLocal() as db:
        stats = order_stats_for_day(db, today)
    stats["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    key = stats_key(today)
    redis = get_redis()
    pipe = redis.pipeline()
    pipe.delete(key)
    pipe.hset(key, mapping={k: str(v) for k, v in stats.items()})
    # Неделя истории: за прошлые дни цифры уже не меняются.
    pipe.expire(key, timedelta(days=8))
    pipe.execute()
    logger.info("Статистика за %s: %s", today, stats)
    return stats


@celery_app.task(name="maintenance.cleanup_task_logs")
def cleanup_task_logs() -> int:
    """Удаляет записи журнала задач старше TASK_LOG_RETENTION_DAYS (30 дней)."""
    with SessionLocal() as db:
        deleted = delete_task_logs_older_than(db, settings.TASK_LOG_RETENTION_DAYS)
    logger.info("Удалено записей журнала задач: %s", deleted)
    return deleted
