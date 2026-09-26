"""Unit-тесты UserService без СУБД."""
import pytest

from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.modules.users.repository import InMemoryUserRepository
from app.modules.users.service import UserService


@pytest.fixture
def service(storage) -> UserService:
    return UserService(InMemoryUserRepository(storage))


def test_register_creates_user_with_zero_balance(service):
    user = service.register("student@sirius.ru", "+79990000000")
    assert user.id == 1
    assert user.balance == 0.0
    assert user.is_blocked is False


def test_register_rejects_duplicate_email(service):
    service.register("student@sirius.ru", None)
    with pytest.raises(BusinessRuleViolation, match="уже зарегистрирован"):
        service.register("student@sirius.ru", None)


def test_top_up_increases_balance(service, add_user):
    user = add_user(balance=100)
    assert service.top_up_balance(user.id, 250) == 350


def test_top_up_unknown_user(service):
    with pytest.raises(NotFoundError):
        service.top_up_balance(1, 100)


def test_top_up_blocked_user(service, add_user):
    user = add_user(is_blocked=True)
    with pytest.raises(AccessDeniedError, match="заблокирован"):
        service.top_up_balance(user.id, 100)


def test_top_up_limit(service, add_user, storage):
    user = add_user(balance=0)
    assert service.top_up_balance(user.id, 50000) == 50000
    with pytest.raises(BusinessRuleViolation, match="50000"):
        service.top_up_balance(user.id, 50000.01)
    assert storage.users[user.id].balance == 50000
