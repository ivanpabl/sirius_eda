"""
Тесты безопасности: аутентификация (401), RBAC (403), IDOR (403),
rate limiting (429), ротация refresh-токенов, Secure by Default.
Каждый HTTP-тест выполняется на двух реализациях репозиториев.
"""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

from app.core.config import settings
from app.core.entities import Role
from tests.api_helpers import PASSWORD, auth, login, register


@pytest.fixture
def world(client, backend, redis):
    """Два студента, повар, два курьера, админ; у студента A — заказ и доставка."""
    register(client, "a@sirius.ru")                       # id 1
    register(client, "b@sirius.ru")                       # id 2
    backend.create_user("cook@sirius.ru", Role.COOK)      # id 3
    backend.create_user("c1@sirius.ru", Role.COURIER)     # id 4
    backend.create_user("c2@sirius.ru", Role.COURIER)     # id 5
    backend.create_user("admin@sirius.ru", Role.ADMIN)    # id 6

    h = {}
    for name in ("a", "b", "cook", "c1", "c2", "admin"):
        h[name] = auth(client, f"{name}@sirius.ru")
        # Шесть входов подряд с одного IP упёрлись бы в rate limit (5 в минуту).
        redis.flushall()
    client.post("/users/1/topup", params={"amount": 1000}, headers=h["a"])
    client.post("/users/2/topup", params={"amount": 1000}, headers=h["b"])
    client.post("/menu/items", json={"name": "Плов", "price": 100}, headers=h["cook"])
    client.post("/orders/create", json={"item_id": 1, "quantity": 1}, headers=h["a"])  # заказ 1
    client.post("/orders/create", json={"item_id": 1, "quantity": 1}, headers=h["a"])  # заказ 2
    client.post("/kitchen/orders/1/confirm", headers=h["cook"])
    client.post("/delivery/assign", json={"order_id": 1}, headers=h["c1"])            # доставка 1
    return h


# --- 401: без токена / с плохим токеном ------------------------------------

PROTECTED = [
    ("post", "/orders/create", {"json": {"item_id": 1, "quantity": 1}}),
    ("post", "/orders/1/cancel", {}),
    ("get", "/orders/my", {}),
    ("get", "/kitchen/orders", {}),
    ("post", "/users/1/topup", {"params": {"amount": 10}}),
    ("get", "/users/me", {}),
    ("post", "/menu/items", {"json": {"name": "Плов", "price": 10}}),
    ("patch", "/menu/items/1", {"json": {"price": 10}}),
    ("post", "/delivery/assign", {"json": {"order_id": 1}}),
    ("patch", "/delivery/1/complete", {}),
    ("get", "/delivery/1", {}),
]


@pytest.mark.parametrize("method, url, kwargs", PROTECTED)
def test_no_token_returns_401(client, method, url, kwargs):
    r = getattr(client, method)(url, **kwargs)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def _forge(payload: dict, key: str = settings.SECRET_KEY) -> str:
    return jwt.encode(payload, key, algorithm="HS256")


def test_invalid_tokens_return_401(client, world):
    future = datetime.now(timezone.utc) + timedelta(minutes=5)
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    valid = world["a"]["Authorization"].split()[1]
    header, payload, signature = valid.split(".")
    # Злоумышленник подменил sub в payload на id жертвы — подпись не сходится.
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["sub"] = "2"
    tampered_payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()

    bad_tokens = [
        "garbage",
        f"{header}.{tampered_payload}.{signature}",
        _forge({"sub": "1", "exp": future, "type": "access"}, key="wrong-key"),
        _forge({"sub": "1", "exp": past, "type": "access"}),
        _forge({"sub": "999", "exp": future, "type": "access"}),
        # refresh-токен нельзя использовать вместо access.
        login(client, "a@sirius.ru")["refresh_token"],
        # Алгоритм none — подпись отсутствует.
        jwt.encode({"sub": "1", "exp": future, "type": "access"}, "", algorithm="HS256")
        .rsplit(".", 1)[0] + ".",
    ]
    for token in bad_tokens:
        r = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401, token


# --- 403: чужая роль (RBAC) -------------------------------------------------

@pytest.mark.parametrize(
    "who, method, url, kwargs",
    [
        ("a", "get", "/kitchen/orders", {}),                  # студент не видит кухню
        ("c1", "get", "/kitchen/orders", {}),                 # курьер тоже
        ("a", "post", "/kitchen/orders/2/confirm", {}),
        ("cook", "post", "/orders/create", {"json": {"item_id": 1, "quantity": 1}}),
        ("c1", "post", "/orders/create", {"json": {"item_id": 1, "quantity": 1}}),
        ("a", "post", "/menu/items", {"json": {"name": "Суп", "price": 10}}),
        ("c1", "patch", "/menu/items/1", {"json": {"price": 1}}),
        ("a", "post", "/delivery/assign", {"json": {"order_id": 1}}),
        ("a", "get", "/delivery/my", {}),
        ("a", "patch", "/delivery/1/complete", {}),
        ("a", "patch", "/users/2/role", {"json": {"role": "admin"}}),
        ("cook", "patch", "/users/1/block", {"json": {"is_blocked": True}}),
    ],
)
def test_wrong_role_returns_403(client, world, who, method, url, kwargs):
    r = getattr(client, method)(url, headers=world[who], **kwargs)
    assert r.status_code == 403


# --- 403: чужой объект (IDOR) -----------------------------------------------

@pytest.mark.parametrize(
    "who, method, url, kwargs",
    [
        ("b", "post", "/orders/2/cancel", {}),                # чужой заказ
        ("b", "get", "/orders/2", {}),
        ("c1", "get", "/orders/2", {}),
        ("b", "post", "/users/1/topup", {"params": {"amount": 10}}),
        ("b", "get", "/users/1", {}),
        ("b", "get", "/delivery/1", {}),                      # доставка чужого заказа
        ("c2", "get", "/delivery/1", {}),                     # чужая доставка курьера
        ("c2", "patch", "/delivery/1/complete", {}),
        ("c2", "post", "/delivery/assign", {"json": {"order_id": 1, "courier_id": 4}}),
    ],
)
def test_foreign_object_returns_403(client, world, who, method, url, kwargs):
    r = getattr(client, method)(url, headers=world[who], **kwargs)
    assert r.status_code == 403


def test_idor_leaves_object_unchanged(client, world):
    assert client.post("/orders/2/cancel", headers=world["b"]).status_code == 403
    assert client.get("/orders/2", headers=world["a"]).json()["status"] == "processing"
    # Владелец и администратор — могут.
    assert client.post("/orders/2/cancel", headers=world["a"]).status_code == 200
    assert client.get("/orders/1", headers=world["cook"]).status_code == 200
    assert client.get("/delivery/1", headers=world["admin"]).status_code == 200


def test_user_id_in_payload_is_ignored(client, world):
    """user_id из тела запроса не используется: заказ оформляется на владельца токена."""
    before = client.get("/users/me", headers=world["a"]).json()["balance"]
    r = client.post(
        "/orders/create",
        json={"user_id": 1, "item_id": 1, "quantity": 1},
        headers=world["b"],
    )
    order = client.get(f"/orders/{r.json()['order_id']}", headers=world["b"]).json()
    assert order["user_id"] == 2
    assert client.get("/users/me", headers=world["a"]).json()["balance"] == before


def test_registration_cannot_choose_role(client):
    r = client.post(
        "/users/register",
        json={"email": "evil@sirius.ru", "password": PASSWORD, "role": "admin"},
    )
    assert r.status_code == 200
    me = client.get("/users/me", headers=auth(client, "evil@sirius.ru")).json()
    assert me["role"] == "student"


def test_blocked_user_is_rejected(client, backend, world):
    backend.block_user(1)
    # Уже выданный токен перестаёт работать сразу.
    assert client.get("/users/me", headers=world["a"]).status_code == 403
    r = client.post("/auth/login", json={"email": "a@sirius.ru", "password": PASSWORD})
    assert r.status_code == 403


# --- аутентификация ----------------------------------------------------------

def test_login_does_not_reveal_registered_emails(client):
    register(client, "a@sirius.ru")
    wrong_password = client.post("/auth/login", json={"email": "a@sirius.ru", "password": "x" * 8})
    unknown_email = client.post("/auth/login", json={"email": "no@sirius.ru", "password": "x" * 8})
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_swagger_authorize_form_login(client):
    register(client, "a@sirius.ru")
    r = client.post("/auth/token", data={"username": "a@sirius.ru", "password": PASSWORD})
    assert r.status_code == 200
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/users/me", headers=headers).json()["email"] == "a@sirius.ru"


def test_jwt_payload_has_no_personal_data(client):
    register(client, "a@sirius.ru")
    token = login(client, "a@sirius.ru")["access_token"]
    claims = jwt.get_unverified_claims(token)
    assert set(claims) == {"sub", "exp", "type", "jti"}
    assert "a@sirius.ru" not in json.dumps(claims)


# --- rate limiting (429) ------------------------------------------------------

def test_login_rate_limit_returns_429(client):
    register(client, "a@sirius.ru")
    bad = {"email": "a@sirius.ru", "password": "wrong-password"}
    codes = [client.post("/auth/login", json=bad).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    r = client.post("/auth/login", json={"email": "a@sirius.ru", "password": PASSWORD})
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0


def test_login_endpoints_share_rate_limit(client):
    """Чередование /auth/login и /auth/token не удваивает число попыток."""
    for i in range(5):
        if i % 2:
            client.post("/auth/login", json={"email": "a@sirius.ru", "password": "x" * 8})
        else:
            client.post("/auth/token", data={"username": "a@sirius.ru", "password": "x" * 8})
    r = client.post("/auth/token", data={"username": "a@sirius.ru", "password": "x" * 8})
    assert r.status_code == 429


def test_register_rate_limit(client):
    codes = [register(client, f"u{i}@sirius.ru").status_code for i in range(6)]
    assert codes == [200] * 5 + [429]


# --- Refresh Token rotation ---------------------------------------------------

def test_refresh_rotation(client):
    register(client, "a@sirius.ru")
    first = login(client, "a@sirius.ru")

    r = client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert r.status_code == 200
    second = r.json()
    assert second["refresh_token"] != first["refresh_token"]
    headers = {"Authorization": f"Bearer {second['access_token']}"}
    assert client.get("/users/me", headers=headers).status_code == 200

    # Новый refresh-токен работает, пока им не воспользовались.
    r = client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert r.status_code == 200


def test_refresh_token_reuse_resets_all_sessions(client):
    register(client, "a@sirius.ru")
    other_device = login(client, "a@sirius.ru")
    stolen = login(client, "a@sirius.ru")["refresh_token"]

    # Легитимный клиент обновил токены — украденный refresh отозван.
    legit = client.post("/auth/refresh", json={"refresh_token": stolen}).json()

    # Злоумышленник предъявляет старый refresh-токен → 401 и сброс всех сессий.
    r = client.post("/auth/refresh", json={"refresh_token": stolen})
    assert r.status_code == 401
    assert "завершены" in r.json()["detail"]

    for token in (legit["refresh_token"], other_device["refresh_token"]):
        assert client.post("/auth/refresh", json={"refresh_token": token}).status_code == 401


def test_refresh_rejects_access_token_and_garbage(client):
    register(client, "a@sirius.ru")
    tokens = login(client, "a@sirius.ru")
    for token in (tokens["access_token"], "garbage"):
        assert client.post("/auth/refresh", json={"refresh_token": token}).status_code == 401


def test_logout_revokes_refresh_token(client):
    register(client, "a@sirius.ru")
    tokens = login(client, "a@sirius.ru")
    assert client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code == 200
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


# --- хранение секретов ---------------------------------------------------------

def test_password_and_refresh_token_are_stored_hashed(client, backend):
    register(client, "a@sirius.ru")
    refresh = login(client, "a@sirius.ru")["refresh_token"]

    password_hash, token_hashes = backend.stored_secrets(user_id=1)
    assert password_hash.startswith("$2b$")          # bcrypt
    assert PASSWORD not in password_hash
    assert len(token_hashes) == 1
    assert token_hashes[0] != refresh and len(token_hashes[0]) == 64  # SHA-256


# --- Secure by Default --------------------------------------------------------

def test_docs_disabled_in_production(client):
    assert settings.DEBUG is False
    for url in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(url).status_code == 404


def test_cors_allows_only_configured_origins(client):
    preflight = {"Access-Control-Request-Method": "POST"}
    ok = client.options("/auth/login", headers={"Origin": "https://sirius-food.ru", **preflight})
    assert ok.headers["access-control-allow-origin"] == "https://sirius-food.ru"

    evil = client.options("/auth/login", headers={"Origin": "https://evil.example", **preflight})
    assert evil.status_code == 400
    assert "access-control-allow-origin" not in evil.headers
