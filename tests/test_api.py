"""
Интеграционные тесты HTTP API для авторизованных пользователей:
структура ответов после внедрения безопасности не изменилась.
Каждый тест выполняется на двух реализациях репозиториев.
"""
import pytest

from app.core.entities import Role
from tests.api_helpers import auth, register


@pytest.fixture
def staff(client, backend):
    """Повар, курьер и администратор (через API их создать нельзя)."""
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
    assert register(client).json() == {
        "status": "success", "user_id": 1, "email": "student@sirius.ru",
    }
    return auth(client, "student@sirius.ru")


def test_full_order_flow(client, student, staff):
    assert client.post("/users/1/topup", params={"amount": 1000}, headers=student).json() == {
        "status": "success", "new_balance": 1000.0,
    }
    assert client.post(
        "/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"]
    ).json() == {"status": "success", "item_id": 1}

    r = client.post("/orders/create", json={"item_id": 1, "quantity": 3}, headers=student)
    assert (r.status_code, r.json()) == (200, {"status": "success", "order_id": 1})

    # Баланс списан: 1000 - 3 * 250 = 250, пополняем на 1 → 251.
    r = client.post("/users/1/topup", params={"amount": 1}, headers=student)
    assert r.json()["new_balance"] == 251

    r = client.post("/orders/create", json={"item_id": 1, "quantity": 2}, headers=student)
    assert (r.status_code, r.json()) == (
        400, {"detail": "Недостаточно средств на балансе студента"},
    )

    me = client.get("/users/me", headers=student).json()
    assert (me["id"], me["role"], me["balance"]) == (1, "student", 251)
    assert "password_hash" not in me

    orders = client.get("/orders/my", headers=student).json()
    assert [(o["id"], o["status"]) for o in orders] == [(1, "processing")]


def test_cancel_order_refunds_balance(client, student, staff):
    client.post("/users/1/topup", params={"amount": 1000}, headers=student)
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])
    client.post("/orders/create", json={"item_id": 1, "quantity": 2}, headers=student)

    # Цена изменилась после заказа — возвращается уплаченная сумма.
    client.patch("/menu/items/1", json={"price": 999}, headers=staff["cook"])

    assert client.post("/orders/1/cancel", headers=student).json() == {"status": "success"}
    assert client.get("/users/me", headers=student).json()["balance"] == 1000
    assert client.get("/orders/1", headers=student).json()["status"] == "cancelled"

    r = client.post("/orders/1/cancel", headers=student)
    assert (r.status_code, r.json()["detail"]) == (
        400, "Отменить можно только заказ в статусе processing",
    )
    assert client.post("/orders/99/cancel", headers=student).status_code == 404


@pytest.mark.parametrize(
    "payload, status, detail",
    [
        ({"item_id": 1, "quantity": 0}, 400, "Количество должно быть больше нуля"),
        ({"item_id": 99, "quantity": 1}, 404, "Блюдо не найдено"),
    ],
)
def test_order_errors(client, student, staff, payload, status, detail):
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])
    r = client.post("/orders/create", json=payload, headers=student)
    assert (r.status_code, r.json()) == (status, {"detail": detail})


def test_order_unavailable_item(client, student, staff):
    client.post("/users/1/topup", params={"amount": 1000}, headers=student)
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])
    client.patch("/menu/items/1", json={"is_available": False}, headers=staff["cook"])
    r = client.post("/orders/create", json={"item_id": 1, "quantity": 1}, headers=student)
    assert (r.status_code, r.json()) == (400, {"detail": "Блюдо недоступно"})


def test_users_errors(client, backend, student, staff):
    r = register(client)
    assert (r.status_code, r.json()["detail"]) == (400, "Пользователь с таким email уже зарегистрирован")

    r = client.post(
        "/users/register",
        json={"email": "x@sirius.ru", "password": "password123", "phone": "123"},
    )
    assert (r.status_code, r.json()["detail"]) == (400, "Некорректный формат номера телефона")

    r = client.post("/users/register", json={"email": "not-an-email", "password": "password123"})
    assert r.status_code == 422
    r = client.post("/users/register", json={"email": "y@sirius.ru", "password": "short"})
    assert r.status_code == 422

    assert client.post("/users/1/topup", params={"amount": -5}, headers=student).status_code == 400
    assert client.post("/users/1/topup", params={"amount": 50001}, headers=student).json() == {
        "detail": "Максимальная сумма пополнения — 50000 рублей",
    }
    r = client.post("/users/99/topup", params={"amount": 5}, headers=staff["admin"])
    assert r.status_code == 404

    # Администратор блокирует студента — пополнение (и вход) запрещены.
    r = client.patch("/users/1/block", json={"is_blocked": True}, headers=staff["admin"])
    assert r.json()["is_blocked"] is True
    r = client.post("/users/1/topup", params={"amount": 5}, headers=staff["admin"])
    assert (r.status_code, r.json()["detail"]) == (403, "Пользователь заблокирован. Пополнение невозможно")


def test_admin_changes_role(client, student, staff):
    r = client.patch("/users/1/role", json={"role": "courier"}, headers=staff["admin"])
    assert (r.status_code, r.json()["role"]) == (200, "courier")
    # Роль читается из БД при каждом запросе: старый токен уже с новой ролью.
    assert client.get("/delivery/my", headers=student).status_code == 200

    r = client.patch("/users/4/role", json={"role": "student"}, headers=staff["admin"])
    assert (r.status_code, r.json()["detail"]) == (400, "Нельзя изменить собственную роль")
    r = client.patch("/users/1/role", json={"role": "superuser"}, headers=staff["admin"])
    assert r.status_code == 422


def test_menu_errors(client, staff):
    cook = staff["cook"]
    assert client.post("/menu/items", json={"name": "Плов", "price": 0}, headers=cook).json() == {
        "detail": "Цена должна быть положительной",
    }
    assert client.post("/menu/items", json={"name": "П", "price": 10}, headers=cook).json() == {
        "detail": "Название блюда слишком короткое",
    }
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=cook)
    assert client.post("/menu/items", json={"name": "Плов", "price": 10}, headers=cook).json() == {
        "detail": "Блюдо с таким названием уже существует",
    }
    assert client.patch("/menu/items/1", json={"price": 300}, headers=staff["admin"]).json() == {
        "status": "success", "item_id": 1,
    }
    assert client.patch("/menu/items/99", json={"price": 300}, headers=cook).status_code == 404
    # Чтение меню публично.
    assert client.get("/menu/items").json() == [
        {"id": 1, "name": "Плов", "price": 300, "is_available": True},
    ]


def test_delivery_flow(client, student, staff):
    client.post("/users/1/topup", params={"amount": 1000}, headers=student)
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])
    client.post("/orders/create", json={"item_id": 1, "quantity": 1}, headers=student)

    courier = staff["courier"]
    r = client.post("/delivery/assign", json={"order_id": 1}, headers=courier)
    assert (r.status_code, r.json()["detail"]) == (400, "Курьера можно назначить только на оплаченный заказ")

    assert [o["id"] for o in client.get("/kitchen/orders", headers=staff["cook"]).json()] == [1]
    r = client.post("/kitchen/orders/1/confirm", headers=staff["cook"])
    assert r.json()["status"] == "paid"
    # Подтверждённый кухней заказ отменить нельзя.
    assert client.post("/orders/1/cancel", headers=student).status_code == 400

    # Курьер берёт заказ себе: courier_id — из токена.
    assert client.post("/delivery/assign", json={"order_id": 1}, headers=courier).json() == {
        "status": "success", "delivery_id": 1,
    }
    r = client.post("/delivery/assign", json={"order_id": 1}, headers=courier)
    assert (r.status_code, r.json()["detail"]) == (400, "У курьера уже есть активная доставка")

    assert [d["id"] for d in client.get("/delivery/my", headers=courier).json()] == [1]
    # Автор заказа видит свою доставку.
    assert client.get("/delivery/1", headers=student).json()["status"] == "in_progress"

    assert client.patch("/delivery/1/complete", headers=courier).json() == {"status": "success"}
    r = client.patch("/delivery/1/complete", headers=courier)
    assert (r.status_code, r.json()["detail"]) == (400, "Доставка уже завершена")
    assert client.patch("/delivery/99/complete", headers=courier).status_code == 404
    assert client.get("/orders/1", headers=student).json()["status"] == "delivered"


def test_admin_assigns_courier(client, student, staff):
    client.post("/users/1/topup", params={"amount": 1000}, headers=student)
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])
    client.post("/orders/create", json={"item_id": 1, "quantity": 1}, headers=student)
    client.post("/kitchen/orders/1/confirm", headers=staff["cook"])

    admin = staff["admin"]
    r = client.post("/delivery/assign", json={"order_id": 1}, headers=admin)
    assert (r.status_code, r.json()["detail"]) == (400, "Укажите courier_id")
    # Назначить можно только пользователя с ролью courier.
    r = client.post("/delivery/assign", json={"order_id": 1, "courier_id": 1}, headers=admin)
    assert (r.status_code, r.json()["detail"]) == (400, "Пользователь не является курьером")
    r = client.post("/delivery/assign", json={"order_id": 1, "courier_id": 3}, headers=admin)
    assert r.json() == {"status": "success", "delivery_id": 1}
