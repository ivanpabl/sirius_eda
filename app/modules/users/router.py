"""
Транспортный слой модуля users (круг 4 — Frameworks & Drivers).
"""
from fastapi import APIRouter, Depends, HTTPException

from app.api.errors import to_http_exception
from app.container import get_user_service
from app.core.exceptions import DomainError
from app.modules.users.service import UserService
from app.schemas import UserCreate

router = APIRouter()


@router.post("/register")
def register_user(
    payload: UserCreate,
    service: UserService = Depends(get_user_service),
):
    # Техническая валидация: формат email проверяет Pydantic (EmailStr),
    # длину телефона — роутер. Уникальность email — бизнес-правило сервиса.
    if payload.phone and len(payload.phone) < 10:
        raise HTTPException(
            status_code=400,
            detail="Некорректный формат номера телефона",
        )

    try:
        user = service.register(email=payload.email, phone=payload.phone)
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "user_id": user.id, "email": user.email}


@router.post("/{user_id}/topup")
def top_up_balance(
    user_id: int,
    amount: float,
    service: UserService = Depends(get_user_service),
):
    # Техническая проверка положительности суммы пополнения.
    if amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="Сумма пополнения должна быть положительной",
        )

    try:
        new_balance = service.top_up_balance(user_id=user_id, amount=amount)
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "new_balance": new_balance}
