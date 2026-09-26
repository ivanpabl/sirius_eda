"""
Транспортный слой модуля delivery (круг 4 — Frameworks & Drivers).
"""
from fastapi import APIRouter, Depends

from app.api.errors import to_http_exception
from app.container import get_delivery_service
from app.core.exceptions import DomainError
from app.modules.delivery.service import DeliveryService
from app.schemas import DeliveryAssign

router = APIRouter()


@router.post("/assign")
def assign_courier(
    payload: DeliveryAssign,
    service: DeliveryService = Depends(get_delivery_service),
):
    try:
        delivery_id = service.assign_courier(
            order_id=payload.order_id,
            courier_id=payload.courier_id,
        )
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "delivery_id": delivery_id}


@router.patch("/{delivery_id}/complete")
def complete_delivery(
    delivery_id: int,
    service: DeliveryService = Depends(get_delivery_service),
):
    try:
        service.complete_delivery(delivery_id)
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success"}
