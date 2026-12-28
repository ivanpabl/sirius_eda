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
    RABBITMQ_URL: str = "amqp://sirius:sirius@localhost:5672/"
    RABBITMQ_MANAGEMENT_URL: str = "http://127.0.0.1:15672"
    RABBITMQ_MANAGEMENT_USER: str | None = None
    RABBITMQ_MANAGEMENT_PASSWORD: str | None = None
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

    # Фоновые задачи (Celery, брокер — тот же Redis).
    # BACKGROUND_TASKS_ENABLED=False — чек и уведомления выполняются прямо
    # в запросе (замер baseline и аварийный режим без воркеров).
    BACKGROUND_TASKS_ENABLED: bool = True
    # Имитация внешних сервисов: длительность операций в секундах.
    RECEIPT_PDF_SECONDS: float = 2.0
    EMAIL_SECONDS: float = 1.0
    SMS_SECONDS: float = 1.0
    # Почтовый сервис «недоступен» для каждого N-го заказа (0 — никогда).
    EMAIL_FAIL_EVERY: int = 5
    # Ретраи: 3 повтора с задержкой 1, 2, 4 с. Jitter делает задержку
    # случайной в пределах [0, 2^n] — повторы разных задач не совпадают.
    TASK_MAX_RETRIES: int = 3
    TASK_RETRY_JITTER: bool = True
    # Куда «уходят» чеки и уведомления (вместо настоящих PDF-сервиса, SMTP и SMS-шлюза).
    RECEIPTS_DIR: str = "var/receipts"
    OUTBOX_DIR: str = "var/outbox"
    # Celery Beat: журнал задач хранится 30 дней, статистика — раз в минуту.
    TASK_LOG_RETENTION_DAYS: int = 30
    STATS_INTERVAL_SECONDS: int = 60

    # Микросервис доставки (лабораторная № 6, Strangler Fig).
    # grpc — монолит вызывает delivery_server.py; local — старый путь в процессе
    # монолита (откат, пока микросервис не проверен).
    DELIVERY_BACKEND: str = "grpc"
    DELIVERY_GRPC_ADDRESS: str = "localhost:50051"
    # Порт, который слушает сам микросервис.
    DELIVERY_GRPC_PORT: int = 50051
    # Дедлайн unary-вызова, секунды.
    DELIVERY_GRPC_TIMEOUT: float = 5.0
    # Как часто TrackDelivery проверяет статус доставки, секунды.
    DELIVERY_TRACK_POLL_SECONDS: float = 1.0


settings = Settings()
