"""
Проверка правила зависимостей: service.py не импортирует fastapi/sqlalchemy.
Проверка Secure by Default: все непубличные эндпоинты требуют токен.
"""
import ast
from pathlib import Path

import pytest

MODULES_DIR = Path(__file__).resolve().parents[1] / "app" / "modules"
MODULES = ["auth", "orders", "users", "menu", "delivery"]
FORBIDDEN = {
    "fastapi", "sqlalchemy", "starlette", "jose", "app.models", "app.database",
    "app.core.dependencies",
    # Кеш — деталь хранения (Repository); сервис о нём не знает.
    "redis", "app.core.redis", "app.infrastructure.cache",
    # Фоновые задачи — через порт OrderNotifier; Celery сервис не знает.
    "celery", "kombu", "app.core.celery_app", "app.tasks",
    # Сеть — деталь инфраструктуры: gRPC знает только grpc_client.py.
    "grpc", "delivery_pb2", "delivery_pb2_grpc", "app.modules.delivery.grpc_client",
}

# Эндпоинты, доступные без входа. Всё остальное — только с токеном.
PUBLIC_ROUTES = {
    ("POST", "/auth/login"),
    ("POST", "/auth/token"),
    ("POST", "/auth/refresh"),
    ("POST", "/auth/logout"),
    ("POST", "/users/register"),
    ("GET", "/menu/items"),
    ("GET", "/menu/categories"),
    ("GET", "/menu/categories/{category_id}"),
}


def imported_modules(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("module", MODULES)
def test_module_has_three_layers(module):
    for layer in ("router.py", "service.py", "repository.py"):
        assert (MODULES_DIR / module / layer).exists()


@pytest.mark.parametrize("module", MODULES)
def test_service_has_no_framework_imports(module):
    imports = imported_modules(MODULES_DIR / module / "service.py")
    violations = {
        name for name in imports
        if any(name == f or name.startswith(f + ".") for f in FORBIDDEN)
    }
    assert not violations, f"{module}/service.py импортирует {violations}"


@pytest.mark.parametrize("module", MODULES)
def test_router_does_not_touch_database(module):
    imports = imported_modules(MODULES_DIR / module / "router.py")
    assert "app.models" not in imports
    assert not any(name.startswith("sqlalchemy") for name in imports)


def test_every_non_public_route_requires_authentication():
    """
    Эндпоинт, зависящий от get_current_user (а значит, от OAuth2PasswordBearer),
    получает в OpenAPI-схеме блок security. Схема — публичный API FastAPI,
    в отличие от внутреннего устройства app.routes, которое меняется между версиями.
    """
    from app.main import app

    operations = [
        (method.upper(), path, operation)
        for path, methods in app.openapi()["paths"].items()
        for method, operation in methods.items()
    ]
    # Защита от «пустого» прохождения: маршруты действительно найдены.
    assert len(operations) > 20

    unprotected = [
        (method, path)
        for method, path, operation in operations
        if (method, path) not in PUBLIC_ROUTES and not operation.get("security")
    ]
    assert not unprotected, f"эндпоинты без аутентификации: {unprotected}"

    public_with_auth = [
        (method, path)
        for method, path, operation in operations
        if (method, path) in PUBLIC_ROUTES and operation.get("security")
    ]
    assert not public_with_auth, f"публичные эндпоинты требуют токен: {public_with_auth}"
