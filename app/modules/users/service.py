"""
Слой бизнес-логики модуля users (круги 1–2 — Entities и Use Cases).
Импорты fastapi и sqlalchemy здесь запрещены.
"""
from app.core.entities import Role, User
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.core.security import hash_password
from app.modules.users.repository import UserRepository

# Бизнес-правило: максимальная сумма одного пополнения, руб.
MAX_TOP_UP_AMOUNT = 50000


class UserService:
    """Бизнес-правила регистрации пользователей, ролей и работы с балансом."""

    def __init__(self, repository: UserRepository):
        self.repository = repository

    def register(self, email: str, password: str, phone: str | None = None) -> User:
        """
        Самостоятельная регистрация. Роль всегда student: клиент не может
        выбрать себе роль (защита от mass assignment / эскалации привилегий).
        """
        return self.create_user(email, password, Role.STUDENT, phone)

    def create_user(
        self, email: str, password: str, role: str, phone: str | None = None
    ) -> User:
        """Создание пользователя с заданной ролью (CLI, администрирование)."""
        if role not in Role.ALL:
            raise BusinessRuleViolation(f"Неизвестная роль: {role}")
        if self.repository.get_by_email(email):
            raise BusinessRuleViolation("Пользователь с таким email уже зарегистрирован")
        return self.repository.add(
            email=email,
            phone=phone,
            password_hash=hash_password(password),
            role=role,
        )

    def set_password(self, email: str, password: str) -> User:
        """Установка пароля (CLI администратора; например, пользователям из лабораторной № 2)."""
        user = self.repository.get_by_email(email)
        if not user:
            raise NotFoundError("Пользователь не найден")
        return self.repository.update_password_hash(user.id, hash_password(password))

    def _get_owned_user(self, user_id: int, current_user: User) -> User:
        """
        Проверка прав на объект (защита от IDOR): пользователь работает
        только со своей учётной записью, администратор — с любой.
        """
        user = self.repository.get_by_id(user_id)
        if not user:
            raise NotFoundError("Пользователь не найден")
        if user.id != current_user.id and not current_user.is_admin:
            raise AccessDeniedError("Нет доступа к чужой учётной записи")
        return user

    def get_profile(self, user_id: int, current_user: User) -> User:
        return self._get_owned_user(user_id, current_user)

    def top_up_balance(self, user_id: int, amount: float, current_user: User) -> float:
        """Пополнение баланса. Возвращает новый баланс."""
        user = self._get_owned_user(user_id, current_user)

        if user.is_blocked:
            raise AccessDeniedError("Пользователь заблокирован. Пополнение невозможно")

        if amount > MAX_TOP_UP_AMOUNT:
            raise BusinessRuleViolation(
                f"Максимальная сумма пополнения — {MAX_TOP_UP_AMOUNT} рублей"
            )

        updated = self.repository.update_balance(user.id, user.balance + amount)
        return updated.balance

    def change_role(self, user_id: int, role: str, current_user: User) -> User:
        """Смена роли (только администратор — проверяется в роутере через RBAC)."""
        if role not in Role.ALL:
            raise BusinessRuleViolation(f"Неизвестная роль: {role}")
        user = self.repository.get_by_id(user_id)
        if not user:
            raise NotFoundError("Пользователь не найден")
        # Администратор не может разжаловать сам себя и оставить систему без админа.
        if user.id == current_user.id:
            raise BusinessRuleViolation("Нельзя изменить собственную роль")
        return self.repository.update_role(user.id, role)

    def set_blocked(self, user_id: int, is_blocked: bool, current_user: User) -> User:
        """Блокировка пользователя (только администратор)."""
        user = self.repository.get_by_id(user_id)
        if not user:
            raise NotFoundError("Пользователь не найден")
        if user.id == current_user.id:
            raise BusinessRuleViolation("Нельзя заблокировать самого себя")
        return self.repository.set_blocked(user.id, is_blocked)
