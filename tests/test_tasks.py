"""
Фоновые задачи (лабораторная № 5): вызов из сервиса, ретраи, DLQ,
идемпотентность, Celery Beat. Брокер не нужен: задачи выполняются
синхронно через task.apply(), Redis — fakeredis, БД — SQLite в памяти.
"""
from datetime import datetime, timedelta, timezone

import fakeredis
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import container, models
from app.core.celery_app import DEAD_LETTER_QUEUE, celery_app
from app.core.config import settings
from app.core.entities import OrderPlaced
from app.database import Base
from app.infrastructure import notifications
from app.infrastructure.idempotency import IdempotencyGuard, OperationInProgress
from app.modules.orders.notifier import InlineOrderNotifier, OrderNotifier
from app.modules.orders.repository import InMemoryOrderRepository
from app.modules.orders.service import OrderService
from app.tasks import base, maintenance
from app.tasks.orders import (
    CeleryOrderNotifier,
    generate_order_pdf,
    send_order_email,
    send_order_sms,
)
from tests.api_helpers import auth, register


def event(order_id: int = 7, phone: str | None = "+79991234567") -> OrderPlaced:
    return OrderPlaced(
        order_id=order_id, user_id=1, email="student@sirius.ru", phone=phone,
        item_name="Плов", quantity=2, total_cost=500.0,
    )


class RecordingNotifier(OrderNotifier):
    def __init__(self):
        self.events: list[OrderPlaced] = []

    def order_placed(self, event: OrderPlaced) -> None:
        self.events.append(event)


@pytest.fixture
def fast_services(tmp_path, monkeypatch):
    """Внешние сервисы без задержек, чеки и outbox — во временном каталоге."""
    for name in ("RECEIPT_PDF_SECONDS", "EMAIL_SECONDS", "SMS_SECONDS"):
        monkeypatch.setattr(settings, name, 0)
    monkeypatch.setattr(settings, "RECEIPTS_DIR", str(tmp_path / "receipts"))
    monkeypatch.setattr(settings, "OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "EMAIL_FAIL_EVERY", 5)
    return tmp_path


@pytest.fixture
def worker_env(fast_services, monkeypatch):
    """Окружение воркера: fakeredis, БД для журнала задач, перехват DLQ."""
    redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(base, "get_redis", lambda: redis)
    monkeypatch.setattr(maintenance, "get_redis", lambda: redis)

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(base, "SessionLocal", Session)
    monkeypatch.setattr(maintenance, "SessionLocal", Session)

    dead_letters = []
    monkeypatch.setattr(
        celery_app, "send_task",
        lambda name, **options: dead_letters.append((name, options)),
    )

    class Env:
        pass

    env = Env()
    env.redis, env.Session, env.dead_letters, env.dir = redis, Session, dead_letters, fast_services
    return env


def outbox(env, name: str) -> list[str]:
    path = env.dir / "outbox" / name
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def task_log(env) -> list[tuple[str, str]]:
    with env.Session() as db:
        rows = db.query(models.TaskLog).order_by(models.TaskLog.id)
        return [(row.task_name.split(".")[1], row.status) for row in rows]


# --- сервис вызывает порт, а не Celery ---------------------------------------

def test_service_notifies_after_order_is_committed(storage, add_user, add_menu_item):
    notifier = RecordingNotifier()
    service = OrderService(InMemoryOrderRepository(storage), notifier)
    user = add_user(balance=1000)
    storage.users[user.id].phone = "+79990000000"
    item = add_menu_item(price=150, name="Борщ")

    order_id = service.create_order(user.id, item.id, quantity=2)

    assert notifier.events == [
        OrderPlaced(order_id, user.id, user.email, "+79990000000", "Борщ", 2, 300.0)
    ]


def test_rejected_order_sends_nothing(storage, add_user, add_menu_item):
    notifier = RecordingNotifier()
    service = OrderService(InMemoryOrderRepository(storage), notifier)
    user = add_user(balance=10)
    item = add_menu_item(price=150)

    with pytest.raises(ValueError):
        service.create_order(user.id, item.id, quantity=1)
    assert notifier.events == []


def test_api_order_triggers_notification(client, student, staff):
    notifier = RecordingNotifier()
    client.app.dependency_overrides[container.get_order_notifier] = lambda: notifier
    client.post("/users/1/topup", params={"amount": 1000}, headers=student)
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])

    r = client.post("/orders/create", json={"item_id": 1, "quantity": 2}, headers=student)

    # Ответ API не изменился: роутер о фоновых задачах не знает.
    assert r.json() == {"status": "success", "order_id": 1}
    assert notifier.events == [
        OrderPlaced(1, 1, "student@sirius.ru", "+79991234567", "Плов", 2, 500.0)
    ]


def test_container_switches_between_celery_and_inline(monkeypatch):
    monkeypatch.setattr(settings, "BACKGROUND_TASKS_ENABLED", True)
    assert isinstance(container.get_order_notifier(), CeleryOrderNotifier)
    monkeypatch.setattr(settings, "BACKGROUND_TASKS_ENABLED", False)
    assert isinstance(container.get_order_notifier(), InlineOrderNotifier)


# --- постановка в очередь ----------------------------------------------------

def test_celery_notifier_enqueues_three_independent_tasks(monkeypatch):
    queued = []
    for task in (generate_order_pdf, send_order_email, send_order_sms):
        monkeypatch.setattr(task, "delay", lambda payload, name=task.name: queued.append((name, payload)))

    CeleryOrderNotifier().order_placed(event(phone=None))
    # Без телефона SMS не ставится.
    assert [name for name, _ in queued] == ["orders.generate_order_pdf", "orders.send_order_email"]
    # В очередь уходит JSON-совместимый словарь, а не объект.
    assert queued[0][1] == {
        "order_id": 7, "user_id": 1, "email": "student@sirius.ru", "phone": None,
        "item_name": "Плов", "quantity": 2, "total_cost": 500.0,
    }

    queued.clear()
    CeleryOrderNotifier().order_placed(event())
    assert len(queued) == 3


def test_broker_down_does_not_break_order(monkeypatch):
    def broker_down(payload):
        raise ConnectionError("redis down")

    monkeypatch.setattr(generate_order_pdf, "delay", broker_down)
    monkeypatch.setattr(send_order_email, "delay", broker_down)
    CeleryOrderNotifier().order_placed(event(phone=None))  # исключение не пробрасывается


def test_inline_notifier_does_everything_in_request(fast_services):
    InlineOrderNotifier().order_placed(event(order_id=5))  # почта упадёт — заказ не сломается

    assert (fast_services / "receipts" / "order_5.pdf").exists()
    assert not (fast_services / "outbox" / "email.log").exists()
    assert len((fast_services / "outbox" / "sms.log").read_text().splitlines()) == 1


# --- задачи: результат, идемпотентность, ретраи, DLQ -------------------------

def test_pdf_task_generates_valid_pdf_once(worker_env):
    payload = event().__dict__

    assert generate_order_pdf.apply(args=[payload]).get() == "pdf done for order 7"
    pdf = (worker_env.dir / "receipts" / "order_7.pdf").read_bytes()
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    assert b"(Order #7)" in pdf

    # Повтор той же задачи (ретрай, повторная доставка, разбор DLQ) — пропуск.
    result = generate_order_pdf.apply(args=[payload]).get()
    assert result == "skipped: pdf already done for order 7"
    assert worker_env.redis.get("idempotency:pdf:7") == "done"
    assert task_log(worker_env) == [("generate_order_pdf", "success"), ("generate_order_pdf", "skipped")]


def test_email_is_sent_once_even_if_task_runs_twice(worker_env):
    payload = event().__dict__
    send_order_email.apply(args=[payload])
    send_order_email.apply(args=[payload])
    send_order_sms.apply(args=[payload])
    send_order_sms.apply(args=[payload])

    assert len(outbox(worker_env, "email.log")) == 1
    assert len(outbox(worker_env, "sms.log")) == 1


def test_failing_email_is_retried_then_sent_to_dlq(worker_env):
    # Почта «недоступна» для каждого 5-го заказа.
    result = send_order_email.apply(args=[event(order_id=5).__dict__])

    assert result.failed()
    assert isinstance(result.result, notifications.ExternalServiceError)
    # 1 попытка + 3 ретрая, затем задача уходит в Dead Letter Queue.
    assert task_log(worker_env) == [("send_order_email", "retry")] * 3 + [("send_order_email", "failed")]
    assert outbox(worker_env, "email.log") == []
    [(name, options)] = worker_env.dead_letters
    assert name == "orders.send_order_email"
    assert options["queue"] == DEAD_LETTER_QUEUE
    assert options["args"] == [event(order_id=5).__dict__]
    assert options["headers"]["x-error"] == "ExternalServiceError: Email service unavailable"
    assert options["headers"]["x-original-task-id"] == result.id
    # Ключ идемпотентности освобождён: после починки почты разбор DLQ отправит письмо.
    assert worker_env.redis.get("idempotency:email:5") is None


def test_bug_in_task_goes_to_dlq_without_retries(worker_env):
    """Ошибка в данных/коде ретраем не лечится — сразу в DLQ."""
    result = send_order_sms.apply(args=[{"order_id": 9}])

    assert isinstance(result.result, TypeError)
    assert task_log(worker_env) == [("send_order_sms", "failed")]
    assert len(worker_env.dead_letters) == 1


def test_retry_policy():
    for task in (generate_order_pdf, send_order_email, send_order_sms):
        assert task.max_retries == 3
        assert task.retry_backoff == 1  # 1, 2, 4 с
        assert task.retry_backoff_max == 600
        assert notifications.ExternalServiceError in task.autoretry_for
        assert OperationInProgress in task.autoretry_for
        assert Exception not in task.autoretry_for


def test_idempotency_guard():
    redis = fakeredis.FakeRedis(decode_responses=True)
    guard = IdempotencyGuard(redis)
    calls = []

    assert guard.run_once("k", lambda: calls.append(1)) is True
    assert guard.run_once("k", lambda: calls.append(1)) is False
    assert calls == [1]

    # Упавшая операция освобождает ключ — ретрай выполнит её заново.
    def boom():
        raise RuntimeError

    with pytest.raises(RuntimeError):
        guard.run_once("other", boom)
    assert guard.run_once("other", lambda: calls.append(2)) is True

    # Операцию выполняет другой воркер — не дублируем, а повторяем позже.
    redis.set("busy", "running")
    with pytest.raises(OperationInProgress):
        guard.run_once("busy", lambda: calls.append(3))
    assert calls == [1, 2]


# --- конфигурация Celery -----------------------------------------------------

def test_celery_uses_json_and_late_acks():
    conf = celery_app.conf
    assert conf.task_serializer == "json" and conf.accept_content == ["json"]
    assert conf.task_acks_late and conf.task_reject_on_worker_lost
    assert {q.name for q in conf.task_queues} == {"default", DEAD_LETTER_QUEUE}
    assert conf.task_default_queue == "default"


def test_worker_does_not_consume_dead_letter_queue():
    from types import SimpleNamespace

    from app.core.celery_app import _do_not_consume_dead_letters

    def worker(*selected):
        queues = celery_app.amqp.Queues(celery_app.conf.task_queues)
        if selected:
            queues.select(list(selected))
        _do_not_consume_dead_letters(None, SimpleNamespace(app=SimpleNamespace(amqp=SimpleNamespace(queues=queues))))
        return set(queues.consume_from)

    assert worker() == {"default"}
    # Осознанный разбор: celery worker -Q dlq.
    assert worker(DEAD_LETTER_QUEUE) == {DEAD_LETTER_QUEUE}


# --- Celery Beat --------------------------------------------------------------

def test_beat_schedule_points_to_registered_tasks():
    schedule = celery_app.conf.beat_schedule
    assert schedule["update-daily-order-stats"]["schedule"] == timedelta(seconds=60)
    for entry in schedule.values():
        assert entry["task"] in celery_app.tasks


def test_daily_order_stats(worker_env):
    now = datetime.now(timezone.utc)
    with worker_env.Session() as db:
        db.add_all([
            models.Order(user_id=1, item_id=1, quantity=1, total_cost=100, status="processing", created_at=now),
            models.Order(user_id=1, item_id=1, quantity=2, total_cost=250, status="delivered", created_at=now),
            models.Order(user_id=1, item_id=1, quantity=1, total_cost=999, status="cancelled", created_at=now),
            models.Order(user_id=1, item_id=1, quantity=1, total_cost=500, status="paid",
                         created_at=now - timedelta(days=1)),
        ])
        db.commit()

    maintenance.update_daily_order_stats.apply().get()

    stats = worker_env.redis.hgetall(f"stats:orders:{now.date().isoformat()}")
    assert {k: v for k, v in stats.items() if k != "updated_at"} == {
        "total": "3", "processing": "1", "delivered": "1", "cancelled": "1",
        # Отменённый заказ в выручку не входит.
        "revenue": "350.0",
    }
    assert 0 < worker_env.redis.ttl(f"stats:orders:{now.date().isoformat()}") <= 8 * 24 * 3600


def test_cleanup_removes_only_old_task_logs(worker_env):
    now = datetime.now(timezone.utc)
    with worker_env.Session() as db:
        for days in (0, 29, 31, 90):
            db.add(models.TaskLog(task_id=f"t{days}", task_name="x", status="success",
                                  created_at=now - timedelta(days=days)))
        db.commit()

    assert maintenance.cleanup_task_logs.apply().get() == 2
    with worker_env.Session() as db:
        assert sorted(row.task_id for row in db.query(models.TaskLog)) == ["t0", "t29"]
