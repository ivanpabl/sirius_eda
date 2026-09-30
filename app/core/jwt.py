"""
Создание и проверка JWT.

Payload JWT лишь закодирован в Base64 и читается кем угодно, поэтому в нём
только sub (id пользователя), exp, type и jti — никаких персональных данных.
"""
import uuid
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from app.core.config import settings
from app.core.exceptions import InvalidTokenError

ALGORITHM = "HS256"


class TokenType:
    ACCESS = "access"
    REFRESH = "refresh"


def _create_token(user_id: int, token_type: str, lifetime: timedelta) -> tuple[str, datetime]:
    expires_at = datetime.now(timezone.utc) + lifetime
    payload = {
        "sub": str(user_id),
        "exp": expires_at,
        "type": token_type,
        # Уникальный id: два токена, выданные в одну секунду, не совпадут.
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM), expires_at


def create_access_token(user_id: int) -> str:
    """Создаёт короткоживущий access-токен (15 минут)."""
    token, _ = _create_token(
        user_id,
        TokenType.ACCESS,
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return token


def create_refresh_token(user_id: int) -> tuple[str, datetime]:
    """Создаёт долгоживущий refresh-токен (7 дней). Возвращает токен и срок действия."""
    return _create_token(
        user_id,
        TokenType.REFRESH,
        timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )


def decode_token(token: str, expected_type: str) -> int:
    """
    Проверяет подпись, срок действия и тип токена. Возвращает id пользователя.
    Возбуждает InvalidTokenError, если токен невалиден.
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != expected_type:
            raise InvalidTokenError("Неверный тип токена")
        return int(payload["sub"])
    except (JWTError, KeyError, ValueError, TypeError):
        raise InvalidTokenError("Невалидный или просроченный токен")
