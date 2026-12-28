"""Unit-тесты DeliveryService без СУБД."""
import pytest

from app.core.entities import Delivery, Order, Role
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.modules.delivery.repository import InMemoryDeliveryRepository
from app.modules.delivery.service import DeliveryService


@pytest.fixture
def service(storage) -> DeliveryService:
    return DeliveryService(InMemoryDeliveryRepository(storage))


@pytest.fixture
def add_courier(add_user):
    def _add(**kwargs):
        return add_user(role=Role.COURIER, **kwargs)

    return _add


@pytest.fixture
def add_order(storage, add_user, add_menu_item):
    def _add(status: str = "paid", owner=None) -> Order:
        order_id = storage.next_id("orders")
        order = Order(id=order_id, user_id=(owner or add_user()).id,
                      item_id=add_menu_item().id, quantity=1, status=status)
        storage.orders[order_id] = order
        return order

    return _add


def test_assign_and_complete(service, storage, add_order, add_courier):
    order = add_order()
    courier = add_courier()

    delivery_id = service.assign_courier(order.id, None, current_user=courier)
    assert storage.deliveries[delivery_id].status == "in_progress"
    assert storage.deliveries[delivery_id].courier_id == courier.id

    service.complete_delivery(delivery_id, current_user=courier)
    assert storage.deliveries[delivery_id].status == "completed"
    assert storage.orders[order.id].status == "delivered"


def test_assign_requires_paid_order(service, add_order, add_courier):
    order = add_order(status="processing")
    with pytest.raises(BusinessRuleViolation, match="оплаченный"):
        service.assign_courier(order.id, None, current_user=add_courier())


def test_assign_unknown_order_and_courier(service, add_order, add_user):
    admin = add_user(role=Role.ADMIN)
    with pytest.raises(NotFoundError, match="Заказ не найден"):
        service.assign_courier(999, 1, current_user=admin)
    with pytest.raises(NotFoundError, match="Курьер не найден"):
        service.assign_courier(add_order().id, 999, current_user=admin)


def test_assign_only_couriers(service, add_order, add_user):
    admin, student = add_user(role=Role.ADMIN), add_user()
    with pytest.raises(BusinessRuleViolation, match="не является курьером"):
        service.assign_courier(add_order().id, student.id, current_user=admin)


def test_blocked_courier(service, storage, add_order, add_courier, add_user):
    admin = add_user(role=Role.ADMIN)
    order = add_order()
    with pytest.raises(AccessDeniedError):
        service.assign_courier(order.id, add_courier(is_blocked=True).id, current_user=admin)
    assert storage.outbox_events[-1]["event_type"] == "DeliveryFailed"
    assert storage.outbox_events[-1]["payload"]["order_id"] == order.id


def test_invalid_courier_does_not_trigger_saga_compensation(service, storage, add_order, add_user):
    admin = add_user(role=Role.ADMIN)
    order = add_order()
    with pytest.raises(NotFoundError):
        service.assign_courier(order.id, 999, current_user=admin)
    assert storage.outbox_events == []


def test_courier_cannot_assign_another_courier(service, add_order, add_courier):
    me, other = add_courier(), add_courier()
    with pytest.raises(AccessDeniedError, match="только себе"):
        service.assign_courier(add_order().id, other.id, current_user=me)


def test_one_active_delivery_per_courier(service, add_order, add_courier):
    courier = add_courier()
    service.assign_courier(add_order().id, None, current_user=courier)
    with pytest.raises(BusinessRuleViolation, match="активная доставка"):
        service.assign_courier(add_order().id, None, current_user=courier)


def test_foreign_courier_cannot_complete(service, storage, add_order, add_courier):
    owner, stranger = add_courier(), add_courier()
    delivery_id = service.assign_courier(add_order().id, None, current_user=owner)
    with pytest.raises(AccessDeniedError, match="чужую"):
        service.complete_delivery(delivery_id, current_user=stranger)
    assert storage.deliveries[delivery_id].status == "in_progress"


def test_delivery_visibility(service, add_order, add_courier, add_user):
    student, other_student = add_user(), add_user()
    courier, other_courier = add_courier(), add_courier()
    delivery_id = service.assign_courier(
        add_order(owner=student).id, None, current_user=courier
    )

    for allowed in (student, courier, add_user(role=Role.ADMIN)):
        assert service.get_delivery(delivery_id, allowed).id == delivery_id
    for denied in (other_student, other_courier):
        with pytest.raises(AccessDeniedError):
            service.get_delivery(delivery_id, denied)

    assert [d.id for d in service.list_courier_deliveries(courier)] == [delivery_id]
    assert service.list_courier_deliveries(other_courier) == []


@pytest.mark.parametrize(
    "status, message",
    [("completed", "уже завершена"), ("cancelled", "Отменённую")],
)
def test_cannot_complete_finished_delivery(service, storage, add_order, add_courier, status, message):
    courier = add_courier()
    storage.deliveries[1] = Delivery(id=1, order_id=add_order().id, courier_id=courier.id, status=status)
    with pytest.raises(BusinessRuleViolation, match=message):
        service.complete_delivery(1, current_user=courier)
