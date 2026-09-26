"""Unit-тесты OrderService. СУБД и веб-сервер не требуются."""
from unittest.mock import Mock

import pytest

from app.core.entities import MenuItem, User
from app.core.exceptions import BusinessRuleViolation, NotFoundError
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
    repo.save_order.assert_called_once_with(1, 7, 3)
    repo.commit.assert_called_once()
