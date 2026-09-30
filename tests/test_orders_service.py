"""Unit-тесты OrderService. СУБД и веб-сервер не требуются."""
from unittest.mock import Mock

import pytest

from app.core.entities import MenuItem, Role, User
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.modules.orders.repository import InMemoryOrderRepository, OrderRepository
from app.modules.orders.service import OrderService


@pytest.fixture
def service(storage) -> OrderService:
    return OrderService(InMemoryOrderRepository(storage))


def test_create_order_debits_balance_and_saves_order(service, storage, add_user, add_menu_item):
    user = add_user(balance=500)
    item = add_menu_item(price=150)

    order_id = service.create_order(user.id, item.id, quantity=2)

    assert storage.users[user.id].balance == 200
    order = storage.orders[order_id]
    assert (order.user_id, order.item_id, order.quantity, order.status) == (
        user.id, item.id, 2, "processing",
    )


def test_insufficient_balance_is_rejected_without_side_effects(service, storage, add_user, add_menu_item):
    user = add_user(balance=100)
    item = add_menu_item(price=150)

    with pytest.raises(BusinessRuleViolation, match="Недостаточно средств"):
        service.create_order(user.id, item.id, quantity=1)

    assert storage.users[user.id].balance == 100
    assert storage.orders == {}


def test_unknown_user(service, add_menu_item):
    item = add_menu_item()
    with pytest.raises(NotFoundError, match="Пользователь не найден"):
        service.create_order(999, item.id, quantity=1)


def test_unknown_item(service, add_user):
    user = add_user(balance=100)
    with pytest.raises(NotFoundError, match="Блюдо не найдено"):
        service.create_order(user.id, 999, quantity=1)


def test_unavailable_item(service, add_user, add_menu_item):
    user = add_user(balance=1000)
    item = add_menu_item(is_available=False)
    with pytest.raises(BusinessRuleViolation, match="Блюдо недоступно"):
        service.create_order(user.id, item.id, quantity=1)


def test_domain_errors_are_value_errors(service):
    # Совместимость с методичкой: роутер может ловить ValueError.
    with pytest.raises(ValueError):
        service.create_order(1, 1, 1)


def test_service_works_with_mock_repository():
    """Сервис зависит только от абстракции — подходит даже Mock."""
    repo = Mock(spec=OrderRepository)
    repo.get_user_by_id.return_value = User(id=1, email="a@b.ru", balance=300)
    repo.get_menu_item_by_id.return_value = MenuItem(id=7, name="Борщ", price=100)
    repo.save_order.return_value = 42

    order_id = OrderService(repo).create_order(user_id=1, item_id=7, quantity=3)

    assert order_id == 42
    repo.update_user_balance.assert_called_once_with(1, 0)
    repo.save_order.assert_called_once_with(1, 7, 3, 300)
    repo.commit.assert_called_once()


# --- IDOR: проверка прав на заказ в сервисе, без HTTP ---------------------------

@pytest.fixture
def order_of(service, add_user, add_menu_item):
    item = add_menu_item(price=100)

    def _create(user):
        return service.create_order(user.id, item.id, quantity=2)

    return _create


def test_cancel_own_order_refunds_paid_amount(service, storage, add_user, order_of):
    owner = add_user(balance=500)
    order_id = order_of(owner)
    # Цена в меню изменилась — возвращается уплаченная сумма, а не новая.
    storage.menu_items[storage.orders[order_id].item_id].price = 10_000

    order = service.cancel_order(order_id, current_user=owner)

    assert order.status == "cancelled"
    assert storage.users[owner.id].balance == 500


def test_cancel_foreign_order_is_denied(service, storage, add_user, order_of):
    owner, attacker = add_user(balance=500), add_user(balance=500)
    order_id = order_of(owner)

    with pytest.raises(AccessDeniedError):
        service.cancel_order(order_id, current_user=attacker)

    assert storage.orders[order_id].status == "processing"
    assert storage.users[owner.id].balance == 300


def test_admin_can_cancel_any_order(service, add_user, order_of):
    order_id = order_of(add_user(balance=500))
    admin = add_user(role=Role.ADMIN)
    assert service.cancel_order(order_id, current_user=admin).status == "cancelled"


def test_cancel_unknown_order(service, add_user):
    with pytest.raises(NotFoundError, match="Заказ не найден"):
        service.cancel_order(999, current_user=add_user())


def test_confirmed_order_cannot_be_cancelled(service, add_user, order_of):
    owner = add_user(balance=500)
    order_id = order_of(owner)
    service.confirm_order(order_id)
    with pytest.raises(BusinessRuleViolation, match="processing"):
        service.cancel_order(order_id, current_user=owner)


@pytest.mark.parametrize("role, allowed", [
    (Role.STUDENT, False), (Role.COURIER, False), (Role.COOK, True), (Role.ADMIN, True),
])
def test_who_can_view_foreign_order(service, add_user, order_of, role, allowed):
    order_id = order_of(add_user(balance=500))
    viewer = add_user(role=role)
    if allowed:
        assert service.get_order(order_id, viewer).id == order_id
    else:
        with pytest.raises(AccessDeniedError):
            service.get_order(order_id, viewer)
