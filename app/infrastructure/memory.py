"""
In-memory хранилище для альтернативных реализаций репозиториев.

Одно хранилище разделяется репозиториями всех модулей (как одна БД),
поэтому, например, заказ видит пользователей, созданных модулем users.
Наружу отдаются копии сущностей, чтобы изменение объекта без вызова
метода репозитория не «протекало» в хранилище — так же, как в СУБД.
"""
from dataclasses import replace
from itertools import count

from app.core.entities import Category, Delivery, MenuItem, Order, RefreshToken, User


class InMemoryStorage:
    def __init__(self) -> None:
        self.users: dict[int, User] = {}
        self.categories: dict[int, Category] = {}
        self.menu_items: dict[int, MenuItem] = {}
        self.orders: dict[int, Order] = {}
        self.deliveries: dict[int, Delivery] = {}
        self.refresh_tokens: dict[int, RefreshToken] = {}
        self.outbox_events: list[dict] = []
        self._ids = {
            "users": count(1),
            "categories": count(1),
            "menu_items": count(1),
            "orders": count(1),
            "deliveries": count(1),
            "refresh_tokens": count(1),
        }

    def next_id(self, table: str) -> int:
        return next(self._ids[table])

    @staticmethod
    def copy(entity):
        return replace(entity) if entity is not None else None
