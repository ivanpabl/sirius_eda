"""
Проверка правила зависимостей: service.py не импортирует fastapi/sqlalchemy.
"""
import ast
from pathlib import Path

import pytest

MODULES_DIR = Path(__file__).resolve().parents[1] / "app" / "modules"
FORBIDDEN = {"fastapi", "sqlalchemy", "starlette", "app.models", "app.database"}


def imported_modules(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("module", ["orders", "users", "menu", "delivery"])
def test_module_has_three_layers(module):
    for layer in ("router.py", "service.py", "repository.py"):
        assert (MODULES_DIR / module / layer).exists()


@pytest.mark.parametrize("module", ["orders", "users", "menu", "delivery"])
def test_service_has_no_framework_imports(module):
    imports = imported_modules(MODULES_DIR / module / "service.py")
    violations = {
        name for name in imports
        if any(name == f or name.startswith(f + ".") for f in FORBIDDEN)
    }
    assert not violations, f"{module}/service.py импортирует {violations}"


@pytest.mark.parametrize("module", ["orders", "users", "menu", "delivery"])
def test_router_does_not_touch_database(module):
    imports = imported_modules(MODULES_DIR / module / "router.py")
    assert "app.models" not in imports
    assert not any(name.startswith("sqlalchemy") for name in imports)
