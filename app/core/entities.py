"""
Доменные сущности «Сириус.Еда» (круг 1 модели Мартина — Entities).

Обычные dataclass-объекты без зависимостей от ORM и веб-фреймворка.
Именно с ними работает слой бизнес-логики (service.py); ORM-модели
из app/models.py известны только инфраструктурному слою (repository.py).
"""
from dataclasses import dataclass


class OrderStatus:
    PROCESSING = "processing"
    PAID = "paid"
    DELIVERED = "delivered"


class DeliveryStatus:
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass
class User:
    id: int
    email: str
    phone: str | None = None
    balance: float = 0.0
    is_blocked: bool = False


@dataclass
class MenuItem:
    id: int
    name: str
    price: float
    is_available: bool = True


@dataclass
class Order:
    id: int
    user_id: int
    item_id: int
    quantity: int
    status: str = OrderStatus.PROCESSING


@dataclass
class Delivery:
    id: int
    order_id: int
    courier_id: int | None
    status: str = DeliveryStatus.PENDING
