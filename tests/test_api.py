"""
Интеграционные тесты HTTP API.

Один и тот же набор сценариев выполняется для двух реализаций
репозиториев: SQLAlchemy (на SQLite в памяти вместо PostgreSQL)
и in-memory. Роутеры и сервисы не меняются — подменяются только
провайдеры репозиториев в composition root (принцип подстановки Лисков).
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import container, models
from app.database import Base
from app.infrastructure.memory import InMemoryStorage
from app.main import app
from app.modules.delivery.repository import InMemoryDeliveryRepository, SqlAlchemyDeliveryRepository
from app.modules.menu.repository import InMemoryMenuRepository, SqlAlchemyMenuRepository
from app.modules.orders.repository import InMemoryOrderRepository, SqlAlchemyOrderRepository
from app.modules.users.repository import InMemoryUserRepository, SqlAlchemyUserRepository


class SqlBackend:
    def __init__(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine, autoflush=False)

    def _with_session(self, repo_cls):
        def provider():
            db = self.Session()
            try:
                yield repo_cls(db)
            finally:
                db.close()
        return provider

    def overrides(self):
        return {
            container.get_user_repository: self._with_session(SqlAlchemyUserRepository),
            container.get_menu_repository: self._with_session(SqlAlchemyMenuRepository),
            container.get_order_repository: self._with_session(SqlAlchemyOrderRepository),
            container.get_delivery_repository: self._with_session(SqlAlchemyDeliveryRepository),
        }

    def set_order_status(self, order_id, status):
        with self.Session() as db:
            db.get(models.Order, order_id).status = status
            db.commit()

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
            container.get_user_repository: lambda: InMemoryUserRepository(s),
            container.get_menu_repository: lambda: InMemoryMenuRepository(s),
            container.get_order_repository: lambda: InMemoryOrderRepository(s),
            container.get_delivery_repository: lambda: InMemoryDeliveryRepository(s),
        }

    def set_order_status(self, order_id, status):
        self.storage.orders[order_id].status = status

    def block_user(self, user_id):
        self.storage.users[user_id].is_blocked = True


@pytest.fixture(params=["sqlalchemy", "memory"])
def backend(request):
    return SqlBackend() if request.param == "sqlalchemy" else MemoryBackend()


@pytest.fixture
def client(backend):
    app.dependency_overrides.update(backend.overrides())
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def register(client, email="student@sirius.ru"):
    return client.post("/users/register", json={"email": email, "phone": "+79991234567"})


def test_full_order_flow(client, backend):
    assert register(client).json() == {
        "status": "success", "user_id": 1, "email": "student@sirius.ru",
    }
    assert client.post("/users/1/topup", params={"amount": 1000}).json() == {
        "status": "success", "new_balance": 1000.0,
    }
    assert client.post("/menu/items", json={"name": "Плов", "price": 250}).json() == {
        "status": "success", "item_id": 1,
    }

    r = client.post("/orders/create", json={"user_id": 1, "item_id": 1, "quantity": 3})
    assert r.status_code == 200
    assert r.json() == {"status": "success", "order_id": 1}

    # Баланс списан: 1000 - 3 * 250 = 250, пополняем на 1 → 251.
    assert client.post("/users/1/topup", params={"amount": 1}).json()["new_balance"] == 251

    r = client.post("/orders/create", json={"user_id": 1, "item_id": 1, "quantity": 2})
    assert (r.status_code, r.json()) == (
        400, {"detail": "Недостаточно средств на балансе студента"},
    )


@pytest.mark.parametrize(
    "payload, status, detail",
    [
        ({"user_id": 1, "item_id": 1, "quantity": 0}, 400, "Количество должно быть больше нуля"),
        ({"user_id": 99, "item_id": 1, "quantity": 1}, 404, "Пользователь не найден"),
        ({"user_id": 1, "item_id": 99, "quantity": 1}, 404, "Блюдо не найдено"),
    ],
)
def test_order_errors(client, payload, status, detail):
    register(client)
    client.post("/menu/items", json={"name": "Плов", "price": 250})
    r = client.post("/orders/create", json=payload)
    assert (r.status_code, r.json()) == (status, {"detail": detail})


def test_order_unavailable_item(client):
    register(client)
    client.post("/users/1/topup", params={"amount": 1000})
    client.post("/menu/items", json={"name": "Плов", "price": 250})
    client.patch("/menu/items/1", json={"is_available": False})
    r = client.post("/orders/create", json={"user_id": 1, "item_id": 1, "quantity": 1})
    assert (r.status_code, r.json()) == (400, {"detail": "Блюдо недоступно"})


def test_users_errors(client, backend):
    register(client)
    r = register(client)
    assert (r.status_code, r.json()["detail"]) == (400, "Пользователь с таким email уже зарегистрирован")

    r = client.post("/users/register", json={"email": "x@sirius.ru", "phone": "123"})
    assert (r.status_code, r.json()["detail"]) == (400, "Некорректный формат номера телефона")

    r = client.post("/users/register", json={"email": "not-an-email"})
    assert r.status_code == 422

    assert client.post("/users/1/topup", params={"amount": -5}).status_code == 400
    assert client.post("/users/1/topup", params={"amount": 50001}).json() == {
        "detail": "Максимальная сумма пополнения — 50000 рублей",
    }
    assert client.post("/users/99/topup", params={"amount": 5}).status_code == 404

    backend.block_user(1)
    r = client.post("/users/1/topup", params={"amount": 5})
    assert (r.status_code, r.json()["detail"]) == (403, "Пользователь заблокирован. Пополнение невозможно")


def test_menu_errors(client):
    assert client.post("/menu/items", json={"name": "Плов", "price": 0}).json() == {
        "detail": "Цена должна быть положительной",
    }
    assert client.post("/menu/items", json={"name": "П", "price": 10}).json() == {
        "detail": "Название блюда слишком короткое",
    }
    client.post("/menu/items", json={"name": "Плов", "price": 250})
    assert client.post("/menu/items", json={"name": "Плов", "price": 10}).json() == {
        "detail": "Блюдо с таким названием уже существует",
    }
    assert client.patch("/menu/items/1", json={"price": 300}).json() == {
        "status": "success", "item_id": 1,
    }
    assert client.patch("/menu/items/99", json={"price": 300}).status_code == 404


def test_delivery_flow(client, backend):
    register(client, "student@sirius.ru")
    register(client, "courier@sirius.ru")
    client.post("/users/1/topup", params={"amount": 1000})
    client.post("/menu/items", json={"name": "Плов", "price": 250})
    client.post("/orders/create", json={"user_id": 1, "item_id": 1, "quantity": 1})

    r = client.post("/delivery/assign", json={"order_id": 1, "courier_id": 2})
    assert (r.status_code, r.json()["detail"]) == (400, "Курьера можно назначить только на оплаченный заказ")

    backend.set_order_status(1, "paid")
    assert client.post("/delivery/assign", json={"order_id": 1, "courier_id": 2}).json() == {
        "status": "success", "delivery_id": 1,
    }
    r = client.post("/delivery/assign", json={"order_id": 1, "courier_id": 2})
    assert (r.status_code, r.json()["detail"]) == (400, "У курьера уже есть активная доставка")

    assert client.patch("/delivery/1/complete").json() == {"status": "success"}
    r = client.patch("/delivery/1/complete")
    assert (r.status_code, r.json()["detail"]) == (400, "Доставка уже завершена")
    assert client.patch("/delivery/99/complete").status_code == 404
