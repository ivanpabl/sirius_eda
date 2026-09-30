"""Unit-тесты UserService без СУБД."""
import pytest

from app.core.entities import Role
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.core.security import verify_password
from app.modules.users.repository import InMemoryUserRepository
from app.modules.users.service import UserService


@pytest.fixture
def service(storage) -> UserService:
    return UserService(InMemoryUserRepository(storage))


def test_register_creates_student_with_hashed_password(service):
    user = service.register("student@sirius.ru", "password123", "+79990000000")
    assert user.id == 1
    assert user.balance == 0.0
    assert user.is_blocked is False
    assert user.role == Role.STUDENT
    assert user.password_hash != "password123"
    assert verify_password("password123", user.password_hash)
    assert "password123" not in repr(user)


def test_register_rejects_duplicate_email(service):
    service.register("student@sirius.ru", "password123")
    with pytest.raises(BusinessRuleViolation, match="уже зарегистрирован"):
        service.register("student@sirius.ru", "password123")


def test_create_user_rejects_unknown_role(service):
    with pytest.raises(BusinessRuleViolation, match="Неизвестная роль"):
        service.create_user("x@sirius.ru", "password123", "superuser")


def test_top_up_increases_balance(service, add_user):
    user = add_user(balance=100)
    assert service.top_up_balance(user.id, 250, current_user=user) == 350


def test_top_up_foreign_account_is_denied(service, add_user, storage):
    """IDOR проверяется в сервисе — без HTTP."""
    owner, attacker = add_user(balance=100), add_user()
    with pytest.raises(AccessDeniedError, match="чужой"):
        service.top_up_balance(owner.id, 250, current_user=attacker)
    assert storage.users[owner.id].balance == 100


def test_admin_can_top_up_any_account(service, add_user):
    owner, admin = add_user(balance=100), add_user(role=Role.ADMIN)
    assert service.top_up_balance(owner.id, 1, current_user=admin) == 101


def test_top_up_unknown_user(service, add_user):
    with pytest.raises(NotFoundError):
        service.top_up_balance(999, 100, current_user=add_user(role=Role.ADMIN))


def test_top_up_blocked_user(service, add_user):
    user = add_user(is_blocked=True)
    with pytest.raises(AccessDeniedError, match="заблокирован"):
        service.top_up_balance(user.id, 100, current_user=user)


def test_top_up_limit(service, add_user, storage):
    user = add_user(balance=0)
    assert service.top_up_balance(user.id, 50000, current_user=user) == 50000
    with pytest.raises(BusinessRuleViolation, match="50000"):
        service.top_up_balance(user.id, 50000.01, current_user=user)
    assert storage.users[user.id].balance == 50000


def test_admin_cannot_change_own_role(service, add_user):
    admin = add_user(role=Role.ADMIN)
    with pytest.raises(BusinessRuleViolation, match="собственную"):
        service.change_role(admin.id, Role.STUDENT, current_user=admin)


def test_set_password(service, add_user, storage):
    user = add_user(email="old@sirius.ru")
    service.set_password("old@sirius.ru", "new-password")
    assert verify_password("new-password", storage.users[user.id].password_hash)
