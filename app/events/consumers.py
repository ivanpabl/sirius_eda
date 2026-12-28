import json
import logging

import pika
import structlog
from prometheus_client import Counter
from sqlalchemy.exc import IntegrityError
from app.core.events import IntegrationEvent
from app.database import SessionLocal
from app.events.rabbitmq import (
    DLX_EXCHANGE,
    MAX_DELIVERY_ATTEMPTS,
    QUEUES,
    RETRY_EXCHANGE,
    connection_parameters,
    declare_topology,
)
from app.models import Delivery, KitchenOrder, Order, OutboxEvent, ProcessedEvent, User
from app.modules.delivery.repository import SqlAlchemyDeliveryRepository
from app.modules.delivery.service import DeliveryService

logger = structlog.get_logger(__name__)
EVENTS_PROCESSED = Counter("sirius_events_processed_total", "Integration events processed", ["consumer", "event_type"])
EVENTS_FAILED = Counter("sirius_events_failed_total", "Integration event processing failures", ["consumer"])


def process_event(consumer: str, event: IntegrationEvent) -> None:
    context_tokens = structlog.contextvars.bind_contextvars(
        correlation_id=event.correlation_id or "-"
    )
    try:
        if consumer == "kitchen":
            _process_kitchen(event)
        elif consumer == "delivery":
            _process_delivery(event)
        elif consumer == "saga":
            _process_saga(event)
        elif consumer == "cancelled":
            _process_cancelled(event)
        else:
            raise ValueError(f"Unknown consumer: {consumer}")
        EVENTS_PROCESSED.labels(consumer, event.event_type).inc()
        logger.info(
            "event_processed",
            consumer=consumer,
            event_id=event.event_id,
            event_type=event.event_type,
        )
    finally:
        structlog.contextvars.reset_contextvars(**context_tokens)


def _claim_event(db, consumer: str, event: IntegrationEvent) -> bool:
    savepoint = db.begin_nested()
    db.add(ProcessedEvent(
        consumer_name=consumer,
        event_id=event.event_id,
        event_type=event.event_type,
    ))
    try:
        db.flush()
        savepoint.commit()
        return True
    except IntegrityError:
        savepoint.rollback()
        db.rollback()
        return False


def _process_kitchen(event: IntegrationEvent) -> None:
    if event.event_type != "OrderPaid":
        raise ValueError("Kitchen accepts only OrderPaid")
    order_id = int(event.payload["order_id"])
    with SessionLocal() as db:
        if not _claim_event(db, "kitchen", event):
            db.rollback()
            return
        if db.query(KitchenOrder).filter_by(order_id=order_id).first() is None:
            db.add(KitchenOrder(order_id=order_id, event_id=event.event_id, status="accepted"))
        db.commit()


def _process_delivery(event: IntegrationEvent) -> None:
    if event.event_type != "OrderPaid":
        raise ValueError("Delivery accepts only OrderPaid")
    order_id = int(event.payload["order_id"])
    with SessionLocal() as db:
        if not _claim_event(db, "delivery", event):
            db.rollback()
            return
        order = (
            db.query(Order)
            .filter_by(id=order_id)
            .with_for_update()
            .one_or_none()
        )
        if order is None:
            raise ValueError("Order not found")
        if order.status == "cancelled":
            db.commit()
            return
        if order.status != "paid":
            raise ValueError("Order is not paid")
        delivery = (
            db.query(Delivery)
            .filter_by(order_id=order_id)
            .with_for_update()
            .one_or_none()
        )
        if delivery is None:
            db.add(Delivery(order_id=order_id, courier_id=None, status="pending"))
        db.commit()


def _process_saga(event: IntegrationEvent) -> None:
    if event.event_type != "DeliveryFailed":
        raise ValueError("Saga accepts only DeliveryFailed")
    order_id = int(event.payload["order_id"])
    with SessionLocal() as db:
        if not _claim_event(db, "saga", event):
            db.rollback()
            return
        order = db.query(Order).filter_by(id=order_id).with_for_update().one_or_none()
        if order is not None and order.status == "paid":
            if order.user_id is None:
                raise ValueError("Order has no owner")
            user = db.query(User).filter_by(id=order.user_id).with_for_update().one_or_none()
            if user is None:
                raise ValueError("Order owner not found")
            delivery = (
                db.query(Delivery)
                .filter_by(order_id=order_id)
                .with_for_update()
                .one_or_none()
            )
            if delivery is None or (delivery.status == "pending" and delivery.courier_id is None):
                user.balance += order.total_cost
                order.status = "cancelled"
                if delivery is not None:
                    delivery.status = "cancelled"
                cancelled = IntegrationEvent.create("OrderCancelled", {
                    "order_id": order.id,
                    "user_id": user.id,
                    "refund_amount": order.total_cost,
                    "reason": event.payload.get("reason", "delivery permanently rejected"),
                }, correlation_id=event.correlation_id)
                db.add(OutboxEvent(
                    event_id=cancelled.event_id,
                    event_type=cancelled.event_type,
                    routing_key="order.cancelled",
                    payload=cancelled.to_dict(),
                ))
        db.commit()


def _process_cancelled(event: IntegrationEvent) -> None:
    if event.event_type != "OrderCancelled":
        raise ValueError("Cancellation consumer accepts only OrderCancelled")
    with SessionLocal() as db:
        if not _claim_event(db, "cancelled", event):
            db.rollback()
            return
        db.commit()


def _attempts(headers: dict | None) -> int:
    return int((headers or {}).get("x-consumer-attempt", 0))


def handle_delivery(channel, method, properties, body, consumer: str) -> None:
    try:
        raw = json.loads(body)
        event = IntegrationEvent.from_dict(raw)
        process_event(consumer, event)
        channel.basic_ack(method.delivery_tag)
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        EVENTS_FAILED.labels(consumer).inc()
        logger.warning(
            "reject_malformed_event",
            consumer=consumer,
            error=str(error),
            correlation_id=getattr(properties, "correlation_id", None) or "-",
        )
        channel.basic_publish(
            exchange=DLX_EXCHANGE,
            routing_key=f"{consumer}.dlq",
            body=body,
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
                message_id=getattr(properties, "message_id", None),
                headers={
                    "x-dead-letter-reason": str(error)[:300],
                    **(getattr(properties, "headers", {}) or {}),
                },
                correlation_id=getattr(properties, "correlation_id", None),
            ),
            mandatory=True,
        )
        channel.basic_ack(method.delivery_tag)
    except Exception as error:
        EVENTS_FAILED.labels(consumer).inc()
        correlation_id = (
            getattr(properties, "correlation_id", None)
            or (getattr(properties, "headers", {}) or {}).get("X-Correlation-ID")
            or "-"
        )
        context_tokens = structlog.contextvars.bind_contextvars(
            correlation_id=correlation_id
        )
        attempt = _attempts(getattr(properties, "headers", None)) + 1
        try:
            logger.exception(
                "event_processing_failed",
                consumer=consumer,
                event_id=getattr(properties, "message_id", None),
                correlation_id=correlation_id,
                attempt=attempt,
            )
            if attempt >= MAX_DELIVERY_ATTEMPTS:
                channel.basic_publish(
                    exchange=DLX_EXCHANGE,
                    routing_key=f"{consumer}.dlq",
                    body=body,
                    properties=pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=pika.DeliveryMode.Persistent,
                        message_id=getattr(properties, "message_id", None),
                        headers={
                            **(getattr(properties, "headers", {}) or {}),
                            "x-dead-letter-reason": str(error)[:300],
                            "x-consumer-attempt": attempt,
                        },
                        correlation_id=getattr(properties, "correlation_id", None),
                    ),
                    mandatory=True,
                )
            else:
                channel.basic_publish(
                    exchange=RETRY_EXCHANGE,
                    routing_key=f"{consumer}.{attempt}",
                    body=body,
                    properties=pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=pika.DeliveryMode.Persistent,
                        message_id=getattr(properties, "message_id", None),
                        headers={
                            **(getattr(properties, "headers", {}) or {}),
                            "x-consumer-attempt": attempt,
                        },
                        correlation_id=getattr(properties, "correlation_id", None),
                    ),
                    mandatory=True,
                )
            channel.basic_ack(method.delivery_tag)
        finally:
            structlog.contextvars.reset_contextvars(**context_tokens)


def consume_forever(consumer: str) -> None:
    queue_name, _ = QUEUES[consumer]
    connection = pika.BlockingConnection(connection_parameters())
    channel = connection.channel()
    channel.basic_qos(prefetch_count=10)
    declare_topology(channel)
    channel.confirm_delivery()
    channel.basic_consume(
        queue=queue_name,
        on_message_callback=lambda ch, method, props, body: handle_delivery(
            ch, method, props, body, consumer
        ),
    )
    logger.info("consumer_listening", consumer=consumer, queue=queue_name)
    channel.start_consuming()
