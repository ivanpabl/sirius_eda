"""
Инфраструктурный слой модуля delivery (круг 3 — Interface Adapters).

DeliveryRepository — абстрактный интерфейс; реализации:
  * SqlAlchemyDeliveryRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryDeliveryRepository — хранение в памяти.
"""
from abc import ABC, abstractmethod

from sqlalchemy.orm import Session

from app import models
from app.core.entities import Delivery, Order, User
from app.infrastructure.mappers import (
    delivery_to_entity,
    order_to_entity,
    user_to_entity,
)
from app.infrastructure.memory import InMemoryStorage


class DeliveryRepository(ABC):
    @abstractmethod
    def get_order_by_id(self, order_id: int) -> Order | None:
        """Поиск заказа по идентификатору."""

    @abstractmethod
    def get_user_by_id(self, user_id: int) -> User | None:
        """Поиск пользователя (курьера) по идентификатору."""

    @abstractmethod
    def get_delivery_by_id(self, delivery_id: int) -> Delivery | None:
        """Поиск доставки по идентификатору."""

    @abstractmethod
    def find_courier_delivery(self, courier_id: int, status: str) -> Delivery | None:
        """Поиск доставки курьера в указанном статусе."""

    @abstractmethod
    def list_courier_deliveries(self, courier_id: int) -> list[Delivery]:
        """Все доставки курьера."""

    @abstractmethod
    def add_delivery(self, order_id: int, courier_id: int, status: str) -> int:
        """Создание доставки (с фиксацией). Возвращает её id."""

    @abstractmethod
    def update_delivery_status(self, delivery_id: int, status: str) -> None:
        """Смена статуса доставки (фиксируется в commit())."""

    @abstractmethod
    def update_order_status(self, order_id: int, status: str) -> None:
        """Смена статуса заказа (фиксируется в commit())."""

    @abstractmethod
    def commit(self) -> None:
        """Фиксация изменений одной транзакцией."""


class SqlAlchemyDeliveryRepository(DeliveryRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_order_by_id(self, order_id: int) -> Order | None:
        row = self.db.query(models.Order).filter(models.Order.id == order_id).first()
        return order_to_entity(row) if row else None

    def get_user_by_id(self, user_id: int) -> User | None:
        row = self.db.query(models.User).filter(models.User.id == user_id).first()
        return user_to_entity(row) if row else None

    def get_delivery_by_id(self, delivery_id: int) -> Delivery | None:
        row = (
            self.db.query(models.Delivery)
            .filter(models.Delivery.id == delivery_id)
            .first()
        )
        return delivery_to_entity(row) if row else None

    def find_courier_delivery(self, courier_id: int, status: str) -> Delivery | None:
        row = (
            self.db.query(models.Delivery)
            .filter(
                models.Delivery.courier_id == courier_id,
                models.Delivery.status == status,
            )
            .first()
        )
        return delivery_to_entity(row) if row else None

    def list_courier_deliveries(self, courier_id: int) -> list[Delivery]:
        rows = (
            self.db.query(models.Delivery)
            .filter(models.Delivery.courier_id == courier_id)
            .order_by(models.Delivery.id)
        )
        return [delivery_to_entity(row) for row in rows]

    def add_delivery(self, order_id: int, courier_id: int, status: str) -> int:
        row = models.Delivery(order_id=order_id, courier_id=courier_id, status=status)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row.id

    def update_delivery_status(self, delivery_id: int, status: str) -> None:
        row = self.db.get(models.Delivery, delivery_id)
        row.status = status
        self.db.add(row)

    def update_order_status(self, order_id: int, status: str) -> None:
        row = self.db.get(models.Order, order_id)
        row.status = status
        self.db.add(row)

    def commit(self) -> None:
        self.db.commit()


class InMemoryDeliveryRepository(DeliveryRepository):
    def __init__(self, storage: InMemoryStorage):
        self.storage = storage

    def get_order_by_id(self, order_id: int) -> Order | None:
        return self.storage.copy(self.storage.orders.get(order_id))

    def get_user_by_id(self, user_id: int) -> User | None:
        return self.storage.copy(self.storage.users.get(user_id))

    def get_delivery_by_id(self, delivery_id: int) -> Delivery | None:
        return self.storage.copy(self.storage.deliveries.get(delivery_id))

    def find_courier_delivery(self, courier_id: int, status: str) -> Delivery | None:
        found = next(
            (
                d
                for d in self.storage.deliveries.values()
                if d.courier_id == courier_id and d.status == status
            ),
            None,
        )
        return self.storage.copy(found)

    def list_courier_deliveries(self, courier_id: int) -> list[Delivery]:
        return [
            self.storage.copy(d)
            for d in self.storage.deliveries.values()
            if d.courier_id == courier_id
        ]

    def add_delivery(self, order_id: int, courier_id: int, status: str) -> int:
        delivery_id = self.storage.next_id("deliveries")
        self.storage.deliveries[delivery_id] = Delivery(
            id=delivery_id, order_id=order_id, courier_id=courier_id, status=status
        )
        return delivery_id

    def update_delivery_status(self, delivery_id: int, status: str) -> None:
        self.storage.deliveries[delivery_id].status = status

    def update_order_status(self, order_id: int, status: str) -> None:
        self.storage.orders[order_id].status = status

    def commit(self) -> None:
        pass
