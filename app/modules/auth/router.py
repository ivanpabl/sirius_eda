"""
Транспортный слой модуля auth (круг 4 — Frameworks & Drivers).
"""
from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm

from app.api.errors import to_http_exception
from app.container import get_auth_service
from app.core.config import settings
from app.core.exceptions import DomainError
from app.core.rate_limit import rate_limit
from app.modules.auth.service import AuthService
from app.schemas import LoginSchema, RefreshSchema, TokenPair

router = APIRouter()

# Оба эндпоинта входа делят одну квоту попыток (scope="login"),
# иначе лимит можно было бы удвоить, чередуя эндпоинты.
login_rate_limit = rate_limit(
    settings.LOGIN_RATE_LIMIT, settings.LOGIN_RATE_WINDOW, scope="login"
)


@router.post("/login", response_model=TokenPair, dependencies=[Depends(login_rate_limit)])
def login(payload: LoginSchema, service: AuthService = Depends(get_auth_service)):
    """Аутентификация пользователя (JSON) и выдача пары токенов."""
    try:
        return service.login(payload.email, payload.password)
    except DomainError as e:
        raise to_http_exception(e)


@router.post("/token", response_model=TokenPair, dependencies=[Depends(login_rate_limit)])
def login_form(
    form: OAuth2PasswordRequestForm = Depends(),
    service: AuthService = Depends(get_auth_service),
):
    """
    Тот же вход в формате OAuth2 password flow (form-data) — его вызывает
    кнопка Authorize в Swagger. В поле username вводится email.
    """
    try:
        return service.login(form.username, form.password)
    except DomainError as e:
        raise to_http_exception(e)


@router.post(
    "/refresh",
    response_model=TokenPair,
    dependencies=[Depends(rate_limit(10, 60, scope="refresh"))],
)
def refresh(payload: RefreshSchema, service: AuthService = Depends(get_auth_service)):
    """Обновление пары токенов с ротацией refresh-токена."""
    try:
        return service.refresh(payload.refresh_token)
    except DomainError as e:
        raise to_http_exception(e)


@router.post("/logout")
def logout(payload: RefreshSchema, service: AuthService = Depends(get_auth_service)):
    """Выход: refresh-токен отзывается."""
    try:
        service.logout(payload.refresh_token)
    except DomainError as e:
        raise to_http_exception(e)
    return {"status": "success"}
