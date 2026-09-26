"""
Доменные исключения.

Слой бизнес-логики сообщает о нарушении правил предметной области
через эти классы и ничего не знает об HTTP-статусах. Трансляция
в HTTP выполняется транспортным слоем (app/api/errors.py).

DomainError наследуется от ValueError, поэтому код, ожидающий
ValueError (как в методичке), продолжает работать.
"""


class DomainError(ValueError):
    """Базовое исключение предметной области."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    """Запрошенный объект предметной области не существует."""


class AccessDeniedError(DomainError):
    """Действие запрещено для данного субъекта (например, он заблокирован)."""


class BusinessRuleViolation(DomainError):
    """Нарушено бизнес-правило (недостаточно средств, дубликат и т.п.)."""
