"""
Транспортный слой модуля delivery (круг 4 — Frameworks & Drivers).

Роутер зависит от порта DeliveryGateway: сценарий выполняет микросервис
доставки по gRPC или локальный DeliveryService — роутеру всё равно.
Если микросервис недоступен, клиент возбуждает ServiceUnavailableError → 503.
"""
import asyncio
import logging
import time
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect

from app.api.errors import to_http_exception
from app.container import get_auth_service, get_delivery_service
from app.core.dependencies import get_current_user, require_role
from app.core.entities import Role, User
from app.core.exceptions import AccessDeniedError, DomainError
from app.core.redis import get_redis
from app.modules.auth.service import AuthService
from app.modules.delivery.realtime import (
    WS_AUTH_FAILURES,
    WS_CONNECTIONS,
    WS_HANDSHAKE_DURATION,
    WS_UPDATES,
    WS_ERRORS,
    allow_connection,
    subscribe_delivery,
)
from app.modules.delivery.gateway import DeliveryGateway
from app.schemas import DeliveryAssign, DeliveryResponse

logger = logging.getLogger("app.delivery.router")
router = APIRouter()
websocket_router = APIRouter()


def _websocket_token(websocket: WebSocket) -> str | None:
    authorization = websocket.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    values = parse_qs(websocket.scope.get("query_string", b"").decode())
    return values.get("access_token", [None])[0]


@websocket_router.websocket("/ws/orders/{order_id}")
async def track_order_websocket(
    websocket: WebSocket,
    order_id: int,
    auth_service: AuthService = Depends(get_auth_service),
    service: DeliveryGateway = Depends(get_delivery_service),
    redis_client=Depends(get_redis),
):
    started = time.perf_counter()
    token = _websocket_token(websocket)
    if not token:
        WS_AUTH_FAILURES.inc()
        await websocket.close(code=4401, reason="Требуется access token")
        return
    try:
        current_user = auth_service.get_user_by_access_token(token)
        delivery = service.get_delivery_for_order(order_id, current_user)
        allowed = await allow_connection(redis_client, current_user.id)
        if not allowed:
            await websocket.close(code=4429, reason="Слишком много подключений")
            return
    except DomainError as error:
        if isinstance(error, AccessDeniedError):
            WS_AUTH_FAILURES.inc()
        code = 4403 if isinstance(error, AccessDeniedError) else 4401
        await websocket.close(code=code, reason=error.message[:120])
        return
    except Exception:
        WS_ERRORS.labels("handshake").inc()
        logger.exception("delivery_ws_handshake_failed", extra={"order_id": order_id})
        await websocket.close(code=1013, reason="Сервис временно недоступен")
        return

    WS_HANDSHAKE_DURATION.observe(time.perf_counter() - started)
    await websocket.accept()
    WS_CONNECTIONS.inc()
    logger.info("delivery_ws_connected", extra={"delivery_id": delivery.id, "user_id": current_user.id})
    try:
        await websocket.send_json({
            "delivery_id": delivery.id,
            "status": delivery.status,
            "courier_id": delivery.courier_id,
        })
        async for update in subscribe_delivery(delivery.id):
            await websocket.send_json(update)
            WS_UPDATES.inc()
            if update.get("status") in {"completed", "cancelled"}:
                break
    except WebSocketDisconnect:
        pass
    except asyncio.CancelledError:
        raise
    except Exception:
        WS_ERRORS.labels("stream").inc()
        logger.exception("delivery_ws_stream_failed", extra={"delivery_id": delivery.id})
        try:
            await websocket.close(code=1011, reason="Ошибка отслеживания")
        except RuntimeError:
            pass
    finally:
        WS_CONNECTIONS.dec()
        logger.info("delivery_ws_disconnected", extra={"delivery_id": delivery.id, "user_id": current_user.id})


@router.post("/assign")
def assign_courier(
    payload: DeliveryAssign,
    request: Request,
    current_user: User = Depends(require_role(Role.COURIER, Role.ADMIN)),
    service: DeliveryGateway = Depends(get_delivery_service),
):
    try:
        delivery_id = service.assign_courier(
            order_id=payload.order_id,
            courier_id=payload.courier_id,
            current_user=current_user,
            correlation_id=request.state.correlation_id,
        )
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "delivery_id": delivery_id}


@router.get("/my", response_model=list[DeliveryResponse])
def my_deliveries(
    current_user: User = Depends(require_role(Role.COURIER)),
    service: DeliveryGateway = Depends(get_delivery_service),
):
    """Курьер видит только свои доставки."""
    try:
        return service.list_courier_deliveries(current_user)
    except DomainError as e:
        raise to_http_exception(e)


@router.get("/{delivery_id}", response_model=DeliveryResponse)
def get_delivery(
    delivery_id: int,
    current_user: User = Depends(get_current_user),
    service: DeliveryGateway = Depends(get_delivery_service),
):
    try:
        return service.get_delivery(delivery_id, current_user)
    except DomainError as e:
        raise to_http_exception(e)


@router.patch("/{delivery_id}/complete")
def complete_delivery(
    delivery_id: int,
    current_user: User = Depends(require_role(Role.COURIER, Role.ADMIN)),
    service: DeliveryGateway = Depends(get_delivery_service),
):
    try:
        service.complete_delivery(delivery_id, current_user)
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success"}
