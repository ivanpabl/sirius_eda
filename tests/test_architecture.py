"""
Проверка правила зависимостей: service.py не импортирует fastapi/sqlalchemy.
Проверка Secure by Default: все непубличные эндпоинты требуют токен.
"""
import ast
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

MODULES_DIR = Path(__file__).resolve().parents[1] / "app" / "modules"
MODULES = ["auth", "orders", "users", "menu", "delivery"]
FORBIDDEN = {
    "fastapi", "sqlalchemy", "starlette", "jose", "app.models", "app.database",
    "app.core.dependencies",
}

# Эндпоинты, доступные без входа. Всё остальное — только с токеном.
PUBLIC_ROUTES = {
    ("POST", "/auth/login"),
    ("POST", "/auth/token"),
    ("POST", "/auth/refresh"),
    ("POST", "/auth/logout"),
    ("POST", "/users/register"),
    ("GET", "/menu/items"),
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


def _depends_on(dependant, target) -> bool:
    return any(
        d.call is target or _depends_on(d, target) for d in dependant.dependencies
    )


def test_every_non_public_route_requires_authentication():
    from app.core.dependencies import get_current_user
    from app.main import app

    unprotected = [
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
        if (method, route.path) not in PUBLIC_ROUTES
        and not _depends_on(route.dependant, get_current_user)
    ]
    assert not unprotected, f"эндпоинты без аутентификации: {unprotected}"
