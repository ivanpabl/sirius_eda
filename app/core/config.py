"""
Настройки приложения, загружаемые из переменных окружения и файла .env.

Secure by Default: SECRET_KEY и DATABASE_URL не имеют значений по умолчанию —
без них приложение не запустится. DEBUG по умолчанию выключен, CORS по
умолчанию не разрешает ни одного чужого домена.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки приложения, загружаемые из .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    SECRET_KEY: str
    DATABASE_URL: str
    REDIS_URL: str = "redis://localhost:6379"
    DEBUG: bool = False
    ALLOWED_ORIGINS: list[str] = []

    # postgres — SQLAlchemy-репозитории, memory — in-memory (без СУБД).
    REPOSITORY_BACKEND: str = "postgres"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Лимиты частоты запросов: попыток за окно в секундах.
    LOGIN_RATE_LIMIT: int = 5
    LOGIN_RATE_WINDOW: int = 60

    # Кеширование меню (Cache-Aside на Redis), TTL в секундах.
    # CACHE_ENABLED=False — аварийный выключатель (и замер baseline).
    CACHE_ENABLED: bool = True
    MENU_CACHE_TTL: int = 300
    CATEGORY_CACHE_TTL: int = 600


settings = Settings()
