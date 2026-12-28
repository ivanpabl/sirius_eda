"""
Инфраструктурный слой модуля delivery (круг 3 — Interface Adapters).

DeliveryRepository — абстрактный интерфейс; реализации:
  * SqlAlchemyDeliveryRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryDeliveryRepository — хранение в памяти.
"""
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from uuid import uuid4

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

    def lock_courier_for_assignment(self, courier_id: int) -> None:
        raise NotImplementedError

    def lock_order_for_delivery(self, order_id: int) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_delivery_for_order(self, order_id: int) -> Delivery | None:
        raise NotImplementedError

    @abstractmethod
    def get_delivery_by_id(self, delivery_id: int) -> Delivery | None:
        """Поиск доставки по идентификатору."""

    @abstractmethod
    def find_courier_delivery(self, courier_id: int, status: str) -> Delivery | None:
        """Поиск доставки курьера в указанном статусе."""

    @abstractmethod
    def list_courier_deliveries(self, courier_id: int) -> list[Delivery]:
        """Все доставки курьера."""

    def create_pending_delivery(self, order_id: int) -> bool:
        raise NotImplementedError

    def record_delivery_failure(
        self, order_id: int, courier_id: int | None, reason: str, compensate: bool = False
    ) -> None:
        raise NotImplementedError

    def assign_pending_delivery(self, order_id: int, courier_id: int, status: str) -> int | None:
        raise NotImplementedError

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

    def get_delivery_for_order(self, order_id: int) -> Delivery | None:
        row = self.db.query(models.Delivery).filter_by(order_id=order_id).first()
        return delivery_to_entity(row) if row else None

    def lock_courier_for_assignment(self, courier_id: int) -> None:
        self.db.query(models.User).filter_by(id=courier_id).with_for_update(of=models.User).one()

    def lock_order_for_delivery(self, order_id: int) -> None:
        self.db.query(models.Order).filter_by(id=order_id).with_for_update(of=models.Order).one()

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

    def create_pending_delivery(self, order_id: int) -> bool:
        if self.db.query(models.Delivery).filter_by(order_id=order_id).first():
            return False
        self.db.add(models.Delivery(order_id=order_id, courier_id=None, status="pending"))
        self.db.flush()
        return True

    def record_delivery_failure(
        self, order_id: int, courier_id: int | None, reason: str, compensate: bool = False,
        correlation_id: str | None = None,
    ) -> None:
        if not compensate:
            return
        event = {
            "event_id": str(uuid4()),
            "event_type": "DeliveryFailed",
            "schema_version": 1,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            **({"correlation_id": correlation_id} if correlation_id else {}),
            "payload": {"order_id": order_id, "courier_id": courier_id, "reason": reason},
        }
        if correlation_id:
            event["correlation_id"] = correlation_id
        self.db.add(models.OutboxEvent(
            event_id=event["event_id"],
            event_type=event["event_type"],
            routing_key="delivery.failed",
            payload=event,
        ))
        self.db.commit()

    def assign_pending_delivery(self, order_id: int, courier_id: int, status: str) -> int | None:
        row = (
            self.db.query(models.Delivery)
            .filter_by(order_id=order_id, status="pending", courier_id=None)
            .with_for_update()
            .one_or_none()
        )
        if row is None:
            return None
        if row.status != "pending" or row.courier_id is not None:
            return None
        row.courier_id = courier_id
        row.status = status
        self.db.add(row)
        self.db.flush()
        return row.id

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

    def get_delivery_for_order(self, order_id: int) -> Delivery | None:
        found = next((d for d in self.storage.deliveries.values() if d.order_id == order_id), None)
        return self.storage.copy(found)

    def lock_courier_for_assignment(self, courier_id: int) -> None:
        return None

    def lock_order_for_delivery(self, order_id: int) -> None:
        return None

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

    def record_delivery_failure(
        self, order_id: int, courier_id: int | None, reason: str, compensate: bool = False,
        correlation_id: str | None = None,
    ) -> None:
        if not compensate:
            return
        self.storage.outbox_events.append({
            "event_id": str(uuid4()),
            "event_type": "DeliveryFailed",
            "schema_version": 1,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            **({"correlation_id": correlation_id} if correlation_id else {}),
            "payload": {"order_id": order_id, "courier_id": courier_id, "reason": reason},
        })

    def create_pending_delivery(self, order_id: int) -> bool:
        if any(d.order_id == order_id for d in self.storage.deliveries.values()):
            return False
        delivery_id = self.storage.next_id("deliveries")
        self.storage.deliveries[delivery_id] = Delivery(
            id=delivery_id, order_id=order_id, courier_id=None, status="pending"
        )
        return True

    def assign_pending_delivery(self, order_id: int, courier_id: int, status: str) -> int | None:
        delivery = next((d for d in self.storage.deliveries.values()
                         if d.order_id == order_id and d.status == "pending" and d.courier_id is None), None)
        if delivery is None:
            return None
        delivery.courier_id = courier_id
        delivery.status = status
        return delivery.id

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
