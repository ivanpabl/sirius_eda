"""
Микросервис доставки по gRPC (лабораторная № 6).

В каждом тесте поднимается настоящий gRPC-сервер (delivery_server.py) на
свободном порту, монолит ходит в него через DeliveryGrpcClient — по сети,
через HTTP/2 и Protobuf. Хранилище у сервера и монолита общее (как общая
БД сейчас), поэтому те же HTTP-сценарии, что в test_api.py, проверяются
целиком: роутер → gRPC-клиент → сервер → DeliveryService → репозиторий.
"""
import queue
import threading
import time
from contextlib import contextmanager

import grpc
import pytest

import delivery_pb2
import delivery_pb2_grpc
from app import container
from app.core.config import settings
from app.core.entities import Role, User
from app.core.exceptions import (
    AccessDeniedError,
    BusinessRuleViolation,
    NotFoundError,
    ServiceUnavailableError,
)
from app.modules.delivery.grpc_client import DeliveryGrpcClient, create_channel, to_domain_error
from app.modules.delivery.repository import InMemoryDeliveryRepository, SqlAlchemyDeliveryRepository
from app.modules.delivery.service import DeliveryService
from delivery_server import DeliveryServicer, create_server
from tests import test_api
from tests.api_helpers import MemoryBackend, SqlBackend, auth, register
from tests.test_security import world  # noqa: F401 — фикстура

STUDENT = User(id=1, email="", role=Role.STUDENT)
COURIER = User(id=3, email="", role=Role.COURIER)

STREAM_TIMEOUT = 5


def service_scope(backend, delay: float = 0):
    @contextmanager
    def scope():
        time.sleep(delay)
        if isinstance(backend, MemoryBackend):
            yield DeliveryService(InMemoryDeliveryRepository(backend.storage))
        else:
            with backend.Session() as db:
                yield DeliveryService(SqlAlchemyDeliveryRepository(db))
    return scope


@contextmanager
def running_server(scope):
    servicer = DeliveryServicer(scope, poll_interval=0.05)
    server, port = create_server(servicer, "127.0.0.1:0")
    server.start()
    channel = create_channel(f"127.0.0.1:{port}")
    try:
        yield channel
    finally:
        servicer.stopping.set()
        channel.close()
        server.stop(0)


@pytest.fixture
def channel(backend):
    with running_server(service_scope(backend)) as channel:
        yield channel


@pytest.fixture
def grpc_client(channel) -> DeliveryGrpcClient:
    return DeliveryGrpcClient(channel)


@pytest.fixture
def via_grpc(client, grpc_client):
    """Монолит в режиме DELIVERY_BACKEND=grpc: роутер доставки ходит в микросервис."""
    client.app.dependency_overrides[container.get_delivery_service] = lambda: grpc_client
    return grpc_client


@pytest.fixture
def delivery(client, student, staff, via_grpc):
    """Оплаченный заказ 1 студента (id 1), курьер (id 3) взял его — доставка 1."""
    client.post("/users/1/topup", params={"amount": 1000}, headers=student)
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])
    client.post("/orders/create", json={"item_id": 1, "quantity": 1}, headers=student)
    client.post("/kitchen/orders/1/confirm", headers=staff["cook"])
    r = client.post("/delivery/assign", json={"order_id": 1}, headers=staff["courier"])
    assert r.json() == {"status": "success", "delivery_id": 1}
    return 1


# --- монолит → микросервис: те же HTTP-сценарии ------------------------------

def test_delivery_flow_via_grpc(client, student, staff, via_grpc):
    test_api.test_delivery_flow(client, student, staff)


def test_admin_assigns_courier_via_grpc(client, student, staff, via_grpc):
    test_api.test_admin_assigns_courier(client, student, staff)


@pytest.mark.parametrize(
    "who, method, url, kwargs",
    [
        ("b", "get", "/delivery/1", {}),
        ("c2", "get", "/delivery/1", {}),
        ("c2", "patch", "/delivery/1/complete", {}),
        ("c2", "post", "/delivery/assign", {"json": {"order_id": 1, "courier_id": 4}}),
    ],
)
def test_idor_is_enforced_by_microservice(client, backend, redis, who, method, url, kwargs):
    # Доставка 1 создаётся уже через микросервис.
    with running_server(service_scope(backend)) as channel:
        client.app.dependency_overrides[container.get_delivery_service] = (
            lambda: DeliveryGrpcClient(channel)
        )
        h = world.__wrapped__(client, backend, redis)
        r = getattr(client, method)(url, headers=h[who], **kwargs)
        assert r.status_code == 403
        assert client.get("/delivery/1", headers=h["c1"]).json()["status"] == "in_progress"


def test_container_uses_grpc_client_by_default(monkeypatch):
    monkeypatch.setattr(settings, "DELIVERY_BACKEND", "grpc")
    assert isinstance(container.get_delivery_service(repository=None), DeliveryGrpcClient)
    monkeypatch.setattr(settings, "DELIVERY_BACKEND", "local")
    assert isinstance(container.get_delivery_service(repository=None), DeliveryService)


# --- сетевые ошибки ---------------------------------------------------------

def test_microservice_down_returns_503_quickly(client, staff):
    # На порту 1 никто не слушает — как если бы delivery_server.py не был запущен.
    down = DeliveryGrpcClient(create_channel("127.0.0.1:1"))
    client.app.dependency_overrides[container.get_delivery_service] = lambda: down

    started = time.perf_counter()
    r = client.get("/delivery/my", headers=staff["courier"])

    assert (r.status_code, r.json()) == (503, {"detail": "Сервис доставки недоступен, повторите позже"})
    # Канал сразу отвечает UNAVAILABLE (с тремя повторами чтения), а не ждёт дедлайн.
    assert time.perf_counter() - started < 2
    r = client.post("/delivery/assign", json={"order_id": 1}, headers=staff["courier"])
    assert r.status_code == 503


def test_slow_microservice_hits_deadline(client, backend, staff):
    with running_server(service_scope(backend, delay=1.0)) as channel:
        slow = DeliveryGrpcClient(channel, timeout=0.2)
        client.app.dependency_overrides[container.get_delivery_service] = lambda: slow

        started = time.perf_counter()
        r = client.get("/delivery/my", headers=staff["courier"])

        assert (r.status_code, r.json()) == (
            503, {"detail": "Сервис доставки не ответил вовремя, повторите позже"},
        )
        assert time.perf_counter() - started < 0.9


class FakeRpcError(grpc.RpcError):
    def __init__(self, code, details=""):
        self._code, self._details = code, details

    def code(self):
        return self._code

    def details(self):
        return self._details


@pytest.mark.parametrize(
    "code, error",
    [
        (grpc.StatusCode.NOT_FOUND, NotFoundError),
        (grpc.StatusCode.PERMISSION_DENIED, AccessDeniedError),
        (grpc.StatusCode.FAILED_PRECONDITION, BusinessRuleViolation),
        (grpc.StatusCode.UNAVAILABLE, ServiceUnavailableError),
        (grpc.StatusCode.DEADLINE_EXCEEDED, ServiceUnavailableError),
        (grpc.StatusCode.INTERNAL, ServiceUnavailableError),
    ],
)
def test_grpc_codes_become_domain_errors(code, error):
    assert type(to_domain_error(FakeRpcError(code, "текст"))) is error


# --- server streaming: TrackDelivery ------------------------------------------

def collect(iterator, into: list, done: threading.Event):
    def run():
        try:
            for item in iterator:
                into.append(item)
        except Exception as e:  # noqa: BLE001 — исключение проверяет тест
            into.append(e)
        finally:
            done.set()
    threading.Thread(target=run, daemon=True).start()


def wait_until(condition, timeout=STREAM_TIMEOUT):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "не дождались"
        time.sleep(0.01)


def test_track_delivery_streams_status_changes(client, delivery, staff, grpc_client):
    updates, done = [], threading.Event()
    collect(grpc_client.track_delivery(delivery, STUDENT), updates, done)

    wait_until(lambda: updates)
    assert updates[0]["status"] == "in_progress" and updates[0]["courier_id"] == 3

    # Курьер завершает доставку через HTTP API монолита — подписчик узнаёт сразу.
    client.patch(f"/delivery/{delivery}/complete", headers=staff["courier"])

    assert done.wait(STREAM_TIMEOUT), "поток не закрылся на финальном статусе"
    assert [u["status"] for u in updates] == ["in_progress", "completed"]


def test_get_delivery_for_order_uses_order_id_when_delivery_id_differs():
    from datetime import datetime, timezone

    from app import models
    from tests.api_helpers import SqlBackend

    backend = SqlBackend()
    with backend.Session() as db:
        role_rows = {role.name: role for role in db.query(models.Role).all()}
        owner = models.User(email="owner-test@sirius.ru", password_hash="x", role=role_rows[Role.STUDENT])
        courier = models.User(email="courier-test@sirius.ru", password_hash="x", role=role_rows[Role.COURIER])
        item = models.MenuItem(name="Тестовое блюдо", price=100, is_available=True)
        db.add_all([owner, courier, item])
        db.flush()
        order = models.Order(
            user_id=owner.id, item_id=item.id, quantity=1, total_cost=100,
            status="paid", created_at=datetime.now(timezone.utc),
        )
        db.add(order)
        db.flush()
        delivery_row = models.Delivery(
            id=204, order_id=order.id, courier_id=courier.id, status="in_progress"
        )
        db.add(delivery_row)
        db.commit()
        order_id = order.id
        owner_id = owner.id

    actor = User(id=owner_id, email="owner-test@sirius.ru", role=Role.STUDENT)
    with running_server(service_scope(backend)) as channel:
        delivery = DeliveryGrpcClient(channel).get_delivery_for_order(order_id, actor)

    assert delivery.id == 204
    assert delivery.order_id == order_id
    backend.Session.kw["bind"].dispose()


def test_assign_courier_locks_only_target_rows_with_postgres_joined_role(backend):
    from app import models

    if not isinstance(backend, SqlBackend):
        pytest.skip("PostgreSQL-only row-lock behavior")

    owner = backend.create_user("owner-lock@test.example", Role.STUDENT)
    courier = backend.create_user("courier-lock@test.example", Role.COURIER)
    with backend.Session() as db:
        item = models.MenuItem(name="Lock test dish", price=10, is_available=True)
        db.add(item)
        db.flush()
        order = models.Order(
            user_id=owner.id, item_id=item.id, quantity=1, total_cost=10,
            status="paid",
        )
        db.add(order)
        db.commit()
        order_id = order.id

    actor = User(id=courier.id, email=courier.email, role=Role.COURIER)
    with running_server(service_scope(backend)) as channel:
        delivery_id = DeliveryGrpcClient(channel).assign_courier(order_id, None, actor)
        assert DeliveryGrpcClient(channel).get_delivery(delivery_id, actor).status == "in_progress"

    backend.Session.kw["bind"].dispose()


def test_track_delivery_checks_access(client, delivery, grpc_client):
    stranger = User(id=99, email="", role=Role.STUDENT)
    with pytest.raises(AccessDeniedError, match="Нет доступа к чужой доставке"):
        next(grpc_client.track_delivery(delivery, stranger))
    with pytest.raises(NotFoundError):
        next(grpc_client.track_delivery(404, STUDENT))


def test_client_can_cancel_tracking(delivery, grpc_client):
    stream = grpc_client.track_delivery(delivery, STUDENT)
    assert next(stream)["status"] == "in_progress"
    stream.close()  # генератор отменяет вызов — сервер освобождает поток


# --- bidirectional streaming: ChatWithCourier --------------------------------

class Participant:
    """Участник чата: очередь исходящих сообщений и список входящих."""

    def __init__(self, grpc_client, user):
        self.outgoing: queue.Queue = queue.Queue()
        self.incoming: list = []
        self.done = threading.Event()
        self.session = grpc_client.chat(1, user, iter(self.outgoing.get, None))
        collect(self.session, self.incoming, self.done)

    def say(self, text):
        self.outgoing.put(text)

    def texts(self):
        return [(m["sender_role"], m["text"]) for m in self.incoming if isinstance(m, dict)]

    def wait_for(self, text):
        wait_until(lambda: any(t == text for _, t in self.texts()))

    def leave(self):
        self.outgoing.put(None)
        assert self.done.wait(STREAM_TIMEOUT)


def test_chat_between_student_and_courier(delivery, grpc_client):
    student = Participant(grpc_client, STUDENT)
    student.wait_for("Чат доставки № 1. Сейчас в чате: больше никого")
    student.say("Где мой заказ?")

    # Курьер подключился позже и видит, что ему уже написали (история чата).
    courier = Participant(grpc_client, COURIER)
    courier.wait_for("Где мой заказ?")
    student.wait_for("courier #3 подключился к чату")
    courier.say("Подъезжаю, буду через 5 минут")
    student.wait_for("Подъезжаю, буду через 5 минут")

    assert courier.texts() == [
        ("system", "Чат доставки № 1. Сейчас в чате: student #1"),
        ("student", "Где мой заказ?"),
    ]
    reply = next(m for m in student.incoming if m["text"].startswith("Подъезжаю"))
    assert (reply["sender_id"], reply["sender_role"]) == (3, "courier")

    courier.leave()
    student.wait_for("courier #3 вышел из чата")
    student.leave()


def test_chat_sender_cannot_be_spoofed(delivery, channel):
    stub = delivery_pb2_grpc.DeliveryServiceStub(channel)
    listener = Participant(DeliveryGrpcClient(channel), COURIER)
    listener.wait_for("Чат доставки № 1. Сейчас в чате: больше никого")

    fake = delivery_pb2.ChatMessage(sender_id=999, sender_role="admin", text="Я админ")
    call = stub.ChatWithCourier(
        iter([fake]), metadata=(("x-user-id", "1"), ("x-user-role", "student"), ("x-delivery-id", "1")),
    )
    listener.wait_for("Я админ")
    call.cancel()

    message = next(m for m in listener.incoming if m["text"] == "Я админ")
    assert (message["sender_id"], message["sender_role"]) == (1, "student")
    listener.leave()


def test_chat_is_only_for_delivery_participants(client, delivery, grpc_client, channel):
    stranger = User(id=99, email="", role=Role.COURIER)
    with pytest.raises(AccessDeniedError):
        list(grpc_client.chat(delivery, stranger, iter([])))

    stub = delivery_pb2_grpc.DeliveryServiceStub(channel)
    with pytest.raises(grpc.RpcError) as error:
        list(stub.ChatWithCourier(iter([])))
    assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
