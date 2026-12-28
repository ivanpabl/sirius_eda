import json
import logging
import time
from datetime import timedelta
from datetime import datetime, timezone

import pika
import structlog
from prometheus_client import Counter
from pika.exceptions import AMQPConnectionError, UnroutableError

from app.core.config import settings
from app.core.events import IntegrationEvent

logger = structlog.get_logger(__name__)
EXCHANGE = "sirius_events"
DLX_EXCHANGE = "sirius_events.dlx"
RETRY_EXCHANGE = "sirius_events.retry"
MAX_DELIVERY_ATTEMPTS = 3
RETRY_DELAYS_SECONDS = (1, 3)
EVENTS_PUBLISHED = Counter("sirius_events_published_total", "Integration events published", ["event_type", "routing_key"])
QUEUES = {
    "kitchen": ("kitchen.order_paid", "order.paid"),
    "delivery": ("delivery.order_paid", "order.paid"),
    "saga": ("orders.delivery_failed", "delivery.failed"),
    "cancelled": ("orders.order_cancelled", "order.cancelled"),
}


def connection_parameters() -> pika.ConnectionParameters:
    parameters = pika.URLParameters(settings.RABBITMQ_URL)
    parameters.heartbeat = 30
    parameters.blocked_connection_timeout = 10
    return parameters


def declare_topology(channel) -> None:
    channel.exchange_declare(exchange=EXCHANGE, exchange_type="topic", durable=True)
    channel.exchange_declare(exchange=DLX_EXCHANGE, exchange_type="direct", durable=True)
    channel.exchange_declare(exchange=RETRY_EXCHANGE, exchange_type="direct", durable=True)

    for consumer, (queue_name, routing_key) in QUEUES.items():
        channel.queue_declare(queue=queue_name, durable=True)
        channel.queue_bind(queue=queue_name, exchange=EXCHANGE, routing_key=routing_key)
        dlq_key = f"{consumer}.dlq"
        dlq_name = f"{queue_name}.dlq"
        channel.queue_declare(queue=dlq_name, durable=True)
        channel.queue_bind(queue=dlq_name, exchange=DLX_EXCHANGE, routing_key=dlq_key)
        for attempt, delay in enumerate(RETRY_DELAYS_SECONDS, start=1):
            retry_queue = f"{queue_name}.retry.{attempt}"
            channel.queue_declare(
                queue=retry_queue,
                durable=True,
                arguments={
                    "x-message-ttl": delay * 1000,
                    "x-dead-letter-exchange": EXCHANGE,
                    "x-dead-letter-routing-key": routing_key,
                },
            )
            channel.queue_bind(
                queue=retry_queue,
                exchange=RETRY_EXCHANGE,
                routing_key=f"{consumer}.{attempt}",
            )


def publish_event(event: IntegrationEvent, routing_key: str) -> None:
    connection = pika.BlockingConnection(connection_parameters())
    try:
        channel = connection.channel()
        declare_topology(channel)
        channel.confirm_delivery()
        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=routing_key,
            body=json.dumps(event.to_dict(), separators=(",", ":")).encode(),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
                message_id=event.event_id,
                type=event.event_type,
                headers={
                    "schema_version": event.schema_version,
                    **({"X-Correlation-ID": event.correlation_id} if event.correlation_id else {}),
                },
                correlation_id=event.correlation_id,
            ),
            mandatory=True,
        )
        EVENTS_PUBLISHED.labels(event.event_type, routing_key).inc()
        logger.info(
            "event_published",
            event_id=event.event_id,
            event_type=event.event_type,
            routing_key=routing_key,
            correlation_id=event.correlation_id or "-",
        )
    except (AMQPConnectionError, UnroutableError):
        raise
    finally:
        if connection.is_open:
            connection.close()


def publish_outbox_batch(limit: int = 10) -> int:
    from app.database import SessionLocal
    from app.models import OutboxEvent

    published = 0
    with SessionLocal() as db:
        rows = (
            db.query(OutboxEvent)
            .filter(
                OutboxEvent.published_at.is_(None),
                (OutboxEvent.next_attempt_at.is_(None)
                 | (OutboxEvent.next_attempt_at <= datetime.now(timezone.utc))),
            )
            .order_by(OutboxEvent.created_at)
            .limit(min(max(limit, 1), 10))
            .with_for_update(skip_locked=True)
            .all()
        )
        for row in rows:
            correlation_id = (
                row.payload.get("correlation_id")
                if isinstance(row.payload, dict)
                else None
            ) or "-"
            try:
                event = IntegrationEvent.from_dict(row.payload)
                correlation_id = event.correlation_id or correlation_id
                publish_event(event, row.routing_key)
                row.published_at = datetime.now(timezone.utc)
                row.attempts += 1
                row.last_error = None
                row.next_attempt_at = None
                db.commit()
                published += 1
            except Exception as error:
                row.attempts += 1
                row.last_error = str(error)[:500]
                row.next_attempt_at = datetime.now(timezone.utc) + timedelta(
                    seconds=min(2 ** min(row.attempts, 8), 300)
                )
                db.commit()
                logger.exception(
                    "outbox_publish_failed",
                    event_id=row.event_id,
                    event_type=getattr(row, "event_type", None),
                    routing_key=row.routing_key,
                    correlation_id=correlation_id,
                )
    return published


def run_dispatcher(poll_seconds: float = 1.0) -> None:
    while True:
        count = publish_outbox_batch()
        if not count:
            time.sleep(poll_seconds)
