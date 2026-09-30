"""Unit-тесты AuthService без СУБД и HTTP."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.exceptions import (
    AccessDeniedError,
    InvalidCredentialsError,
    InvalidTokenError,
    TokenReuseError,
)
from app.core.security import hash_token
from app.modules.auth.repository import InMemoryAuthRepository
from app.modules.auth.service import AuthService


@pytest.fixture
def service(storage) -> AuthService:
    return AuthService(InMemoryAuthRepository(storage))


def test_login_returns_token_pair(service, add_user):
    user = add_user(email="a@sirius.ru")
    tokens = service.login("a@sirius.ru", "password123")
    assert tokens["token_type"] == "bearer"
    assert service.get_user_by_access_token(tokens["access_token"]).id == user.id


@pytest.mark.parametrize("email, password", [
    ("a@sirius.ru", "wrong-password"),
    ("nobody@sirius.ru", "password123"),
])
def test_login_invalid_credentials(service, add_user, email, password):
    add_user(email="a@sirius.ru")
    with pytest.raises(InvalidCredentialsError):
        service.login(email, password)


def test_legacy_user_without_password_cannot_login(service, add_user, storage):
    """Пользователи из лабораторной № 2 после миграции получают маркер "!"."""
    user = add_user(email="old@sirius.ru")
    storage.users[user.id].password_hash = "!"
    with pytest.raises(InvalidCredentialsError):
        service.login("old@sirius.ru", "!")


def test_blocked_user_cannot_login(service, add_user):
    add_user(email="a@sirius.ru", is_blocked=True)
    with pytest.raises(AccessDeniedError):
        service.login("a@sirius.ru", "password123")


def test_refresh_rotates_and_detects_reuse(service, add_user, storage):
    add_user(email="a@sirius.ru")
    first = service.login("a@sirius.ru", "password123")
    second = service.refresh(first["refresh_token"])

    with pytest.raises(TokenReuseError):
        service.refresh(first["refresh_token"])
    # Все refresh-токены пользователя отозваны, включая выданный последним.
    assert all(t.is_revoked for t in storage.refresh_tokens.values())
    with pytest.raises(TokenReuseError):
        service.refresh(second["refresh_token"])


def test_expired_refresh_token_in_db(service, add_user, storage):
    add_user(email="a@sirius.ru")
    tokens = service.login("a@sirius.ru", "password123")
    stored = next(t for t in storage.refresh_tokens.values()
                  if t.token_hash == hash_token(tokens["refresh_token"]))
    stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(InvalidTokenError, match="просрочен"):
        service.refresh(tokens["refresh_token"])


def test_unknown_refresh_token(service, add_user, storage):
    add_user(email="a@sirius.ru")
    tokens = service.login("a@sirius.ru", "password123")
    storage.refresh_tokens.clear()
    with pytest.raises(InvalidTokenError):
        service.refresh(tokens["refresh_token"])


def test_access_token_is_not_a_refresh_token(service, add_user):
    add_user(email="a@sirius.ru")
    tokens = service.login("a@sirius.ru", "password123")
    with pytest.raises(InvalidTokenError):
        service.refresh(tokens["access_token"])
    with pytest.raises(InvalidTokenError):
        service.get_user_by_access_token(tokens["refresh_token"])
