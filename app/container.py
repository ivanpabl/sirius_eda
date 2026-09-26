"""
Composition root: единственное место, где выбираются конкретные
реализации репозиториев и собираются слои.

Бэкенд хранения задаётся переменной окружения REPOSITORY_BACKEND:
  * postgres (по умолчанию) — SQLAlchemy-репозитории;
  * memory — in-memory репозитории (СУБД не нужна).
Роутеры и сервисы при смене бэкенда не меняются (принцип подстановки Лисков).
"""
import os
from collections.abc import Iterator

from fastapi import Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.infrastructure.memory import InMemoryStorage
from app.modules.delivery.repository import (
    DeliveryRepository,
    InMemoryDeliveryRepository,
    SqlAlchemyDeliveryRepository,
)
from app.modules.delivery.service import DeliveryService
from app.modules.menu.repository import (
    InMemoryMenuRepository,
    MenuRepository,
    SqlAlchemyMenuRepository,
)
from app.modules.menu.service import MenuService
from app.modules.orders.repository import (
    InMemoryOrderRepository,
    OrderRepository,
    SqlAlchemyOrderRepository,
)
from app.modules.orders.service import OrderService
from app.modules.users.repository import (
    InMemoryUserRepository,
    SqlAlchemyUserRepository,
    UserRepository,
)
from app.modules.users.service import UserService

REPOSITORY_BACKEND = os.getenv("REPOSITORY_BACKEND", "postgres").lower()

memory_storage = InMemoryStorage()


def use_memory_backend() -> bool:
    return REPOSITORY_BACKEND == "memory"


def get_session() -> Iterator[Session | None]:
    """Сессия БД для SQL-бэкенда; None для in-memory бэкенда."""
    if use_memory_backend():
        yield None
    else:
        yield from get_db()


# --- orders -----------------------------------------------------------------

def get_order_repository(db: Session | None = Depends(get_session)) -> OrderRepository:
    if db is None:
        return InMemoryOrderRepository(memory_storage)
    return SqlAlchemyOrderRepository(db)


def get_order_service(
    repository: OrderRepository = Depends(get_order_repository),
) -> OrderService:
    return OrderService(repository)


# --- users ------------------------------------------------------------------

def get_user_repository(db: Session | None = Depends(get_session)) -> UserRepository:
    if db is None:
        return InMemoryUserRepository(memory_storage)
    return SqlAlchemyUserRepository(db)


def get_user_service(
    repository: UserRepository = Depends(get_user_repository),
) -> UserService:
    return UserService(repository)


# --- menu -------------------------------------------------------------------

def get_menu_repository(db: Session | None = Depends(get_session)) -> MenuRepository:
    if db is None:
        return InMemoryMenuRepository(memory_storage)
    return SqlAlchemyMenuRepository(db)


def get_menu_service(
    repository: MenuRepository = Depends(get_menu_repository),
) -> MenuService:
    return MenuService(repository)


# --- delivery ---------------------------------------------------------------

def get_delivery_repository(
    db: Session | None = Depends(get_session),
) -> DeliveryRepository:
    if db is None:
        return InMemoryDeliveryRepository(memory_storage)
    return SqlAlchemyDeliveryRepository(db)


def get_delivery_service(
    repository: DeliveryRepository = Depends(get_delivery_repository),
) -> DeliveryService:
    return DeliveryService(repository)
