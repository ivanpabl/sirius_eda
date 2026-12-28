"""
Транспортный слой модуля orders (круг 4 — Frameworks & Drivers).

Роутер принимает HTTP-запрос, выполняет техническую валидацию,
проверяет аутентификацию и роль (RBAC), делегирует сценарий сервису
и транслирует доменные исключения в HTTP-статусы.
Проверка прав на конкретный заказ (IDOR) — в сервисе.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
import structlog

from app.api.errors import to_http_exception
from app.container import get_order_service
from app.core.dependencies import get_current_user, require_role
from app.core.entities import Role, User
from app.core.exceptions import DomainError
from app.modules.orders.service import OrderService
from app.schemas import OrderCreate, OrderResponse

router = APIRouter()
kitchen_router = APIRouter()


@router.post("/create")
def create_order(
    payload: OrderCreate,
    request: Request,
    # Заказы оформляют студенты; повар и курьер — нет.
    current_user: User = Depends(require_role(Role.STUDENT)),
    service: OrderService = Depends(get_order_service),
):
    # Техническая валидация уровня транспортного протокола.
    if payload.quantity <= 0:
        raise HTTPException(
            status_code=400,
            detail="Количество должно быть больше нуля",
        )

    try:
        order_id = service.create_order(
            # user_id — из подписанного JWT, а не из тела запроса.
            user_id=current_user.id,
            item_id=payload.item_id,
            quantity=payload.quantity,
        )
    except DomainError as e:
        raise to_http_exception(e)

    structlog.get_logger(__name__).info(
        "order_created",
        order_id=order_id,
        user_id=current_user.id,
        correlation_id=getattr(request.state, "correlation_id", "-"),
    )
    return {"status": "success", "order_id": order_id}


@router.get("/my", response_model=list[OrderResponse])
def my_orders(
    current_user: User = Depends(get_current_user),
    service: OrderService = Depends(get_order_service),
):
    """Заказы текущего пользователя."""
    return service.list_my_orders(current_user)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    service: OrderService = Depends(get_order_service),
):
    try:
        return service.get_order(order_id, current_user)
    except DomainError as e:
        raise to_http_exception(e)


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    service: OrderService = Depends(get_order_service),
):
    # OrderNotFoundError → 404, AccessDeniedError → 403,
    # OrderCannotBeCancelledError → 400 (app/api/errors.py).
    try:
        service.cancel_order(order_id, current_user)
    except DomainError as e:
        raise to_http_exception(e)
    return {"status": "success"}


@kitchen_router.get("/orders", response_model=list[OrderResponse])
def kitchen_orders(
    current_user: User = Depends(require_role(Role.COOK, Role.ADMIN)),
    service: OrderService = Depends(get_order_service),
):
    """Очередь кухни. Студент и курьер получат 403."""
    return service.get_kitchen_orders()


@kitchen_router.post("/orders/{order_id}/confirm", response_model=OrderResponse)
def confirm_order(
    order_id: int,
    request: Request,
    current_user: User = Depends(require_role(Role.COOK, Role.ADMIN)),
    service: OrderService = Depends(get_order_service),
):
    """Кухня подтверждает заказ (processing → paid): его можно передать курьеру."""
    try:
        return service.confirm_order(order_id, request.state.correlation_id)
    except DomainError as e:
        raise to_http_exception(e)
