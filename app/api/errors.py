"""
Трансляция доменных исключений в HTTP-ответы (транспортный слой).
"""
from fastapi import HTTPException

from app.core.exceptions import (
    AccessDeniedError,
    BusinessRuleViolation,
    DomainError,
    NotFoundError,
)

_STATUS_BY_ERROR: dict[type[DomainError], int] = {
    NotFoundError: 404,
    AccessDeniedError: 403,
    BusinessRuleViolation: 400,
}


def to_http_exception(error: DomainError) -> HTTPException:
    """Преобразует доменное исключение в HTTPException с нужным статусом."""
    status_code = next(
        (code for cls, code in _STATUS_BY_ERROR.items() if isinstance(error, cls)),
        400,
    )
    return HTTPException(status_code=status_code, detail=error.message)
