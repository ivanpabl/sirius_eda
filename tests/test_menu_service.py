"""Unit-тесты MenuService без СУБД."""
import pytest

from app.core.exceptions import BusinessRuleViolation, NotFoundError
from app.modules.menu.repository import InMemoryMenuRepository
from app.modules.menu.service import MenuService


@pytest.fixture
def service(storage) -> MenuService:
    return MenuService(InMemoryMenuRepository(storage))


def test_create_item_is_available_by_default(service):
    item = service.create_item("Сырники", 120)
    assert item.is_available is True


def test_create_item_rejects_duplicate_name(service):
    service.create_item("Сырники", 120)
    with pytest.raises(BusinessRuleViolation, match="уже существует"):
        service.create_item("Сырники", 90)


def test_update_changes_only_passed_fields(service, storage):
    item = service.create_item("Сырники", 120)
    service.update_item(item.id, is_available=False)
    stored = storage.menu_items[item.id]
    assert (stored.name, stored.price, stored.is_available) == ("Сырники", 120, False)


def test_update_unknown_item(service):
    with pytest.raises(NotFoundError, match="Блюдо не найдено"):
        service.update_item(999, price=10)
