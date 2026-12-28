"""
Инфраструктурный слой модуля orders (круг 3 — Interface Adapters).

OrderRepository — абстрактный интерфейс (порт), от которого зависит
сервис. Две взаимозаменяемые реализации:
  * SqlAlchemyOrderRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryOrderRepository — хранение в памяти (тесты, демо-режим).
"""
from abc import ABC, abstractmethod
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import models
from app.core.entities import MenuItem, Order, OrderStatus, User
from app.infrastructure.mappers import menu_item_to_entity, order_to_entity, user_to_entity
from app.infrastructure.memory import InMemoryStorage


class OrderRepository(ABC):
    """Операции с данными, необходимые сценариям работы с заказами."""

    @abstractmethod
    def get_user_by_id(self, user_id: int) -> User | None:
        """Извлечение пользователя по идентификатору."""

    @abstractmethod
    def get_menu_item_by_id(self, item_id: int) -> MenuItem | None:
        """Извлечение блюда из меню по идентификатору."""

    @abstractmethod
    def get_order(self, order_id: int) -> Order | None:
        """Извлечение заказа по идентификатору."""

    @abstractmethod
    def list_orders_by_user(self, user_id: int) -> list[Order]:
        """Заказы пользователя."""

    @abstractmethod
    def list_orders_by_status(self, statuses: tuple[str, ...]) -> list[Order]:
        """Заказы в указанных статусах (очередь кухни)."""

    @abstractmethod
    def update_user_balance(self, user_id: int, new_balance: float) -> None:
        """Изменение баланса пользователя (фиксируется в commit())."""

    @abstractmethod
    def update_order_status(self, order_id: int, status: str) -> None:
        """Смена статуса заказа (фиксируется в commit())."""

    @abstractmethod
    def save_order(self, user_id: int, item_id: int, quantity: int, total_cost: float) -> int:
        """Создание заказа со статусом processing. Возвращает его id."""

    def confirm_order_with_outbox(self, order_id: int, event: dict) -> bool:
        order = self.storage.orders.get(order_id)
        if not order or order.status != OrderStatus.PROCESSING:
            return False
        order.status = OrderStatus.PAID
        self.storage.outbox_events.append(event)
        return True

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

    def get_order(self, order_id: int) -> Order | None:
        row = self.db.get(models.Order, order_id)
        return order_to_entity(row) if row else None

    def list_orders_by_user(self, user_id: int) -> list[Order]:
        rows = (
            self.db.query(models.Order)
            .filter(models.Order.user_id == user_id)
            .order_by(models.Order.id)
        )
        return [order_to_entity(row) for row in rows]

    def list_orders_by_status(self, statuses: tuple[str, ...]) -> list[Order]:
        rows = (
            self.db.query(models.Order)
            .filter(models.Order.status.in_(statuses))
            .order_by(models.Order.id)
        )
        return [order_to_entity(row) for row in rows]

    def update_user_balance(self, user_id: int, new_balance: float) -> None:
        row = self.db.get(models.User, user_id)
        row.balance = new_balance
        self.db.add(row)

    def update_order_status(self, order_id: int, status: str) -> None:
        row = self.db.get(models.Order, order_id)
        row.status = status
        self.db.add(row)

    def save_order(self, user_id: int, item_id: int, quantity: int, total_cost: float) -> int:
        new_order = models.Order(
            user_id=user_id,
            item_id=item_id,
            quantity=quantity,
            total_cost=total_cost,
            status=OrderStatus.PROCESSING,
        )
        self.db.add(new_order)
        # flush выполняет INSERT и получает id, не завершая транзакцию.
        self.db.flush()
        return new_order.id

    def confirm_order_with_outbox(self, order_id: int, event: dict) -> bool:
        updated = (
            self.db.query(models.Order)
            .filter(models.Order.id == order_id, models.Order.status == "processing")
            .update({"status": OrderStatus.PAID}, synchronize_session=False)
        )
        if not updated:
            return False
        self.db.add(models.OutboxEvent(
            event_id=event["event_id"],
            event_type=event["event_type"],
            routing_key="order.paid",
            payload=event,
        ))
        self.db.commit()
        return True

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

    def get_order(self, order_id: int) -> Order | None:
        return self.storage.copy(self.storage.orders.get(order_id))

    def list_orders_by_user(self, user_id: int) -> list[Order]:
        return [
            self.storage.copy(o) for o in self.storage.orders.values() if o.user_id == user_id
        ]

    def list_orders_by_status(self, statuses: tuple[str, ...]) -> list[Order]:
        return [
            self.storage.copy(o) for o in self.storage.orders.values() if o.status in statuses
        ]

    def update_user_balance(self, user_id: int, new_balance: float) -> None:
        self.storage.users[user_id].balance = new_balance

    def update_order_status(self, order_id: int, status: str) -> None:
        self.storage.orders[order_id].status = status

    def save_order(self, user_id: int, item_id: int, quantity: int, total_cost: float) -> int:
        order_id = self.storage.next_id("orders")
        self.storage.orders[order_id] = Order(
            id=order_id,
            user_id=user_id,
            item_id=item_id,
            quantity=quantity,
            total_cost=total_cost,
            status=OrderStatus.PROCESSING,
            created_at=datetime.now(timezone.utc),
        )
        return order_id

    def confirm_order_with_outbox(self, order_id: int, event: dict) -> bool:
        order = self.storage.orders.get(order_id)
        if not order or order.status != OrderStatus.PROCESSING:
            return False
        order.status = OrderStatus.PAID
        self.storage.outbox_events.append(event)
        return True

    def commit(self) -> None:
        # Изменения применяются к хранилищу сразу; транзакций нет.
        pass
