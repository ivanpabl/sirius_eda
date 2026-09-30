"""
FastAPI-зависимости безопасности (транспортный слой).

get_current_user — аутентификация: «кто ты?» (401).
require_role     — авторизация по роли, RBAC: «что тебе можно?» (403).
Проверка прав на конкретный объект (IDOR) — не здесь, а в service.py.
"""
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer

from app.api.errors import to_http_exception
from app.container import get_auth_service
from app.core.entities import User
from app.core.exceptions import AccessDeniedError, DomainError
from app.modules.auth.service import AuthService

# Схема извлечения токена из заголовка Authorization: Bearer <token>.
# tokenUrl — form-эндпоинт для кнопки Authorize в Swagger.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")


def get_current_user(
    token: str = Depends(oauth2_scheme),
    service: AuthService = Depends(get_auth_service),
) -> User:
    """
    Извлекает текущего пользователя из JWT.
    user_id берётся из подписанного сервером токена, а не из тела запроса.
    401 — токен невалиден, 403 — пользователь заблокирован.
    """
    try:
        return service.get_user_by_access_token(token)
    except DomainError as e:
        raise to_http_exception(e)


def require_role(*roles: str):
    """
    Dependency для проверки роли пользователя.
    Возбуждает HTTPException 403, если роль не входит в разрешённые.
    """

    def checker(current_user: User = Depends(get_current_user)) -> User:
        if not current_user.has_role(*roles):
            raise to_http_exception(AccessDeniedError("Недостаточно прав для этой операции"))
        return current_user

    return checker
