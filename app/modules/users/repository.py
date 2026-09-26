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
    def add(self, email: str, phone: str | None) -> User:
        """Создание пользователя с нулевым балансом (с фиксацией)."""

    @abstractmethod
    def update_balance(self, user_id: int, new_balance: float) -> User:
        """Сохранение нового баланса (с фиксацией). Возвращает пользователя."""


class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: int) -> User | None:
        row = self.db.query(models.User).filter(models.User.id == user_id).first()
        return user_to_entity(row) if row else None

    def get_by_email(self, email: str) -> User | None:
        row = self.db.query(models.User).filter(models.User.email == email).first()
        return user_to_entity(row) if row else None

    def add(self, email: str, phone: str | None) -> User:
        row = models.User(email=email, phone=phone, balance=0.0, is_blocked=False)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return user_to_entity(row)

    def update_balance(self, user_id: int, new_balance: float) -> User:
        row = self.db.get(models.User, user_id)
        row.balance = new_balance
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return user_to_entity(row)


class InMemoryUserRepository(UserRepository):
    def __init__(self, storage: InMemoryStorage):
        self.storage = storage

    def get_by_id(self, user_id: int) -> User | None:
        return self.storage.copy(self.storage.users.get(user_id))

    def get_by_email(self, email: str) -> User | None:
        found = next((u for u in self.storage.users.values() if u.email == email), None)
        return self.storage.copy(found)

    def add(self, email: str, phone: str | None) -> User:
        user_id = self.storage.next_id("users")
        user = User(id=user_id, email=email, phone=phone, balance=0.0, is_blocked=False)
        self.storage.users[user_id] = user
        return self.storage.copy(user)

    def update_balance(self, user_id: int, new_balance: float) -> User:
        self.storage.users[user_id].balance = new_balance
        return self.storage.copy(self.storage.users[user_id])
