"""
Инфраструктура API-тестов: два бэкенда хранения и помощники входа.

Один и тот же набор сценариев выполняется для двух реализаций
репозиториев: SQLAlchemy (на SQLite в памяти вместо PostgreSQL)
и in-memory. Роутеры и сервисы не меняются — подменяются только
провайдеры репозиториев в composition root (принцип подстановки Лисков).
"""
from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import container, models
from app.core.entities import Role
from app.core.redis import get_redis
from app.database import Base
from app.infrastructure.memory import InMemoryStorage
from app.modules.lab7_dashboard import router as dashboard_router
from app.modules.auth.repository import InMemoryAuthRepository, SqlAlchemyAuthRepository
from app.modules.delivery.repository import InMemoryDeliveryRepository, SqlAlchemyDeliveryRepository
from app.modules.menu.repository import InMemoryMenuRepository, SqlAlchemyMenuRepository
from app.modules.orders.notifier import NullOrderNotifier
from app.modules.orders.repository import InMemoryOrderRepository, SqlAlchemyOrderRepository
from app.modules.users.repository import InMemoryUserRepository, SqlAlchemyUserRepository
from app.modules.users.service import UserService

PASSWORD = "password123"


def _plain(repo_cls):
    """Репозиторий без кеша: redis провайдеру передаётся, но не используется."""
    return lambda db, redis: repo_cls(db)


def _cached(repo_cls):
    """Репозиторий меню с кешем — как в продакшене (container.with_menu_cache)."""
    return lambda db, redis: container.with_menu_cache(repo_cls(db), redis)


class SqlBackend:
    def __init__(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine, autoflush=False)
        # Роли в PostgreSQL создаёт миграция; для SQLite — вручную.
        with self.Session() as db:
            db.add_all(models.Role(name=name) for name in Role.ALL)
            db.commit()

    def _with_session(self, repo_cls):
        def provider(redis=Depends(get_redis)):
            db = self.Session()
            try:
                yield repo_cls(db, redis)
            finally:
                db.close()
        return provider

    def _dashboard_session(self):
        db = self.Session()
        try:
            yield db
        finally:
            db.close()

    def overrides(self):
        return {
            container.get_session: self._dashboard_session,
            container.get_auth_repository: self._with_session(_plain(SqlAlchemyAuthRepository)),
            container.get_user_repository: self._with_session(_plain(SqlAlchemyUserRepository)),
            container.get_menu_repository: self._with_session(_cached(SqlAlchemyMenuRepository)),
            container.get_order_repository: self._with_session(_plain(SqlAlchemyOrderRepository)),
            container.get_delivery_repository: self._with_session(_plain(SqlAlchemyDeliveryRepository)),
        }

    def create_user(self, email, role=Role.STUDENT, password=PASSWORD):
        with self.Session() as db:
            return UserService(SqlAlchemyUserRepository(db)).create_user(email, password, role)

    def stored_secrets(self, user_id):
        """То, что реально лежит в БД: хеш пароля и хеши refresh-токенов."""
        with self.Session() as db:
            user = db.get(models.User, user_id)
            tokens = db.query(models.RefreshToken).filter_by(user_id=user_id)
            return user.password_hash, [t.token_hash for t in tokens]

    def block_user(self, user_id):
        with self.Session() as db:
            db.get(models.User, user_id).is_blocked = True
            db.commit()


class MemoryBackend:
    def __init__(self):
        self.storage = InMemoryStorage()

    def overrides(self):
        s = self.storage
        return {
            container.get_session: lambda: None,
            dashboard_router._get_memory_storage: lambda: s,
            container.get_auth_repository: lambda: InMemoryAuthRepository(s),
            container.get_user_repository: lambda: InMemoryUserRepository(s),
            container.get_menu_repository: lambda redis=Depends(get_redis): (
                container.with_menu_cache(InMemoryMenuRepository(s), redis)
            ),
            container.get_order_repository: lambda: InMemoryOrderRepository(s),
            container.get_delivery_repository: lambda: InMemoryDeliveryRepository(s),
        }

    def create_user(self, email, role=Role.STUDENT, password=PASSWORD):
        return UserService(InMemoryUserRepository(self.storage)).create_user(email, password, role)

    def stored_secrets(self, user_id):
        tokens = self.storage.refresh_tokens.values()
        return (
            self.storage.users[user_id].password_hash,
            [t.token_hash for t in tokens if t.user_id == user_id],
        )

    def block_user(self, user_id):
        self.storage.users[user_id].is_blocked = True


def install(app, backend, redis):
    """Подменяет репозитории и Redis; у каждого теста — свой счётчик лимитов."""
    app.dependency_overrides.update(backend.overrides())
    app.dependency_overrides[get_redis] = lambda: redis
    # Без брокера Celery: фоновые задачи проверяются в tests/test_tasks.py.
    app.dependency_overrides.setdefault(container.get_order_notifier, NullOrderNotifier)


def register(client, email="student@sirius.ru", password=PASSWORD):
    return client.post(
        "/users/register",
        json={"email": email, "password": password, "phone": "+79991234567"},
    )


def login(client, email, password=PASSWORD) -> dict:
    """Возвращает пару токенов."""
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.json()
    return r.json()


def auth(client, email, password=PASSWORD) -> dict:
    """Заголовок Authorization для пользователя."""
    return {"Authorization": f"Bearer {login(client, email, password)['access_token']}"}
