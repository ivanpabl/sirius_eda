"""
gRPC-клиент микросервиса доставки (круг 3 — Interface Adapters).

Адаптер между портом DeliveryGateway и сетью, такой же, как репозиторий
между сервисом и БД: роутер получает доменные сущности и доменные
исключения и не знает, что за ними стоит сетевой вызов.

Сетевые ошибки:
  * UNAVAILABLE (сервис не запущен, обрыв соединения) и DEADLINE_EXCEEDED
    (не ответил за DELIVERY_GRPC_TIMEOUT) → ServiceUnavailableError → HTTP 503;
  * чтения (GetDelivery, ListCourierDeliveries) при UNAVAILABLE повторяются
    самим gRPC-каналом: 3 попытки с паузой 0,1 → 0,2 с. Изменяющие вызовы не
    повторяются — повтор AssignCourier после обрыва мог бы создать вторую доставку;
  * ошибки бизнес-правил сервер передаёт кодами NOT_FOUND / PERMISSION_DENIED /
    FAILED_PRECONDITION — клиент превращает их обратно в доменные исключения.
"""
import json
import threading
from collections.abc import Iterable, Iterator
from functools import lru_cache

import grpc

import delivery_pb2
import delivery_pb2_grpc
from app.core.config import settings
from app.core.entities import Delivery, User
from app.core.exceptions import (
    AccessDeniedError,
    BusinessRuleViolation,
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.modules.delivery.gateway import DeliveryGateway

_RETRY_READS = {
    "methodConfig": [{
        "name": [
            {"service": "delivery.DeliveryService", "method": "GetDelivery"},
            {"service": "delivery.DeliveryService", "method": "ListCourierDeliveries"},
        ],
        "retryPolicy": {
            "maxAttempts": 3,
            "initialBackoff": "0.1s",
            "maxBackoff": "0.5s",
            "backoffMultiplier": 2,
            "retryableStatusCodes": ["UNAVAILABLE"],
        },
    }],
}

_ERROR_BY_CODE: dict[grpc.StatusCode, type[DomainError]] = {
    grpc.StatusCode.NOT_FOUND: NotFoundError,
    grpc.StatusCode.PERMISSION_DENIED: AccessDeniedError,
    grpc.StatusCode.FAILED_PRECONDITION: BusinessRuleViolation,
    grpc.StatusCode.INVALID_ARGUMENT: BusinessRuleViolation,
}


def create_channel(address: str) -> grpc.Channel:
    """insecure_channel — для локальной разработки; в продакшене secure_channel с TLS."""
    return grpc.insecure_channel(
        address,
        options=[
            ("grpc.enable_retries", 1),
            ("grpc.service_config", json.dumps(_RETRY_READS)),
            # Если сервис упал, переподключаться быстро, а не через минуты.
            ("grpc.initial_reconnect_backoff_ms", 200),
            ("grpc.max_reconnect_backoff_ms", 2000),
        ],
    )


@lru_cache
def get_delivery_channel() -> grpc.Channel:
    """
    Один канал на процесс: канал — это пул HTTP/2-соединений, он потокобезопасен,
    а создавать его на каждый запрос дорого (TCP + handshake).
    """
    return create_channel(settings.DELIVERY_GRPC_ADDRESS)


def to_domain_error(error: grpc.RpcError) -> DomainError:
    code = error.code()
    if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        reason = "не ответил вовремя" if code == grpc.StatusCode.DEADLINE_EXCEEDED else "недоступен"
        return ServiceUnavailableError(f"Сервис доставки {reason}, повторите позже")
    error_class = _ERROR_BY_CODE.get(code)
    if error_class is None:
        return ServiceUnavailableError(f"Ошибка сервиса доставки: {code.name}")
    return error_class(error.details())


def _actor(user: User) -> delivery_pb2.Actor:
    return delivery_pb2.Actor(id=user.id, role=user.role)


def _to_entity(info: delivery_pb2.DeliveryInfo) -> Delivery:
    return Delivery(
        id=info.id,
        order_id=info.order_id,
        courier_id=info.courier_id if info.HasField("courier_id") else None,
        status=info.status,
    )


class DeliveryGrpcClient(DeliveryGateway):
    def __init__(self, channel: grpc.Channel, timeout: float | None = None):
        self.stub = delivery_pb2_grpc.DeliveryServiceStub(channel)
        # Дедлайн на каждый вызов: без него при зависшем сервисе запрос
        # монолита ждал бы бесконечно и держал поток.
        self.timeout = timeout if timeout is not None else settings.DELIVERY_GRPC_TIMEOUT

    def _call(self, method, request, metadata=()):
        try:
            return method(request, timeout=self.timeout, metadata=metadata)
        except grpc.RpcError as e:
            raise to_domain_error(e) from None

    # --- unary: реализация порта DeliveryGateway ------------------------------

    def assign_courier(
        self, order_id: int, courier_id: int | None, current_user: User,
        correlation_id: str | None = None,
    ) -> int:
        request = delivery_pb2.AssignCourierRequest(
            actor=_actor(current_user), order_id=order_id, courier_id=courier_id
        )
        metadata = (("x-correlation-id", correlation_id),) if correlation_id else ()
        try:
            return self.stub.AssignCourier(
                request, timeout=self.timeout, metadata=metadata
            ).delivery_id
        except grpc.RpcError as error:
            raise to_domain_error(error) from None

    def get_delivery_for_order(self, order_id: int, current_user: User) -> Delivery:
        request = delivery_pb2.GetDeliveryForOrderRequest(
            actor=_actor(current_user), order_id=order_id
        )
        return _to_entity(self._call(self.stub.GetDeliveryForOrder, request))

    def get_delivery(self, delivery_id: int, current_user: User) -> Delivery:
        request = delivery_pb2.GetDeliveryRequest(actor=_actor(current_user), delivery_id=delivery_id)
        return _to_entity(self._call(self.stub.GetDelivery, request))

    def list_courier_deliveries(self, current_user: User) -> list[Delivery]:
        request = delivery_pb2.ListCourierDeliveriesRequest(actor=_actor(current_user))
        response = self._call(self.stub.ListCourierDeliveries, request)
        return [_to_entity(info) for info in response.deliveries]

    def complete_delivery(self, delivery_id: int, current_user: User) -> None:
        request = delivery_pb2.CompleteDeliveryRequest(actor=_actor(current_user), delivery_id=delivery_id)
        self._call(self.stub.CompleteDelivery, request)

    # --- streaming --------------------------------------------------------------

    def track_delivery(self, delivery_id: int, current_user: User) -> Iterator[dict]:
        """
        Server streaming: статусы доставки по мере изменения. Без дедлайна —
        поток живёт, пока доставка не завершится или клиент не прервёт его.
        """
        request = delivery_pb2.TrackDeliveryRequest(actor=_actor(current_user), delivery_id=delivery_id)
        stream = self.stub.TrackDelivery(request)
        try:
            for update in stream:
                yield {
                    "delivery_id": update.delivery_id,
                    "status": update.status,
                    "courier_id": update.courier_id if update.HasField("courier_id") else None,
                    "changed_at": update.changed_at,
                }
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.CANCELLED:
                return
            raise to_domain_error(e) from None
        finally:
            stream.cancel()

    def chat(self, delivery_id: int, current_user: User, outgoing: Iterable[str]) -> "ChatSession":
        """
        Bidirectional streaming: outgoing — тексты, которые отправляет пользователь
        (читаются в отдельном потоке gRPC), результат — входящие сообщения.
        """
        def requests():
            for text in outgoing:
                yield delivery_pb2.ChatMessage(text=text)

        metadata = (
            ("x-user-id", str(current_user.id)),
            ("x-user-role", current_user.role),
            ("x-delivery-id", str(delivery_id)),
        )
        return ChatSession(self.stub.ChatWithCourier(requests(), metadata=metadata))


class ChatSession:
    """Входящие сообщения чата; close() завершает разговор."""

    def __init__(self, call):
        self._call = call
        self._closed = threading.Event()

    def __iter__(self) -> Iterator[dict]:
        try:
            for message in self._call:
                yield {
                    "sender_id": message.sender_id,
                    "sender_role": message.sender_role,
                    "text": message.text,
                    "sent_at": message.sent_at,
                }
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.CANCELLED and self._closed.is_set():
                return
            raise to_domain_error(e) from None

    def close(self) -> None:
        self._closed.set()
        self._call.cancel()
