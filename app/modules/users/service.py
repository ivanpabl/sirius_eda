"""
Слой бизнес-логики модуля users (круги 1–2 — Entities и Use Cases).
Импорты fastapi и sqlalchemy здесь запрещены.
"""
from app.core.entities import User
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.modules.users.repository import UserRepository

# Бизнес-правило: максимальная сумма одного пополнения, руб.
MAX_TOP_UP_AMOUNT = 50000


class UserService:
    """Бизнес-правила регистрации пользователей и работы с балансом."""

    def __init__(self, repository: UserRepository):
        self.repository = repository

    def register(self, email: str, phone: str | None) -> User:
        """Регистрация нового пользователя. Email должен быть уникальным."""
        if self.repository.get_by_email(email):
            raise BusinessRuleViolation("Пользователь с таким email уже зарегистрирован")
        return self.repository.add(email=email, phone=phone)

    def top_up_balance(self, user_id: int, amount: float) -> float:
        """Пополнение баланса. Возвращает новый баланс."""
        user = self.repository.get_by_id(user_id)
        if not user:
            raise NotFoundError("Пользователь не найден")

        if user.is_blocked:
            raise AccessDeniedError("Пользователь заблокирован. Пополнение невозможно")

        if amount > MAX_TOP_UP_AMOUNT:
            raise BusinessRuleViolation(
                f"Максимальная сумма пополнения — {MAX_TOP_UP_AMOUNT} рублей"
            )

        updated = self.repository.update_balance(user.id, user.balance + amount)
        return updated.balance
