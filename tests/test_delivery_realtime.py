import json

import pytest

from app.core.entities import Role
from app.core.exceptions import AccessDeniedError
from app.modules.delivery.repository import InMemoryDeliveryRepository
from app.modules.delivery.service import DeliveryService
from app.modules.delivery.realtime import (
    CHANNEL_PREFIX,
    RATE_LIMIT_MAX_CONNECTIONS,
    RATE_LIMIT_PREFIX,
    allow_connection,
    status_payload,
)


def test_status_payload_includes_delivery_state():
    payload = json.loads(status_payload(41, "in_progress", 7))

    assert payload["delivery_id"] == 41
    assert payload["status"] == "in_progress"
    assert payload["courier_id"] == 7
    assert payload["changed_at"].endswith("+00:00")


def test_allow_connection_limits_user():
    import asyncio
    import fakeredis.aioredis

    redis = fakeredis.aioredis.FakeRedis()

    async def check_limit():
        for _ in range(RATE_LIMIT_MAX_CONNECTIONS):
            assert await allow_connection(redis, 314)

        assert not await allow_connection(redis, 314)
        assert int(await redis.get(f"{RATE_LIMIT_PREFIX}314")) == RATE_LIMIT_MAX_CONNECTIONS + 1

    asyncio.run(check_limit())
    asyncio.run(redis.aclose())


def test_delivery_lookup_for_order_uses_order_id(storage, add_user, add_menu_item):
    from app.core.entities import Delivery, Order

    service = DeliveryService(InMemoryDeliveryRepository(storage))
    owner = add_user(role=Role.STUDENT)
    item = add_menu_item()
    storage.orders[91] = Order(id=91, user_id=owner.id, item_id=item.id, quantity=1, status="paid")
    storage.deliveries[204] = Delivery(
        id=204, order_id=91, courier_id=None, status="pending"
    )

    assert service.get_delivery_for_order(91, owner).id == 204


def test_delivery_lookup_for_order_checks_owner(storage, add_user, add_menu_item):
    from app.core.entities import Delivery, Order

    service = DeliveryService(InMemoryDeliveryRepository(storage))
    owner = add_user(role=Role.STUDENT)
    stranger = add_user(role=Role.STUDENT)
    item = add_menu_item()
    storage.orders[91] = Order(id=91, user_id=owner.id, item_id=item.id, quantity=1, status="paid")
    storage.deliveries[204] = Delivery(
        id=204, order_id=91, courier_id=None, status="pending"
    )

    assert service.get_delivery_for_order(91, owner).id == 204
    with pytest.raises(AccessDeniedError):
        service.get_delivery_for_order(91, stranger)


def test_pubsub_subscriber_receives_cross_process_publish(monkeypatch):
    import asyncio
    import fakeredis
    import fakeredis.aioredis

    from app.modules.delivery import realtime

    server = fakeredis.FakeServer()
    async_redis = fakeredis.aioredis.FakeRedis(server=server)
    sync_redis = fakeredis.FakeRedis(server=server)
    monkeypatch.setattr(realtime, "get_async_redis", lambda: async_redis)

    async def consume_one():
        generator = realtime.subscribe_delivery(52)
        task = asyncio.create_task(generator.__anext__())
        await asyncio.sleep(0.05)
        sync_redis.publish(
            f"{CHANNEL_PREFIX}52", status_payload(52, "completed", 3)
        )
        update = await task
        await generator.aclose()
        return update

    update = asyncio.run(consume_one())
    assert update["delivery_id"] == 52
    assert update["status"] == "completed"
    asyncio.run(async_redis.aclose())
    sync_redis.close()
