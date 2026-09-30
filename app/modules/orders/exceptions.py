"""
Доменные исключения модуля orders.

Наследуются от общих доменных исключений, поэтому транслируются
в HTTP единым механизмом app/api/errors.py (404 / 403 / 400).
"""
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError

__all__ = ["AccessDeniedError", "OrderCannotBeCancelledError", "OrderNotFoundError"]


class OrderNotFoundError(NotFoundError):
    """Заказ не найден."""

    def __init__(self, message: str = "Заказ не найден"):
        super().__init__(message)


class OrderCannotBeCancelledError(BusinessRuleViolation):
    """Заказ уже нельзя отменить."""

    def __init__(self, message: str = "Отменить можно только заказ в статусе processing"):
        super().__init__(message)
