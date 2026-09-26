"""
Инфраструктурный слой модуля orders (круг 3 — Interface Adapters).

OrderRepository — абстрактный интерфейс (порт), от которого зависит
сервис. Две взаимозаменяемые реализации:
  * SqlAlchemyOrderRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryOrderRepository — хранение в памяти (тесты, демо-режим).
"""
from abc import ABC, abstractmethod

from sqlalchemy.orm import Session

from app import models
from app.core.entities import MenuItem, Order, OrderStatus, User
from app.infrastructure.mappers import menu_item_to_entity, user_to_entity
from app.infrastructure.memory import InMemoryStorage


class OrderRepository(ABC):
    """Операции с данными, необходимые сценарию оформления заказа."""

    @abstractmethod
    def get_user_by_id(self, user_id: int) -> User | None:
        """Извлечение пользователя по идентификатору."""

    @abstractmethod
    def get_menu_item_by_id(self, item_id: int) -> MenuItem | None:
        """Извлечение блюда из меню по идентификатору."""

    @abstractmethod
    def update_user_balance(self, user_id: int, new_balance: float) -> None:
        """Изменение баланса пользователя (фиксируется в commit())."""

    @abstractmethod
    def save_order(self, user_id: int, item_id: int, quantity: int) -> int:
        """Создание заказа со статусом processing. Возвращает его id."""

    @abstractmethod
    def commit(self) -> None:
        """Фиксация всех изменений сценария одной транзакцией."""


class SqlAlchemyOrderRepository(OrderRepository):
    """
    Выполняет операции ввода-вывода в PostgreSQL через SQLAlchemy ORM.
    Бизнес-правила в данном классе отсутствуют.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_user_by_id(self, user_id: int) -> User | None:
        row = self.db.query(models.User).filter(models.User.id == user_id).first()
        return user_to_entity(row) if row else None

    def get_menu_item_by_id(self, item_id: int) -> MenuItem | None:
        row = (
            self.db.query(models.MenuItem)
            .filter(models.MenuItem.id == item_id)
            .first()
        )
        return menu_item_to_entity(row) if row else None

    def update_user_balance(self, user_id: int, new_balance: float) -> None:
        row = self.db.get(models.User, user_id)
        row.balance = new_balance
        self.db.add(row)

    def save_order(self, user_id: int, item_id: int, quantity: int) -> int:
        new_order = models.Order(
            user_id=user_id,
            item_id=item_id,
            quantity=quantity,
            status=OrderStatus.PROCESSING,
        )
        self.db.add(new_order)
        # flush выполняет INSERT и получает id, не завершая транзакцию.
        self.db.flush()
        return new_order.id

    def commit(self) -> None:
        # Списание баланса (UPDATE) и создание заказа (INSERT) — атомарно.
        self.db.commit()


class InMemoryOrderRepository(OrderRepository):
    """Реализация того же контракта поверх InMemoryStorage."""

    def __init__(self, storage: InMemoryStorage):
        self.storage = storage

    def get_user_by_id(self, user_id: int) -> User | None:
        return self.storage.copy(self.storage.users.get(user_id))

    def get_menu_item_by_id(self, item_id: int) -> MenuItem | None:
        return self.storage.copy(self.storage.menu_items.get(item_id))

    def update_user_balance(self, user_id: int, new_balance: float) -> None:
        self.storage.users[user_id].balance = new_balance

    def save_order(self, user_id: int, item_id: int, quantity: int) -> int:
        order_id = self.storage.next_id("orders")
        self.storage.orders[order_id] = Order(
            id=order_id,
            user_id=user_id,
            item_id=item_id,
            quantity=quantity,
            status=OrderStatus.PROCESSING,
        )
        return order_id

    def commit(self) -> None:
        # Изменения применяются к хранилищу сразу; транзакций нет.
        pass
