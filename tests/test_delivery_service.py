"""Unit-тесты DeliveryService без СУБД."""
import pytest

from app.core.entities import Delivery, Order
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.modules.delivery.repository import InMemoryDeliveryRepository
from app.modules.delivery.service import DeliveryService


@pytest.fixture
def service(storage) -> DeliveryService:
    return DeliveryService(InMemoryDeliveryRepository(storage))


@pytest.fixture
def add_order(storage, add_user, add_menu_item):
    def _add(status: str = "paid") -> Order:
        order_id = storage.next_id("orders")
        order = Order(id=order_id, user_id=add_user().id, item_id=add_menu_item().id,
                      quantity=1, status=status)
        storage.orders[order_id] = order
        return order

    return _add


def test_assign_and_complete(service, storage, add_order, add_user):
    order = add_order()
    courier = add_user()

    delivery_id = service.assign_courier(order.id, courier.id)
    assert storage.deliveries[delivery_id].status == "in_progress"

    service.complete_delivery(delivery_id)
    assert storage.deliveries[delivery_id].status == "completed"
    assert storage.orders[order.id].status == "delivered"


def test_assign_requires_paid_order(service, add_order, add_user):
    order = add_order(status="processing")
    with pytest.raises(BusinessRuleViolation, match="оплаченный"):
        service.assign_courier(order.id, add_user().id)


def test_assign_unknown_order_and_courier(service, add_order):
    with pytest.raises(NotFoundError, match="Заказ не найден"):
        service.assign_courier(999, 1)
    with pytest.raises(NotFoundError, match="Курьер не найден"):
        service.assign_courier(add_order().id, 999)


def test_blocked_courier(service, add_order, add_user):
    with pytest.raises(AccessDeniedError):
        service.assign_courier(add_order().id, add_user(is_blocked=True).id)


def test_one_active_delivery_per_courier(service, add_order, add_user):
    courier = add_user()
    service.assign_courier(add_order().id, courier.id)
    with pytest.raises(BusinessRuleViolation, match="активная доставка"):
        service.assign_courier(add_order().id, courier.id)


@pytest.mark.parametrize(
    "status, message",
    [("completed", "уже завершена"), ("cancelled", "Отменённую")],
)
def test_cannot_complete_finished_delivery(service, storage, add_order, status, message):
    storage.deliveries[1] = Delivery(id=1, order_id=add_order().id, courier_id=None, status=status)
    with pytest.raises(BusinessRuleViolation, match=message):
        service.complete_delivery(1)
