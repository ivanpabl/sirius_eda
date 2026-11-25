"""
Приложение Celery: фоновые задачи «Сириус.Еды» (лабораторная № 5).

  * Producer — FastAPI: ставит задачу в очередь и сразу отвечает клиенту.
  * Broker — Redis (тот же, что для кеша и rate limiting): очередь default.
  * Worker — отдельный процесс: celery -A app.core.celery_app worker -l info
  * Beat — планировщик периодических задач: celery -A app.core.celery_app beat -l info
  * Flower — мониторинг: celery -A app.core.celery_app flower (http://localhost:5555)

Dead Letter Queue — очередь dlq. Воркер её не слушает: туда попадают задачи,
не выполненные после всех ретраев, и лежат, пока их не разберут вручную
(python -m scripts.dlq list / replay).
"""
from datetime import timedelta

from celery import Celery
from celery.schedules import crontab
from celery.signals import celeryd_after_setup, worker_init
from kombu import Exchange, Queue

from app.core.config import settings

from app.database import engine

DEFAULT_QUEUE = "default"
DEAD_LETTER_QUEUE = "dlq"

# Брокер (Redis) — сюда FastAPI ставит задачи.
# Backend (Redis) — сюда сохраняются результаты выполнения (их видно во Flower).
celery_app = Celery(
    "sirius_food",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["app.tasks.orders", "app.tasks.maintenance"],
)

celery_app.conf.update(
    # JSON вместо pickle: из очереди не выполнится произвольный код.
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_queues=(
        Queue(DEFAULT_QUEUE, Exchange(DEFAULT_QUEUE), routing_key=DEFAULT_QUEUE),
        Queue(DEAD_LETTER_QUEUE, Exchange(DEAD_LETTER_QUEUE), routing_key=DEAD_LETTER_QUEUE),
    ),
    task_default_queue=DEFAULT_QUEUE,
    task_default_exchange=DEFAULT_QUEUE,
    task_default_routing_key=DEFAULT_QUEUE,
    # Подтверждение после выполнения, а не при получении: если воркер упал
    # посреди задачи, она вернётся в очередь и выполнится другим воркером.
    # Поэтому задачи обязаны быть идемпотентными.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Воркер берёт по одной задаче на процесс: длинная задача не держит
    # «в заложниках» ещё несколько, которые мог бы выполнить свободный процесс.
    worker_prefetch_multiplier=1,
    # Через сколько неподтверждённая задача (воркер пропал) вернётся в очередь.
    # Должно быть больше самой длинной задачи и задержки ретрая.
    broker_transport_options={"visibility_timeout": 3600, "socket_connect_timeout": 2},
    broker_connection_retry_on_startup=True,
    # Если Redis недоступен, постановка задачи не должна держать HTTP-запрос:
    # две быстрые попытки, затем ошибка (см. CeleryOrderNotifier).
    task_publish_retry_policy={
        "max_retries": 2, "interval_start": 0, "interval_step": 0.2, "interval_max": 0.5,
    },
    # То же для backend результатов: по умолчанию 20 попыток переподключения,
    # и при упавшем Redis .delay() висел бы ~20 с.
    redis_socket_connect_timeout=1,
    result_backend_transport_options={
        "retry_policy": {"max_retries": 1, "interval_start": 0, "interval_step": 0.2, "interval_max": 0.2},
    },
    # События для Flower: задачи видны в реальном времени, включая STARTED.
    worker_send_task_events=True,
    task_send_sent_event=True,
    task_track_started=True,
    result_expires=timedelta(days=1),
    # Celery Beat: периодические задачи.
    beat_schedule={
        "update-daily-order-stats": {
            "task": "maintenance.update_daily_order_stats",
            "schedule": timedelta(seconds=settings.STATS_INTERVAL_SECONDS),
        },
        "cleanup-task-logs": {
            "task": "maintenance.cleanup_task_logs",
            # Раз в сутки ночью: чистить журнал чаще бессмысленно.
            "schedule": crontab(hour=17, minute=25),
        },
    },
)


@celeryd_after_setup.connect
def _do_not_consume_dead_letters(sender, instance, **kwargs):
    """
    Воркер по умолчанию слушает все очереди из task_queues, в том числе dlq —
    и тут же снова выполнил бы «мёртвые» задачи. Исключаем её, если очереди
    не заданы явно (celery worker -Q dlq — осознанный повторный разбор).
    """
    queues = instance.app.amqp.queues
    if DEAD_LETTER_QUEUE in queues and set(queues.consume_from) != {DEAD_LETTER_QUEUE}:
        queues.deselect(DEAD_LETTER_QUEUE)


@worker_init.connect
def _quiet_sql(**kwargs):
    """SQL-эхо (DEBUG=True) нужно при отладке API, в логе воркера оно заслоняет задачи."""

    engine.echo = False
