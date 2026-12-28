"""
Микросервис доставки (лабораторная № 6). Отдельный процесс:

    python delivery_server.py

Слушает порт DELIVERY_GRPC_PORT (50051) и обслуживает gRPC-вызовы монолита.
Бизнес-правила доставки — тот же DeliveryService, что раньше работал внутри
монолита: при выносе по Strangler Fig логика переезжает, а не переписывается.

БД пока общая с монолитом (DATABASE_URL): микросервис владеет таблицей
deliveries, но читает orders и users и меняет статус заказа на delivered.
Следующий шаг — своя БД и события вместо общих таблиц (см. README).

Потоки: каждый вызов занимает поток пула (max_workers), стриминговый — на всё
время потока, чат — два (приём и отправка). Поэтому пул больше, чем нужно
для одних unary-вызовов.
"""
import logging
import queue
import signal
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from concurrent import futures
from contextlib import AbstractContextManager, contextmanager
from datetime import datetime, timezone

import grpc

import delivery_pb2
import delivery_pb2_grpc
from app.core.config import settings
from app.core.entities import Delivery, DeliveryStatus, User
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, DomainError, NotFoundError
from app.modules.delivery.service import DeliveryService
from app.modules.delivery.observability import (
    configure_delivery_logging,
    correlation_id_context,
)

logger = logging.getLogger("delivery_server")

ServiceScope = Callable[[], AbstractContextManager[DeliveryService]]

FINAL_STATUSES = {DeliveryStatus.COMPLETED, DeliveryStatus.CANCELLED}
CHAT_HISTORY = 50
MAX_MESSAGE_LENGTH = 1000

_CODE_BY_ERROR = (
    (NotFoundError, grpc.StatusCode.NOT_FOUND),
    (AccessDeniedError, grpc.StatusCode.PERMISSION_DENIED),
    (BusinessRuleViolation, grpc.StatusCode.FAILED_PRECONDITION),
)


def status_code(error: DomainError) -> grpc.StatusCode:
    return next(
        (code for cls, code in _CODE_BY_ERROR if isinstance(error, cls)),
        grpc.StatusCode.INVALID_ARGUMENT,
    )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def actor_to_user(actor: delivery_pb2.Actor) -> User:
    """Личность установил монолит по JWT; сервису нужны только id и роль."""
    return User(id=actor.id, email="", role=actor.role)


def to_info(delivery: Delivery) -> delivery_pb2.DeliveryInfo:
    return delivery_pb2.DeliveryInfo(
        id=delivery.id,
        order_id=delivery.order_id,
        courier_id=delivery.courier_id,
        status=delivery.status,
    )


class ChatHub:
    """
    Комнаты чата: одна на доставку. Каждый участник — очередь входящих
    сообщений. Последние CHAT_HISTORY сообщений хранятся, чтобы подключившийся
    позже (курьер был за рулём) увидел, что ему уже написали.
    Хранится в памяти процесса: при нескольких репликах сервиса нужен общий
    брокер (Redis Pub/Sub), иначе собеседники на разных репликах не услышат друг друга.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._members: dict[int, dict[queue.Queue, User]] = defaultdict(dict)
        self._history: dict[int, deque] = defaultdict(lambda: deque(maxlen=CHAT_HISTORY))

    def join(self, room: int, user: User) -> tuple[queue.Queue, list, list[User]]:
        inbox: queue.Queue = queue.Queue()
        with self._lock:
            others = list(self._members[room].values())
            self._members[room][inbox] = user
            history = list(self._history[room])
        return inbox, history, others

    def leave(self, room: int, inbox: queue.Queue) -> None:
        with self._lock:
            self._members[room].pop(inbox, None)
            if not self._members[room]:
                del self._members[room]

    def publish(self, room: int, message: delivery_pb2.ChatMessage, sender: queue.Queue | None) -> None:
        with self._lock:
            if message.sender_role != "system":
                self._history[room].append(message)
            recipients = [q for q in self._members.get(room, {}) if q is not sender]
        for inbox in recipients:
            inbox.put(message)


class DeliveryServicer(delivery_pb2_grpc.DeliveryServiceServicer):
    """
    Транспортный слой микросервиса — аналог router.py: принимает gRPC-запрос,
    вызывает DeliveryService, переводит доменные исключения в коды gRPC.
    """

    def __init__(self, service_scope: ServiceScope, poll_interval: float = 1.0):
        self.service_scope = service_scope
        self.poll_interval = poll_interval
        self.chat = ChatHub()
        # Сигнал остановки для стриминговых вызовов (graceful shutdown).
        self.stopping = threading.Event()

    def _run(self, context, method: str, action):
        started = time.perf_counter()
        try:
            with self.service_scope() as service:
                result = action(service)
        except DomainError as e:
            code = status_code(e)
            logger.info("%s → %s: %s", method, code.name, e.message)
            context.abort(code, e.message)
        except Exception:
            logger.exception("%s → INTERNAL", method)
            context.abort(grpc.StatusCode.INTERNAL, "Внутренняя ошибка сервиса доставки")
        logger.info("%s → OK за %.1f мс", method, (time.perf_counter() - started) * 1000)
        return result

    # --- unary ------------------------------------------------------------------

    def AssignCourier(self, request, context):
        courier_id = request.courier_id if request.HasField("courier_id") else None
        metadata = dict(context.invocation_metadata())
        correlation_id = metadata.get("x-correlation-id", "-")
        context_token = correlation_id_context.set(correlation_id)
        try:
            logger.info("assign_courier_started", extra={"correlation_id": correlation_id})
            delivery_id = self._run(context, "AssignCourier", lambda s: s.assign_courier(
                request.order_id, courier_id, actor_to_user(request.actor), correlation_id
            ))
        finally:
            correlation_id_context.reset(context_token)
        return delivery_pb2.AssignCourierResponse(
            delivery_id=delivery_id, status=DeliveryStatus.IN_PROGRESS
        )

    def CompleteDelivery(self, request, context):
        self._run(context, "CompleteDelivery", lambda s: s.complete_delivery(
            request.delivery_id, actor_to_user(request.actor)
        ))
        return delivery_pb2.CompleteDeliveryResponse(status=DeliveryStatus.COMPLETED)

    def GetDelivery(self, request, context):
        delivery = self._run(context, "GetDelivery", lambda s: s.get_delivery(
            request.delivery_id, actor_to_user(request.actor)
        ))
        return to_info(delivery)

    def GetDeliveryForOrder(self, request, context):
        delivery = self._run(context, "GetDeliveryForOrder", lambda s: s.get_delivery_for_order(
            request.order_id, actor_to_user(request.actor)
        ))
        return to_info(delivery)

    def ListCourierDeliveries(self, request, context):
        deliveries = self._run(context, "ListCourierDeliveries", lambda s: s.list_courier_deliveries(
            actor_to_user(request.actor)
        ))
        return delivery_pb2.ListCourierDeliveriesResponse(deliveries=[to_info(d) for d in deliveries])

    # --- server streaming ----------------------------------------------------------

    def TrackDelivery(self, request, context) -> Iterator[delivery_pb2.DeliveryStatus]:
        """
        Текущий статус сразу, затем каждое изменение. Статус меняют другие
        вызовы (CompleteDelivery) и, возможно, другие реплики, поэтому источник
        истины — БД: она опрашивается раз в poll_interval в новой сессии.
        Поток закрывается на финальном статусе, при отключении клиента
        или остановке сервера.
        """
        actor = actor_to_user(request.actor)
        logger.info("TrackDelivery(%s) — подписка %s", request.delivery_id, context.peer())
        last = None
        while context.is_active():
            # Права проверяются на каждом шаге: доступ могли отозвать.
            delivery = self._poll(context, request.delivery_id, actor)
            if (delivery.status, delivery.courier_id) != last:
                last = (delivery.status, delivery.courier_id)
                logger.info("TrackDelivery(%s) → %s", delivery.id, delivery.status)
                yield delivery_pb2.DeliveryStatus(
                    delivery_id=delivery.id,
                    status=delivery.status,
                    courier_id=delivery.courier_id,
                    changed_at=now_iso(),
                )
            if delivery.status in FINAL_STATUSES:
                return
            if self.stopping.wait(self.poll_interval):
                context.abort(grpc.StatusCode.UNAVAILABLE, "Сервис доставки перезапускается")

    def _poll(self, context, delivery_id: int, actor: User) -> Delivery:
        # Опрос без записи в лог на каждом шаге: в логе только изменения.
        try:
            with self.service_scope() as service:
                return service.get_delivery(delivery_id, actor)
        except DomainError as e:
            logger.info("TrackDelivery(%s) → %s: %s", delivery_id, status_code(e).name, e.message)
            context.abort(status_code(e), e.message)

    # --- bidirectional streaming ----------------------------------------------------

    def ChatWithCourier(self, request_iterator, context) -> Iterator[delivery_pb2.ChatMessage]:
        metadata = dict(context.invocation_metadata())
        try:
            actor = User(id=int(metadata["x-user-id"]), email="", role=metadata["x-user-role"])
            delivery_id = int(metadata["x-delivery-id"])
        except (KeyError, ValueError):
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "Нужны метаданные x-user-id, x-user-role, x-delivery-id",
            )
        # Писать в чат могут те же, кто видит доставку: курьер, автор заказа, админ.
        self._run(context, "ChatWithCourier.join", lambda s: s.get_delivery(delivery_id, actor))

        def system(text: str) -> delivery_pb2.ChatMessage:
            return delivery_pb2.ChatMessage(
                delivery_id=delivery_id, sender_role="system", text=text, sent_at=now_iso()
            )

        who = f"{actor.role} #{actor.id}"
        inbox, history, others = self.chat.join(delivery_id, actor)
        logger.info("Чат доставки %s: подключился %s", delivery_id, who)
        self.chat.publish(delivery_id, system(f"{who} подключился к чату"), sender=inbox)

        def receive() -> None:
            """Входящий поток клиента читается параллельно с отправкой ему сообщений."""
            try:
                for message in request_iterator:
                    text = message.text.strip()[:MAX_MESSAGE_LENGTH]
                    if not text:
                        continue
                    # Отправителя берём из метаданных, а не из сообщения: подделать нельзя.
                    self.chat.publish(delivery_id, delivery_pb2.ChatMessage(
                        delivery_id=delivery_id, sender_id=actor.id, sender_role=actor.role,
                        text=text, sent_at=now_iso(),
                    ), sender=inbox)
            except grpc.RpcError:
                pass  # клиент отключился
            finally:
                inbox.put(None)

        threading.Thread(target=receive, daemon=True).start()
        try:
            online = ", ".join(f"{u.role} #{u.id}" for u in others) or "больше никого"
            yield system(f"Чат доставки № {delivery_id}. Сейчас в чате: {online}")
            yield from history
            while context.is_active() and not self.stopping.is_set():
                try:
                    message = inbox.get(timeout=0.5)
                except queue.Empty:
                    continue
                if message is None:
                    break
                yield message
        finally:
            self.chat.leave(delivery_id, inbox)
            self.chat.publish(delivery_id, system(f"{who} вышел из чата"), sender=None)
            logger.info("Чат доставки %s: отключился %s", delivery_id, who)


def create_server(servicer: DeliveryServicer, address: str, max_workers: int = 32) -> tuple[grpc.Server, int]:
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=max_workers))
    delivery_pb2_grpc.add_DeliveryServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port(address)
    return server, port


@contextmanager
def sql_service_scope() -> Iterator[DeliveryService]:
    """Новая сессия БД на каждый вызов — как get_db() у FastAPI."""
    from app.database import SessionLocal
    from app.modules.delivery.repository import SqlAlchemyDeliveryRepository

    with SessionLocal() as db:
        yield DeliveryService(SqlAlchemyDeliveryRepository(db))


def serve() -> None:
    configure_delivery_logging()
    from app.database import engine

    engine.echo = False  # в логе — вызовы gRPC, а не SQL
    servicer = DeliveryServicer(sql_service_scope, settings.DELIVERY_TRACK_POLL_SECONDS)
    server, port = create_server(servicer, f"[::]:{settings.DELIVERY_GRPC_PORT}")
    server.start()
    logger.info("Delivery gRPC Server running on port %s", port)

    def shutdown(signum, frame):
        logger.info("Остановка: новые вызовы не принимаются, текущие завершаются (до 5 с)")
        servicer.stopping.set()
        server.stop(grace=5)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
