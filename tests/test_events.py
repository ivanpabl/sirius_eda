import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.events import IntegrationEvent
from app.events import consumers, rabbitmq
from app.events.consumers import handle_delivery
from app.events.rabbitmq import DLX_EXCHANGE, RETRY_EXCHANGE
from app.models import Delivery, Order, OutboxEvent, ProcessedEvent, User


def test_event_contract_roundtrip_and_version_validation():
    event = IntegrationEvent.create("OrderPaid", {"order_id": 42})
    assert IntegrationEvent.from_dict(event.to_dict()) == event
    with pytest.raises(ValueError, match="Unsupported"):
        IntegrationEvent.from_dict({**event.to_dict(), "schema_version": 99})


def test_event_roundtrip_preserves_correlation_id():
    event = IntegrationEvent.create("OrderPaid", {"order_id": 42}, "lab9-order-42")
    restored = IntegrationEvent.from_dict(event.to_dict())
    assert restored.correlation_id == "lab9-order-42"


def test_each_consumer_processes_same_event_independently(monkeypatch):
    calls = []
    monkeypatch.setattr(consumers, "_process_kitchen", lambda event: calls.append(("kitchen", event.event_id)))
    monkeypatch.setattr(consumers, "_process_delivery", lambda event: calls.append(("delivery", event.event_id)))
    event = IntegrationEvent.create("OrderPaid", {"order_id": 1})
    consumers.process_event("kitchen", event)
    consumers.process_event("delivery", event)
    assert calls == [("kitchen", event.event_id), ("delivery", event.event_id)]


def test_handler_acks_success_after_processing(monkeypatch):
    event = IntegrationEvent.create("OrderPaid", {"order_id": 1})
    monkeypatch.setattr(consumers, "process_event", lambda consumer, parsed: None)
    channel = MagicMock()
    handle_delivery(channel, SimpleNamespace(delivery_tag=7), SimpleNamespace(headers={}),
                    json.dumps(event.to_dict()).encode(), "kitchen")
    channel.basic_ack.assert_called_once_with(7)
    channel.basic_publish.assert_not_called()


def test_handler_routes_malformed_message_to_dlq():
    channel = MagicMock()
    handle_delivery(channel, SimpleNamespace(delivery_tag=8), SimpleNamespace(message_id="bad"),
                    b"not-json", "kitchen")
    channel.basic_publish.assert_called_once()
    assert channel.basic_publish.call_args.kwargs["exchange"] == DLX_EXCHANGE
    assert channel.basic_publish.call_args.kwargs["mandatory"] is True
    channel.basic_ack.assert_called_once_with(8)


def test_handler_retries_transient_failure_then_dlqs(monkeypatch):
    event = IntegrationEvent.create("OrderPaid", {"order_id": 1})
    monkeypatch.setattr(consumers, "process_event", lambda consumer, parsed: (_ for _ in ()).throw(RuntimeError("db down")))
    channel = MagicMock()
    props = SimpleNamespace(headers={"x-consumer-attempt": 0}, message_id=event.event_id)
    handle_delivery(channel, SimpleNamespace(delivery_tag=9), props,
                    json.dumps(event.to_dict()).encode(), "delivery")
    assert channel.basic_publish.call_args.kwargs["exchange"] == RETRY_EXCHANGE
    assert channel.basic_publish.call_args.kwargs["mandatory"] is True
    props.headers = {"x-consumer-attempt": 2}
    handle_delivery(channel, SimpleNamespace(delivery_tag=10), props,
                    json.dumps(event.to_dict()).encode(), "delivery")
    assert channel.basic_publish.call_args.kwargs["exchange"] == DLX_EXCHANGE
    assert channel.basic_ack.call_count == 2


def test_saga_refunds_only_when_delivery_is_not_assigned(monkeypatch):
    class Query:
        def __init__(self, model, db):
            self.model = model
            self.db = db
            self.filters = {}

        def filter_by(self, **kwargs):
            self.filters = kwargs
            return self

        def with_for_update(self):
            return self

        def one_or_none(self):
            if self.model is Order:
                return self.db.order
            if self.model is User:
                return self.db.user
            if self.model is Delivery:
                return self.db.delivery
            if self.model is ProcessedEvent:
                return self.db.processed.get(self.filters.get("event_id"))
            return None

        def first(self):
            return self.one_or_none()

    class Db:
        def __init__(self, delivery):
            self.order = SimpleNamespace(id=9, user_id=3, status="paid", total_cost=75.0)
            self.user = SimpleNamespace(id=3, balance=20.0)
            self.delivery = delivery
            self.processed = {}
            self.added = []

        def query(self, model):
            return Query(model, self)

        def add(self, value):
            self.added.append(value)
            if isinstance(value, ProcessedEvent):
                self.processed[value.event_id] = value

        def begin_nested(self):
            return SimpleNamespace(commit=lambda: None, rollback=lambda: None)

        def flush(self):
            pass

        def commit(self):
            pass

        def rollback(self):
            pass

    class Session:
        def __init__(self, db):
            self.db = db

        def __enter__(self):
            return self.db

        def __exit__(self, *args):
            return False

    event = IntegrationEvent.create("DeliveryFailed", {"order_id": 9, "reason": "blocked"})
    pending = SimpleNamespace(status="pending", courier_id=None)
    pending_db = Db(pending)
    monkeypatch.setattr(consumers, "SessionLocal", lambda: Session(pending_db))
    monkeypatch.setattr(consumers, "IntegrationEvent", SimpleNamespace(
        create=lambda event_type, payload, correlation_id=None: IntegrationEvent.create(
            event_type, payload, correlation_id
        )
    ))
    consumers._process_saga(event)
    assert pending_db.user.balance == 95.0
    assert pending_db.order.status == "cancelled"
    assert pending.status == "cancelled"
    assert any(isinstance(value, OutboxEvent) for value in pending_db.added)

    assigned_db = Db(SimpleNamespace(status="in_progress", courier_id=44))
    monkeypatch.setattr(consumers, "SessionLocal", lambda: Session(assigned_db))
    consumers._process_saga(event)
    assert assigned_db.user.balance == 20.0
    assert assigned_db.order.status == "paid"


def test_outbox_dispatcher_selects_due_rows_and_marks_only_confirmed(monkeypatch):
    class Query:
        def __init__(self, row):
            self.row = row

        def filter(self, *args):
            return self

        def order_by(self, *args):
            return self

        def limit(self, value):
            assert value == 10
            return self

        def with_for_update(self, skip_locked):
            assert skip_locked is True
            return self

        def all(self):
            return [self.row]

    class Db:
        def __init__(self, row):
            self.row = row
            self.commits = 0

        def query(self, model):
            assert model is OutboxEvent
            return Query(self.row)

        def commit(self):
            self.commits += 1

    class Session:
        def __init__(self, db):
            self.db = db

        def __enter__(self):
            return self.db

        def __exit__(self, *args):
            return False

    event = IntegrationEvent.create("OrderPaid", {"order_id": 1})
    row = SimpleNamespace(
        event_id=event.event_id,
        payload=event.to_dict(),
        routing_key="order.paid",
        published_at=None,
        next_attempt_at=None,
        attempts=0,
        last_error=None,
    )
    db = Db(row)
    monkeypatch.setattr("app.database.SessionLocal", lambda: Session(db))
    monkeypatch.setattr(rabbitmq, "publish_event", lambda event, key: None)

    assert rabbitmq.publish_outbox_batch() == 1
    assert row.published_at is not None
    assert row.attempts == 1
    assert row.last_error is None


def test_outbox_publish_failure_keeps_event_pending_with_backoff(monkeypatch):
    class Query:
        def filter(self, *args):
            return self

        def order_by(self, *args):
            return self

        def limit(self, value):
            return self

        def with_for_update(self, skip_locked):
            return self

        def all(self):
            return [row]

    class Db:
        def query(self, model):
            return Query()

        def commit(self):
            pass

    class Session:
        def __enter__(self):
            return Db()

        def __exit__(self, *args):
            return False

    event = IntegrationEvent.create("OrderPaid", {"order_id": 2})
    row = SimpleNamespace(
        event_id=event.event_id,
        payload=event.to_dict(),
        routing_key="order.paid",
        published_at=None,
        next_attempt_at=None,
        attempts=0,
        last_error=None,
    )
    monkeypatch.setattr("app.database.SessionLocal", Session)
    monkeypatch.setattr(rabbitmq, "publish_event", lambda event, key: (_ for _ in ()).throw(RuntimeError("broker down")))

    assert rabbitmq.publish_outbox_batch() == 0
    assert row.published_at is None
    assert row.attempts == 1
    assert row.next_attempt_at is not None
    assert row.last_error == "broker down"
