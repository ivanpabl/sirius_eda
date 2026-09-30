"""
Инфраструктурный слой модуля users (круг 3 — Interface Adapters).

UserRepository — абстрактный интерфейс; реализации:
  * SqlAlchemyUserRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryUserRepository — хранение в памяти.
"""
from abc import ABC, abstractmethod

from sqlalchemy.orm import Session

from app import models
from app.core.entities import User
from app.infrastructure.mappers import user_to_entity
from app.infrastructure.memory import InMemoryStorage


class UserRepository(ABC):
    @abstractmethod
    def get_by_id(self, user_id: int) -> User | None:
        """Поиск пользователя по идентификатору."""

    @abstractmethod
    def get_by_email(self, email: str) -> User | None:
        """Поиск пользователя по email."""

    @abstractmethod
    def add(self, email: str, phone: str | None, password_hash: str, role: str) -> User:
        """Создание пользователя с нулевым балансом (с фиксацией)."""

    @abstractmethod
    def update_balance(self, user_id: int, new_balance: float) -> User:
        """Сохранение нового баланса (с фиксацией). Возвращает пользователя."""

    @abstractmethod
    def update_role(self, user_id: int, role: str) -> User:
        """Смена роли пользователя (с фиксацией)."""

    @abstractmethod
    def set_blocked(self, user_id: int, is_blocked: bool) -> User:
        """Блокировка / разблокировка пользователя (с фиксацией)."""

    @abstractmethod
    def update_password_hash(self, user_id: int, password_hash: str) -> User:
        """Сохранение нового хеша пароля (с фиксацией)."""


class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, db: Session):
        self.db = db

    def _role_id(self, role: str) -> int:
        return self.db.query(models.Role.id).filter(models.Role.name == role).scalar()

    def _commit(self, row: models.User) -> User:
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return user_to_entity(row)

    def get_by_id(self, user_id: int) -> User | None:
        row = self.db.query(models.User).filter(models.User.id == user_id).first()
        return user_to_entity(row) if row else None

    def get_by_email(self, email: str) -> User | None:
        row = self.db.query(models.User).filter(models.User.email == email).first()
        return user_to_entity(row) if row else None

    def add(self, email: str, phone: str | None, password_hash: str, role: str) -> User:
        row = models.User(
            email=email,
            phone=phone,
            balance=0.0,
            is_blocked=False,
            password_hash=password_hash,
            role_id=self._role_id(role),
        )
        return self._commit(row)

    def update_balance(self, user_id: int, new_balance: float) -> User:
        row = self.db.get(models.User, user_id)
        row.balance = new_balance
        return self._commit(row)

    def update_role(self, user_id: int, role: str) -> User:
        row = self.db.get(models.User, user_id)
        row.role_id = self._role_id(role)
        return self._commit(row)

    def set_blocked(self, user_id: int, is_blocked: bool) -> User:
        row = self.db.get(models.User, user_id)
        row.is_blocked = is_blocked
        return self._commit(row)

    def update_password_hash(self, user_id: int, password_hash: str) -> User:
        row = self.db.get(models.User, user_id)
        row.password_hash = password_hash
        return self._commit(row)


class InMemoryUserRepository(UserRepository):
    def __init__(self, storage: InMemoryStorage):
        self.storage = storage

    def get_by_id(self, user_id: int) -> User | None:
        return self.storage.copy(self.storage.users.get(user_id))

    def get_by_email(self, email: str) -> User | None:
        found = next((u for u in self.storage.users.values() if u.email == email), None)
        return self.storage.copy(found)

    def add(self, email: str, phone: str | None, password_hash: str, role: str) -> User:
        user_id = self.storage.next_id("users")
        user = User(
            id=user_id,
            email=email,
            phone=phone,
            balance=0.0,
            is_blocked=False,
            role=role,
            password_hash=password_hash,
        )
        self.storage.users[user_id] = user
        return self.storage.copy(user)

    def update_balance(self, user_id: int, new_balance: float) -> User:
        self.storage.users[user_id].balance = new_balance
        return self.storage.copy(self.storage.users[user_id])

    def update_role(self, user_id: int, role: str) -> User:
        self.storage.users[user_id].role = role
        return self.storage.copy(self.storage.users[user_id])

    def set_blocked(self, user_id: int, is_blocked: bool) -> User:
        self.storage.users[user_id].is_blocked = is_blocked
        return self.storage.copy(self.storage.users[user_id])

    def update_password_hash(self, user_id: int, password_hash: str) -> User:
        self.storage.users[user_id].password_hash = password_hash
        return self.storage.copy(self.storage.users[user_id])
