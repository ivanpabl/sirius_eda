"""
Хеширование паролей (bcrypt) и хеширование refresh-токенов (SHA-256).
"""
import hashlib

from passlib.context import CryptContext

# Контекст для хеширования. bcrypt — адаптивный алгоритм с солью.
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Хеш случайного пароля: сверяем с ним, когда пользователь не найден,
# чтобы время ответа не выдавало, существует ли email (защита от перебора
# учётных записей по времени ответа).
_DUMMY_HASH = pwd_context.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    """Возвращает bcrypt-хеш пароля."""
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str | None) -> bool:
    """Проверяет соответствие пароля хешу. Некорректный хеш — это «не совпал»."""
    if not hashed:
        pwd_context.verify(plain, _DUMMY_HASH)
        return False
    try:
        return pwd_context.verify(plain, hashed)
    except ValueError:
        return False


def hash_token(token: str) -> str:
    """
    SHA-256 от refresh-токена. В БД хранится только он — на случай утечки БД.
    bcrypt здесь не нужен: токен и так содержит 128+ бит энтропии,
    а детерминированный хеш позволяет искать токен индексом.
    """
    return hashlib.sha256(token.encode()).hexdigest()
