"""
Composition root: единственное место, где выбираются конкретные
реализации репозиториев и собираются слои.

Бэкенд хранения задаётся настройкой REPOSITORY_BACKEND (.env):
  * postgres (по умолчанию) — SQLAlchemy-репозитории;
  * memory — in-memory репозитории (СУБД не нужна).
Роутеры и сервисы при смене бэкенда не меняются (принцип подстановки Лисков).
"""
from collections.abc import Iterator

from fastapi import Depends
from redis import Redis
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.redis import get_redis
from app.database import get_db
from app.infrastructure.cache import RedisCache
from app.infrastructure.memory import InMemoryStorage
from app.modules.auth.repository import (
    AuthRepository,
    InMemoryAuthRepository,
    SqlAlchemyAuthRepository,
)
from app.modules.auth.service import AuthService
from app.modules.delivery.gateway import DeliveryGateway
from app.modules.delivery.grpc_client import DeliveryGrpcClient, get_delivery_channel
from app.modules.delivery.repository import (
    DeliveryRepository,
    InMemoryDeliveryRepository,
    SqlAlchemyDeliveryRepository,
)
from app.modules.delivery.service import DeliveryService
from app.modules.menu.repository import (
    CachedMenuRepository,
    InMemoryMenuRepository,
    MenuRepository,
    SqlAlchemyMenuRepository,
)
from app.modules.menu.service import MenuService
from app.modules.orders.notifier import InlineOrderNotifier, OrderNotifier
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
from app.tasks.orders import CeleryOrderNotifier

REPOSITORY_BACKEND = settings.REPOSITORY_BACKEND.lower()

memory_storage = InMemoryStorage()


def use_memory_backend() -> bool:
    return REPOSITORY_BACKEND == "memory"


def get_session() -> Iterator[Session | None]:
    """Сессия БД для SQL-бэкенда; None для in-memory бэкенда."""
    if use_memory_backend():
        yield None
    else:
        yield from get_db()


# --- auth -------------------------------------------------------------------

def get_auth_repository(db: Session | None = Depends(get_session)) -> AuthRepository:
    if db is None:
        return InMemoryAuthRepository(memory_storage)
    return SqlAlchemyAuthRepository(db)


def get_auth_service(
    repository: AuthRepository = Depends(get_auth_repository),
) -> AuthService:
    return AuthService(repository)


# --- orders -----------------------------------------------------------------

def get_order_repository(db: Session | None = Depends(get_session)) -> OrderRepository:
    if db is None:
        return InMemoryOrderRepository(memory_storage)
    return SqlAlchemyOrderRepository(db)


def get_order_notifier() -> OrderNotifier:
    """Чек и уведомления: в очередь Celery или прямо в запросе (baseline)."""
    if settings.BACKGROUND_TASKS_ENABLED:
        return CeleryOrderNotifier()
    return InlineOrderNotifier()


def get_order_service(
    repository: OrderRepository = Depends(get_order_repository),
    notifier: OrderNotifier = Depends(get_order_notifier),
) -> OrderService:
    return OrderService(repository, notifier)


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

def with_menu_cache(repository: MenuRepository, redis: Redis) -> MenuRepository:
    """Оборачивает репозиторий меню кешем (Cache-Aside), если кеш включён."""
    if not settings.CACHE_ENABLED:
        return repository
    return CachedMenuRepository(
        repository,
        RedisCache(redis),
        menu_ttl=settings.MENU_CACHE_TTL,
        category_ttl=settings.CATEGORY_CACHE_TTL,
    )


def get_menu_repository(
    db: Session | None = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> MenuRepository:
    if db is None:
        repository = InMemoryMenuRepository(memory_storage)
    else:
        repository = SqlAlchemyMenuRepository(db)
    return with_menu_cache(repository, redis)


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


def use_delivery_microservice() -> bool:
    return settings.DELIVERY_BACKEND.lower() == "grpc"


def get_delivery_service(
    repository: DeliveryRepository = Depends(get_delivery_repository),
) -> DeliveryGateway:
    """
    Strangler Fig: сценарии доставки выполняет микросервис (grpc) или, для
    отката, старый код в процессе монолита (local). В режиме grpc репозиторий
    не используется: сессия SQLAlchemy ленивая и соединения с БД не открывает.
    """
    if use_delivery_microservice():
        return DeliveryGrpcClient(get_delivery_channel())
    return DeliveryService(repository)
