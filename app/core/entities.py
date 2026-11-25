"""
Доменные сущности «Сириус.Еда» (круг 1 модели Мартина — Entities).

Обычные dataclass-объекты без зависимостей от ORM и веб-фреймворка.
Именно с ними работает слой бизнес-логики (service.py); ORM-модели
из app/models.py известны только инфраструктурному слою (repository.py).
"""
from dataclasses import dataclass, field
from datetime import datetime


class Role:
    """Роли RBAC. Права выдаются роли, а не конкретному пользователю."""

    STUDENT = "student"
    COOK = "cook"
    COURIER = "courier"
    ADMIN = "admin"

    ALL = (STUDENT, COOK, COURIER, ADMIN)


class OrderStatus:
    PROCESSING = "processing"
    PAID = "paid"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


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
    role: str = Role.STUDENT
    # repr=False: хеш не попадёт в логи при печати объекта.
    password_hash: str | None = field(default=None, repr=False)

    def has_role(self, *roles: str) -> bool:
        return self.role in roles

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN


@dataclass
class Category:
    """Категория меню: супы, горячее, напитки…"""

    id: int
    name: str


@dataclass
class MenuItem:
    id: int
    name: str
    price: float
    is_available: bool = True
    category_id: int | None = None


@dataclass
class CategoryMenu:
    """Категория вместе с её блюдами (ответ GET /menu/categories/{id})."""

    category: Category
    items: list[MenuItem] = field(default_factory=list)


@dataclass
class Order:
    id: int
    user_id: int
    item_id: int
    quantity: int
    status: str = OrderStatus.PROCESSING
    # Сумма, списанная при оформлении: возврат при отмене не зависит от
    # последующих изменений цены в меню.
    total_cost: float = 0.0
    # Время оформления (UTC): по нему Celery Beat считает статистику за день.
    created_at: datetime | None = None


@dataclass
class OrderPlaced:
    """
    Доменное событие «заказ оформлен». Всё, что нужно для чека и уведомлений,
    без обращения к БД: фоновая задача получает его в аргументах (JSON).
    """

    order_id: int
    user_id: int
    email: str
    phone: str | None
    item_name: str
    quantity: int
    total_cost: float


@dataclass
class Delivery:
    id: int
    order_id: int
    courier_id: int | None
    status: str = DeliveryStatus.PENDING


@dataclass
class RefreshToken:
    id: int
    user_id: int
    token_hash: str
    expires_at: datetime
    is_revoked: bool = False
