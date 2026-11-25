import os

# Тестам не нужны PostgreSQL, Redis и файл .env: настройки задаются явно
# до импорта приложения (значения из окружения важнее значений из .env).
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["REPOSITORY_BACKEND"] = "memory"
os.environ["DEBUG"] = "False"
os.environ["ALLOWED_ORIGINS"] = '["https://sirius-food.ru"]'
# Доставка в процессе; через gRPC — tests/test_delivery_grpc.py со своим сервером.
os.environ["DELIVERY_BACKEND"] = "local"

import pytest

from app.core import security
from app.core.entities import MenuItem, Role, User
from app.infrastructure.memory import InMemoryStorage

# bcrypt с минимальной стоимостью: тесты быстрее, алгоритм тот же.
security.pwd_context.update(bcrypt__rounds=4)


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def add_user(storage):
    def _add(
        balance: float = 0.0,
        is_blocked: bool = False,
        email: str | None = None,
        role: str = Role.STUDENT,
        password: str = "password123",
    ) -> User:
        user_id = storage.next_id("users")
        user = User(
            id=user_id,
            email=email or f"user{user_id}@sirius.ru",
            balance=balance,
            is_blocked=is_blocked,
            role=role,
            password_hash=security.hash_password(password),
        )
        storage.users[user_id] = user
        return storage.copy(user)

    return _add


@pytest.fixture
def add_menu_item(storage):
    def _add(price: float = 100.0, is_available: bool = True, name: str | None = None) -> MenuItem:
        item_id = storage.next_id("menu_items")
        item = MenuItem(
            id=item_id,
            name=name or f"Блюдо {item_id}",
            price=price,
            is_available=is_available,
        )
        storage.menu_items[item_id] = item
        return item

    return _add


@pytest.fixture(params=["sqlalchemy", "memory"])
def backend(request):
    from tests.api_helpers import MemoryBackend, SqlBackend

    return SqlBackend() if request.param == "sqlalchemy" else MemoryBackend()


@pytest.fixture
def redis():
    """Redis в памяти процесса (fakeredis) — свой для каждого теста."""
    import fakeredis

    return fakeredis.FakeRedis()


@pytest.fixture
def client(backend, redis):
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.api_helpers import install

    install(app, backend, redis)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def staff(client, backend):
    """Повар, курьер и администратор (через API их создать нельзя)."""
    from tests.api_helpers import auth

    backend.create_user("cook@sirius.ru", Role.COOK)
    backend.create_user("courier@sirius.ru", Role.COURIER)
    backend.create_user("admin@sirius.ru", Role.ADMIN)
    return {
        "cook": auth(client, "cook@sirius.ru"),
        "courier": auth(client, "courier@sirius.ru"),
        "admin": auth(client, "admin@sirius.ru"),
    }


@pytest.fixture
def student(client):
    """Студент student@sirius.ru (id=1), зарегистрированный через API."""
    from tests.api_helpers import auth, register

    assert register(client).json() == {
        "status": "success", "user_id": 1, "email": "student@sirius.ru",
    }
    return auth(client, "student@sirius.ru")
