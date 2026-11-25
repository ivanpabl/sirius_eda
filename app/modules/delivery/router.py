"""
Транспортный слой модуля delivery (круг 4 — Frameworks & Drivers).

Роутер зависит от порта DeliveryGateway: сценарий выполняет микросервис
доставки по gRPC или локальный DeliveryService — роутеру всё равно.
Если микросервис недоступен, клиент возбуждает ServiceUnavailableError → 503.
"""
from fastapi import APIRouter, Depends

from app.api.errors import to_http_exception
from app.container import get_delivery_service
from app.core.dependencies import get_current_user, require_role
from app.core.entities import Role, User
from app.core.exceptions import DomainError
from app.modules.delivery.gateway import DeliveryGateway
from app.schemas import DeliveryAssign, DeliveryResponse

router = APIRouter()


@router.post("/assign")
def assign_courier(
    payload: DeliveryAssign,
    current_user: User = Depends(require_role(Role.COURIER, Role.ADMIN)),
    service: DeliveryGateway = Depends(get_delivery_service),
):
    try:
        delivery_id = service.assign_courier(
            order_id=payload.order_id,
            courier_id=payload.courier_id,
            current_user=current_user,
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
