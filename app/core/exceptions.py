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
    """Действие запрещено для данного субъекта (чужой объект, чужая роль, блокировка)."""


class BusinessRuleViolation(DomainError):
    """Нарушено бизнес-правило (недостаточно средств, дубликат и т.п.)."""


class AuthenticationError(DomainError):
    """Не удалось установить, кто делает запрос (→ 401)."""


class InvalidCredentialsError(AuthenticationError):
    """Неверный email или пароль."""

    def __init__(self, message: str = "Неверный email или пароль"):
        super().__init__(message)


class InvalidTokenError(AuthenticationError):
    """Токен повреждён, просрочен, отозван или не того типа."""

    def __init__(self, message: str = "Невалидный токен"):
        super().__init__(message)


class TokenReuseError(AuthenticationError):
    """Повторное использование отозванного refresh-токена: сессии сброшены."""

    def __init__(
        self,
        message: str = "Refresh-токен уже использован. Все сессии пользователя завершены",
    ):
        super().__init__(message)


class ServiceUnavailableError(DomainError):
    """
    Внешний сервис (например, микросервис доставки) недоступен или не ответил
    вовремя (→ 503). Повторить запрос позже — нормальная реакция клиента.
    """
