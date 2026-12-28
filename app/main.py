"""
Точка входа приложения: инициализация FastAPI, настройки безопасности
и подключение модулей. Схема БД создаётся миграциями: alembic upgrade head.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator
from fastapi.middleware.cors import CORSMiddleware

from app import container
from app.core.config import settings
from app.core.observability import correlation_id_middleware, configure_logging
from app.core.redis import get_redis
from app.database import SessionLocal
from app.modules.auth.router import router as auth_router
from app.modules.delivery.router import router as delivery_router
from app.modules.delivery.router import websocket_router as delivery_websocket_router
from app.modules.delivery.realtime import close_async_redis
from app.modules.menu.router import router as menu_router
from app.modules.lab7_dashboard.router import router as lab7_dashboard_router
from app.modules.orders.router import kitchen_router
from app.modules.orders.router import router as orders_router
from app.modules.users.router import router as users_router

# Логгер uvicorn: сообщение о прогреве видно в консоли при старте.
logger = logging.getLogger("uvicorn.error")


def warm_up_menu_cache() -> None:
    """
    Прогрев кеша: menu:all заполняется при старте, и первый же запрос
    после деплоя или перезапуска Redis не идёт в PostgreSQL.
    Ошибка прогрева не мешает старту: кеш заполнится при первом промахе.
    """
    if not settings.CACHE_ENABLED or container.use_memory_backend():
        return
    try:
        with SessionLocal() as db:
            repository = container.with_menu_cache(
                container.SqlAlchemyMenuRepository(db), get_redis()
            )
            count = repository.warm_up()
        logger.info("Кеш меню прогрет: %s блюд", count)
    except Exception:
        logger.exception("Прогрев кеша меню не удался")


@asynccontextmanager
async def lifespan(app: FastAPI):
    warm_up_menu_cache()
    yield
    await close_async_redis()


# Secure by Default: в продакшене (DEBUG=False) Swagger, ReDoc и схема
# OpenAPI не публикуются — структура API не раскрывается.
app = FastAPI(
    title="Sirius.Food API",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

# CORS: только явно перечисленные домены (по умолчанию — ни одного).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
)
app.middleware("http")(correlation_id_middleware)
configure_logging()
Instrumentator().instrument(app).expose(app, include_in_schema=False)

app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(users_router, prefix="/users", tags=["users"])
app.include_router(menu_router, prefix="/menu", tags=["menu"])
app.include_router(orders_router, prefix="/orders", tags=["orders"])
app.include_router(kitchen_router, prefix="/kitchen", tags=["kitchen"])
app.include_router(delivery_router, prefix="/delivery", tags=["delivery"])
app.include_router(delivery_websocket_router)
app.include_router(lab7_dashboard_router)
