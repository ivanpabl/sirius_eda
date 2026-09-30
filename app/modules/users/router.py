"""
Транспортный слой модуля users (круг 4 — Frameworks & Drivers).
"""
from fastapi import APIRouter, Depends, HTTPException

from app.api.errors import to_http_exception
from app.container import get_user_service
from app.core.dependencies import get_current_user, require_role
from app.core.entities import Role, User
from app.core.exceptions import DomainError
from app.core.rate_limit import rate_limit
from app.modules.users.service import UserService
from app.schemas import BlockUpdate, RoleUpdate, UserCreate, UserResponse

router = APIRouter()


@router.post("/register", dependencies=[Depends(rate_limit(5, 60, scope="register"))])
def register_user(
    payload: UserCreate,
    service: UserService = Depends(get_user_service),
):
    # Техническая валидация: формат email и длину пароля проверяет Pydantic,
    # длину телефона — роутер. Уникальность email — бизнес-правило сервиса.
    if payload.phone and len(payload.phone) < 10:
        raise HTTPException(
            status_code=400,
            detail="Некорректный формат номера телефона",
        )

    try:
        user = service.register(
            email=payload.email, password=payload.password, phone=payload.phone
        )
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "user_id": user.id, "email": user.email}


@router.get("/me", response_model=UserResponse)
def read_me(current_user: User = Depends(get_current_user)):
    """Профиль текущего пользователя (по JWT)."""
    return current_user


@router.get("/{user_id}", response_model=UserResponse)
def read_user(
    user_id: int,
    current_user: User = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
):
    """Профиль: свой — любому, чужой — только администратору."""
    try:
        return service.get_profile(user_id, current_user)
    except DomainError as e:
        raise to_http_exception(e)


@router.post("/{user_id}/topup")
def top_up_balance(
    user_id: int,
    amount: float,
    current_user: User = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
):
    # Техническая проверка положительности суммы пополнения.
    if amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="Сумма пополнения должна быть положительной",
        )

    try:
        new_balance = service.top_up_balance(
            user_id=user_id, amount=amount, current_user=current_user
        )
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "new_balance": new_balance}


@router.patch("/{user_id}/role", response_model=UserResponse)
def change_role(
    user_id: int,
    payload: RoleUpdate,
    current_user: User = Depends(require_role(Role.ADMIN)),
    service: UserService = Depends(get_user_service),
):
    """Смена роли пользователя (только admin)."""
    try:
        return service.change_role(user_id, payload.role, current_user)
    except DomainError as e:
        raise to_http_exception(e)


@router.patch("/{user_id}/block", response_model=UserResponse)
def set_blocked(
    user_id: int,
    payload: BlockUpdate,
    current_user: User = Depends(require_role(Role.ADMIN)),
    service: UserService = Depends(get_user_service),
):
    """Блокировка / разблокировка пользователя (только admin)."""
    try:
        return service.set_blocked(user_id, payload.is_blocked, current_user)
    except DomainError as e:
        raise to_http_exception(e)
