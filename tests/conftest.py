import os

# Тестам не нужен PostgreSQL: app.main не будет создавать таблицы в нём.
os.environ.setdefault("REPOSITORY_BACKEND", "memory")

import pytest

from app.core.entities import MenuItem, User
from app.infrastructure.memory import InMemoryStorage


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def add_user(storage):
    def _add(balance: float = 0.0, is_blocked: bool = False, email: str | None = None) -> User:
        user_id = storage.next_id("users")
        user = User(
            id=user_id,
            email=email or f"user{user_id}@sirius.ru",
            balance=balance,
            is_blocked=is_blocked,
        )
        storage.users[user_id] = user
        return user

    return _add


@pytest.fixture
def add_menu_item(storage):
    def _add(price: float = 100.0, is_available: bool = True, name: str | None = None) -> MenuItem:
        item_id = storage.next_id("menu_items")
        item = MenuItem(
            id=item_id,
            name=name or f"Блюдо {item_id}",
            price=price,
            is_available=is_available,
        )
        storage.menu_items[item_id] = item
        return item

    return _add
