"""
Трансляция доменных исключений в HTTP-ответы (транспортный слой).
"""
from fastapi import HTTPException

from app.core.exceptions import (
    AccessDeniedError,
    AuthenticationError,
    BusinessRuleViolation,
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
)

_STATUS_BY_ERROR: dict[type[DomainError], int] = {
    AuthenticationError: 401,
    NotFoundError: 404,
    AccessDeniedError: 403,
    BusinessRuleViolation: 400,
    ServiceUnavailableError: 503,
}


def to_http_exception(error: DomainError) -> HTTPException:
    """Преобразует доменное исключение в HTTPException с нужным статусом."""
    status_code = next(
        (code for cls, code in _STATUS_BY_ERROR.items() if isinstance(error, cls)),
        400,
    )
    # RFC 6750: ответ 401 для Bearer-схемы содержит WWW-Authenticate.
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return HTTPException(status_code=status_code, detail=error.message, headers=headers)
