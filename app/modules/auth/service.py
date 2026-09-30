"""
Слой бизнес-логики модуля auth: вход, обновление токенов с ротацией, выход.
Импорты fastapi и sqlalchemy здесь запрещены.
"""
from datetime import datetime, timezone

from app.core.entities import User
from app.core.exceptions import (
    AccessDeniedError,
    InvalidCredentialsError,
    InvalidTokenError,
    TokenReuseError,
)
from app.core.jwt import TokenType, create_access_token, create_refresh_token, decode_token
from app.core.security import hash_token, verify_password
from app.modules.auth.repository import AuthRepository


class AuthService:
    """Аутентификация: «кто ты?»."""

    def __init__(self, repository: AuthRepository):
        self.repository = repository

    def login(self, email: str, password: str) -> dict:
        """Проверяет учётные данные и возвращает пару токенов."""
        user = self.repository.get_by_email(email)
        # Одинаковая ошибка для «нет такого email» и «неверный пароль»:
        # ответ не раскрывает, зарегистрирован ли email.
        if not verify_password(password, user.password_hash if user else None):
            raise InvalidCredentialsError()
        if user.is_blocked:
            raise AccessDeniedError("Пользователь заблокирован")
        return self._issue_tokens(user)

    def refresh(self, refresh_token: str) -> dict:
        """
        Refresh Token rotation: старый refresh-токен отзывается, выдаётся новая пара.
        Предъявление уже отозванного токена означает, что он утёк (им
        воспользовались дважды) — отзываются все refresh-токены пользователя.
        """
        user_id = decode_token(refresh_token, TokenType.REFRESH)

        stored = self.repository.get_refresh_token(hash_token(refresh_token))
        if stored is None or stored.user_id != user_id:
            raise InvalidTokenError()

        if stored.is_revoked:
            self._reset_sessions(user_id)

        if stored.expires_at <= datetime.now(timezone.utc):
            raise InvalidTokenError("Refresh-токен просрочен")

        user = self.repository.get_by_id(user_id)
        if user is None:
            raise InvalidTokenError()
        if user.is_blocked:
            raise AccessDeniedError("Пользователь заблокирован")

        if not self.repository.revoke_refresh_token(stored.id):
            # Токен отозвали параллельным запросом между проверкой и отзывом.
            self._reset_sessions(user_id)
        return self._issue_tokens(user)

    def logout(self, refresh_token: str) -> None:
        """Выход: отзыв предъявленного refresh-токена."""
        user_id = decode_token(refresh_token, TokenType.REFRESH)
        stored = self.repository.get_refresh_token(hash_token(refresh_token))
        if stored is None or stored.user_id != user_id:
            raise InvalidTokenError()
        self.repository.revoke_refresh_token(stored.id)
        self.repository.commit()

    def get_user_by_access_token(self, access_token: str) -> User:
        """Извлекает пользователя из access-токена (для get_current_user)."""
        user_id = decode_token(access_token, TokenType.ACCESS)
        user = self.repository.get_by_id(user_id)
        if user is None:
            raise InvalidTokenError("Пользователь не найден")
        if user.is_blocked:
            raise AccessDeniedError("Пользователь заблокирован")
        return user

    def _reset_sessions(self, user_id: int) -> None:
        self.repository.revoke_all_refresh_tokens(user_id)
        self.repository.commit()
        raise TokenReuseError()

    def _issue_tokens(self, user: User) -> dict:
        access_token = create_access_token(user.id)
        refresh_token, expires_at = create_refresh_token(user.id)
        # Сохраняем хеш refresh-токена в БД для возможности отзыва.
        self.repository.save_refresh_token(user.id, hash_token(refresh_token), expires_at)
        self.repository.commit()
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
        }
