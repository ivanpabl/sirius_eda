import base64
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app import container
from app.container import memory_storage
from app.core.dependencies import require_role
from app.core.entities import Role
from app.models import Delivery, KitchenOrder, Order, OutboxEvent, ProcessedEvent

logger = logging.getLogger(__name__)
router = APIRouter()
STATIC_DIR = Path(__file__).with_name("static")
QUEUE_NAMES = {
    "kitchen.order_paid", "delivery.order_paid", "orders.delivery_failed",
    "orders.order_cancelled",
}
CONSUMERS = ("kitchen", "delivery", "saga", "cancelled")
RETRY_QUEUE_NAMES = {
    f"{queue}.{suffix}"
    for queue in QUEUE_NAMES
    for suffix in ("retry.1", "retry.2", "dlq")
}


def _get_memory_storage():
    return memory_storage


@router.get("/lab7", include_in_schema=False)
def lab7_page():
    return FileResponse(STATIC_DIR / "index.html")


@router.get("/lab7/assets/{asset_name}", include_in_schema=False)
def lab7_asset(asset_name: str):
    if asset_name not in {"app.css", "app.js"}:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Ресурс не найден")
    return FileResponse(STATIC_DIR / asset_name)


def _management_api_url() -> str:
    return f"{settings.RABBITMQ_MANAGEMENT_URL.rstrip('/')}/api"


def _rabbitmq_request(path: str) -> object:
    parsed = urlsplit(settings.RABBITMQ_URL)
    username = settings.RABBITMQ_MANAGEMENT_USER or parsed.username or "guest"
    password = settings.RABBITMQ_MANAGEMENT_PASSWORD or parsed.password or "guest"
    credentials = base64.b64encode(f"{username}:{password}".encode()).decode()
    request = Request(
        f"{_management_api_url()}{path}",
        headers={"Authorization": f"Basic {credentials}", "Accept": "application/json"},
    )
    with urlopen(request, timeout=1.5) as response:
        return json.loads(response.read())


def _broker_status() -> dict:
    try:
        overview = _rabbitmq_request("/overview")
        queues = _rabbitmq_request("/queues/%2F")
        bindings = _rabbitmq_request("/bindings/%2F")
        by_name = {queue["name"]: queue for queue in queues}
        queue_names = sorted(QUEUE_NAMES | RETRY_QUEUE_NAMES)
        required_bindings = {
            ("kitchen.order_paid", "order.paid"),
            ("delivery.order_paid", "order.paid"),
            ("orders.delivery_failed", "delivery.failed"),
            ("orders.order_cancelled", "order.cancelled"),
        }
        actual_bindings = {
            (binding.get("destination"), binding.get("routing_key"))
            for binding in bindings
            if binding.get("source") == "sirius_events"
        }
        return {
            "available": True,
            "version": overview.get("rabbitmq_version"),
            "required_bindings_ready": required_bindings.issubset(actual_bindings),
            "queues": [
                {
                    "name": name,
                    "exists": name in by_name,
                    "messages_ready": by_name.get(name, {}).get("messages_ready", 0),
                    "messages_unacknowledged": by_name.get(name, {}).get("messages_unacknowledged", 0),
                    "consumers": by_name.get(name, {}).get("consumers", 0),
                }
                for name in queue_names
            ],
        }
    except Exception as error:
        logger.info("Lab7 dashboard cannot read RabbitMQ Management API: %s", error)
        return {
            "available": False,
            "version": None,
            "required_bindings_ready": False,
            "queues": [],
        }


@router.get("/lab7/api/status")
def lab7_status(
    _admin=Depends(require_role(Role.ADMIN)),
    db: Session = Depends(container.get_session),
    storage=Depends(_get_memory_storage),
):
    outbox_pending = 0
    outbox_failed = 0
    outbox_published = 0
    recent_outbox = []
    processed_by_consumer = {}
    recent_processed = []
    kitchen_counts = {}
    delivery_counts = {}
    order_counts = {}

    if db is None:
        for order in storage.orders.values():
            order_counts[order.status] = order_counts.get(order.status, 0) + 1
        for delivery in storage.deliveries.values():
            delivery_counts[delivery.status] = delivery_counts.get(delivery.status, 0) + 1
        outbox_pending = len(storage.outbox_events)
        recent_outbox = [
            {
                "event_id": event["event_id"],
                "event_type": event["event_type"],
                "routing_key": "order.paid",
                "created_at": event.get("occurred_at"),
                "published_at": None,
                "attempts": 0,
                "state": "pending",
            }
            for event in reversed(storage.outbox_events[-8:])
        ]
    else:
        outbox_pending = db.query(func.count(OutboxEvent.id)).filter(
            OutboxEvent.published_at.is_(None)
        ).scalar() or 0
        outbox_failed = db.query(func.count(OutboxEvent.id)).filter(
            OutboxEvent.published_at.is_(None), OutboxEvent.last_error.is_not(None)
        ).scalar() or 0
        outbox_published = db.query(func.count(OutboxEvent.id)).filter(
            OutboxEvent.published_at.is_not(None)
        ).scalar() or 0
        recent_outbox = (
            db.query(OutboxEvent)
            .order_by(OutboxEvent.created_at.desc(), OutboxEvent.id.desc())
            .limit(8)
            .all()
        )
        processed_by_consumer = dict(
            db.query(ProcessedEvent.consumer_name, func.count(ProcessedEvent.id))
            .group_by(ProcessedEvent.consumer_name)
            .all()
        )
        recent_processed = (
            db.query(ProcessedEvent)
            .order_by(ProcessedEvent.processed_at.desc(), ProcessedEvent.id.desc())
            .limit(12)
            .all()
        )
        kitchen_counts = dict(
            db.query(KitchenOrder.status, func.count(KitchenOrder.id))
            .group_by(KitchenOrder.status)
            .all()
        )
        delivery_counts = dict(
            db.query(Delivery.status, func.count(Delivery.id))
            .group_by(Delivery.status)
            .all()
        )
        order_counts = dict(
            db.query(Order.status, func.count(Order.id))
            .group_by(Order.status)
            .all()
        )
    broker = _broker_status()
    broker_queues = {queue["name"]: queue for queue in broker["queues"]}

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "broker": {
            "available": broker["available"],
            "version": broker["version"],
            "queues": broker["queues"],
            "required_queues_ready": bool(broker["available"]) and all(
                broker_queues.get(name, {}).get("exists")
                for name in QUEUE_NAMES
            ),
            "required_bindings_ready": broker["required_bindings_ready"],
        },
        "outbox": {
            "pending": outbox_pending,
            "failed": outbox_failed,
            "published": outbox_published,
            "recent": [
                row if isinstance(row, dict) else {
                    "event_id": row.event_id,
                    "event_type": row.event_type,
                    "routing_key": row.routing_key,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "published_at": row.published_at.isoformat() if row.published_at else None,
                    "attempts": row.attempts,
                    "state": "published" if row.published_at else ("retrying" if row.last_error else "pending"),
                }
                for row in recent_outbox
            ],
        },
        "consumers": {
            name: {"processed": processed_by_consumer.get(name, 0)}
            for name in CONSUMERS
        },
        "recent_processed": [
            {
                "consumer": row.consumer_name,
                "event_id": row.event_id,
                "event_type": row.event_type,
                "processed_at": row.processed_at.isoformat() if row.processed_at else None,
            }
            for row in recent_processed
        ],
        "kitchen": {"by_status": kitchen_counts, "total": sum(kitchen_counts.values())},
        "deliveries": {"by_status": delivery_counts, "total": sum(delivery_counts.values())},
        "orders": {"by_status": order_counts, "total": sum(order_counts.values())},
    }
