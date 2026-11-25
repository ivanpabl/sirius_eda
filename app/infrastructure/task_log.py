"""
Журнал фоновых задач и статистика заказов — данные для воркера Celery.

Воркер — такой же «внешний» процесс, как FastAPI: SQL здесь, в
инфраструктуре, а задачи (app/tasks) только вызывают эти функции.
"""
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models


def add_task_log(
    db: Session, task_id: str, task_name: str, order_id: int | None, status: str, detail: str | None
) -> None:
    db.add(
        models.TaskLog(
            task_id=task_id,
            task_name=task_name,
            order_id=order_id,
            status=status,
            detail=(detail or "")[:500] or None,
        )
    )
    db.commit()


def delete_task_logs_older_than(db: Session, days: int) -> int:
    border = datetime.now(timezone.utc) - timedelta(days=days)
    deleted = (
        db.query(models.TaskLog)
        .filter(models.TaskLog.created_at < border)
        .delete(synchronize_session=False)
    )
    db.commit()
    return deleted


def order_stats_for_day(db: Session, day: date) -> dict[str, float]:
    """Число заказов за сутки (UTC) по статусам и выручка без отменённых."""
    start = datetime.combine(day, time.min, tzinfo=timezone.utc)
    rows = (
        db.query(models.Order.status, func.count(), func.coalesce(func.sum(models.Order.total_cost), 0))
        .filter(models.Order.created_at >= start, models.Order.created_at < start + timedelta(days=1))
        .group_by(models.Order.status)
        .all()
    )
    stats: dict[str, float] = {"total": 0, "revenue": 0.0}
    for status, count, revenue in rows:
        stats[status] = count
        stats["total"] += count
        if status != "cancelled":
            stats["revenue"] += float(revenue)
    return stats
