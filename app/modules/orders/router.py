"""
Транспортный слой модуля orders (круг 4 — Frameworks & Drivers).

Роутер принимает HTTP-запрос, выполняет техническую валидацию,
делегирует сценарий сервису и транслирует доменные исключения
в HTTP-статусы. Ни SQL, ни бизнес-правил здесь нет.
"""
from fastapi import APIRouter, Depends, HTTPException

from app.api.errors import to_http_exception
from app.container import get_order_service
from app.core.exceptions import DomainError
from app.modules.orders.service import OrderService
from app.schemas import OrderCreate

router = APIRouter()


@router.post("/create")
def create_order(
    payload: OrderCreate,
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
            user_id=payload.user_id,
            item_id=payload.item_id,
            quantity=payload.quantity,
        )
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "order_id": order_id}
