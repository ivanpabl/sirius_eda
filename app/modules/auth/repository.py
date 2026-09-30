"""
Инфраструктурный слой модуля auth (круг 3 — Interface Adapters).

AuthRepository — абстрактный интерфейс; реализации:
  * SqlAlchemyAuthRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryAuthRepository — хранение в памяти.
"""
from abc import ABC, abstractmethod
from datetime import datetime

from sqlalchemy.orm import Session

from app import models
from app.core.entities import RefreshToken, User
from app.infrastructure.mappers import refresh_token_to_entity, user_to_entity
from app.infrastructure.memory import InMemoryStorage


class AuthRepository(ABC):
    @abstractmethod
    def get_by_email(self, email: str) -> User | None:
        """Поиск пользователя по email."""

    @abstractmethod
    def get_by_id(self, user_id: int) -> User | None:
        """Поиск пользователя по идентификатору."""

    @abstractmethod
    def save_refresh_token(self, user_id: int, token_hash: str, expires_at: datetime) -> None:
        """Сохранение хеша refresh-токена (фиксируется в commit())."""

    @abstractmethod
    def get_refresh_token(self, token_hash: str) -> RefreshToken | None:
        """Поиск refresh-токена по хешу."""

    @abstractmethod
    def revoke_refresh_token(self, token_id: int) -> bool:
        """
        Отзыв одного refresh-токена (фиксируется в commit()).
        Возвращает False, если токен уже был отозван (атомарная проверка:
        два параллельных запроса с одним токеном не пройдут оба).
        """

    @abstractmethod
    def revoke_all_refresh_tokens(self, user_id: int) -> None:
        """Отзыв всех refresh-токенов пользователя (фиксируется в commit())."""

    @abstractmethod
    def commit(self) -> None:
        """Фиксация изменений одной транзакцией."""


class SqlAlchemyAuthRepository(AuthRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_email(self, email: str) -> User | None:
        row = self.db.query(models.User).filter(models.User.email == email).first()
        return user_to_entity(row) if row else None

    def get_by_id(self, user_id: int) -> User | None:
        row = self.db.get(models.User, user_id)
        return user_to_entity(row) if row else None

    def save_refresh_token(self, user_id: int, token_hash: str, expires_at: datetime) -> None:
        self.db.add(
            models.RefreshToken(
                user_id=user_id,
                token_hash=token_hash,
                expires_at=expires_at,
                is_revoked=False,
            )
        )

    def get_refresh_token(self, token_hash: str) -> RefreshToken | None:
        row = (
            self.db.query(models.RefreshToken)
            .filter(models.RefreshToken.token_hash == token_hash)
            .first()
        )
        return refresh_token_to_entity(row) if row else None

    def revoke_refresh_token(self, token_id: int) -> bool:
        updated = (
            self.db.query(models.RefreshToken)
            .filter(
                models.RefreshToken.id == token_id,
                models.RefreshToken.is_revoked.is_(False),
            )
            .update({"is_revoked": True})
        )
        return updated == 1

    def revoke_all_refresh_tokens(self, user_id: int) -> None:
        self.db.query(models.RefreshToken).filter(
            models.RefreshToken.user_id == user_id
        ).update({"is_revoked": True})

    def commit(self) -> None:
        self.db.commit()


class InMemoryAuthRepository(AuthRepository):
    def __init__(self, storage: InMemoryStorage):
        self.storage = storage

    def get_by_email(self, email: str) -> User | None:
        found = next((u for u in self.storage.users.values() if u.email == email), None)
        return self.storage.copy(found)

    def get_by_id(self, user_id: int) -> User | None:
        return self.storage.copy(self.storage.users.get(user_id))

    def save_refresh_token(self, user_id: int, token_hash: str, expires_at: datetime) -> None:
        token_id = self.storage.next_id("refresh_tokens")
        self.storage.refresh_tokens[token_id] = RefreshToken(
            id=token_id, user_id=user_id, token_hash=token_hash, expires_at=expires_at
        )

    def get_refresh_token(self, token_hash: str) -> RefreshToken | None:
        found = next(
            (t for t in self.storage.refresh_tokens.values() if t.token_hash == token_hash),
            None,
        )
        return self.storage.copy(found)

    def revoke_refresh_token(self, token_id: int) -> bool:
        token = self.storage.refresh_tokens[token_id]
        if token.is_revoked:
            return False
        token.is_revoked = True
        return True

    def revoke_all_refresh_tokens(self, user_id: int) -> None:
        for token in self.storage.refresh_tokens.values():
            if token.user_id == user_id:
                token.is_revoked = True

    def commit(self) -> None:
        pass
