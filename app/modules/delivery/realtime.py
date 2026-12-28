import asyncio
import json
import logging
from datetime import datetime, timezone

from prometheus_client import Counter, Gauge, Histogram
from redis import RedisError
from redis.asyncio import Redis

from app.core.config import settings
from app.core.redis import get_redis

logger = logging.getLogger("app.delivery.realtime")

CHANNEL_PREFIX = "delivery:status:"
RATE_LIMIT_PREFIX = "delivery:ws:connections:"
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_CONNECTIONS = 10
ASYNC_REDIS_URL = settings.REDIS_URL

WS_CONNECTIONS = Gauge("sirius_delivery_ws_connections", "Active delivery WebSocket connections")
WS_UPDATES = Counter("sirius_delivery_ws_updates_total", "Delivery status updates sent over WebSocket")
WS_ERRORS = Counter("sirius_delivery_ws_errors_total", "Delivery WebSocket errors", ["kind"])
WS_AUTH_FAILURES = Counter("sirius_delivery_ws_auth_failures_total", "Rejected delivery WebSocket connections")
WS_HANDSHAKE_DURATION = Histogram("sirius_delivery_ws_handshake_seconds", "WebSocket auth and setup duration")


def status_payload(delivery_id: int, status: str, courier_id: int | None) -> str:
    return json.dumps({
        "delivery_id": delivery_id,
        "status": status,
        "courier_id": courier_id,
        "changed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })


def publish_delivery_status(delivery_id: int, status: str, courier_id: int | None) -> None:
    try:
        client = get_redis()
        client.publish(f"{CHANNEL_PREFIX}{delivery_id}", status_payload(delivery_id, status, courier_id))
    except RedisError:
        WS_ERRORS.labels("publish").inc()
        logger.exception("delivery_status_publish_failed", extra={"delivery_id": delivery_id})


async def allow_connection(redis_client, user_id: int) -> bool:
    key = f"{RATE_LIMIT_PREFIX}{user_id}"
    try:
        count = await redis_client.incr(key)
        if count == 1:
            await redis_client.expire(key, RATE_LIMIT_WINDOW_SECONDS)
        return count <= RATE_LIMIT_MAX_CONNECTIONS
    except RedisError:
        WS_ERRORS.labels("rate_limit").inc()
        logger.exception("delivery_ws_rate_limit_unavailable", extra={"user_id": user_id})
        return False


async def subscribe_delivery(delivery_id: int):
    client = get_async_redis()
    pubsub = client.pubsub()
    channel = f"{CHANNEL_PREFIX}{delivery_id}"
    try:
        await pubsub.subscribe(channel)
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message.get("type") == "message":
                try:
                    yield json.loads(message["data"])
                except (TypeError, json.JSONDecodeError):
                    WS_ERRORS.labels("invalid_message").inc()
                    logger.warning("delivery_ws_invalid_redis_message")
            else:
                await asyncio.sleep(0.02)
    finally:
        try:
            await pubsub.unsubscribe(channel)
        finally:
            await pubsub.aclose()


_async_clients: dict[str, Redis] = {}


def get_async_redis() -> Redis:
    if ASYNC_REDIS_URL not in _async_clients:
        _async_clients[ASYNC_REDIS_URL] = Redis.from_url(
            ASYNC_REDIS_URL,
            decode_responses=True,
            socket_timeout=1,
            socket_connect_timeout=1,
        )
    return _async_clients[ASYNC_REDIS_URL]


async def close_async_redis() -> None:
    clients = list(_async_clients.values())
    _async_clients.clear()
    for client in clients:
        await client.aclose()
