"""
Транспортный слой модуля menu (круг 4 — Frameworks & Drivers).
"""
from fastapi import APIRouter, Depends, HTTPException

from app.api.errors import to_http_exception
from app.container import get_menu_service
from app.core.dependencies import require_role
from app.core.entities import Role
from app.core.exceptions import DomainError
from app.modules.menu.service import MenuService
from app.schemas import (
    CategoryCreate,
    CategoryMenuResponse,
    CategoryResponse,
    MenuItemCreate,
    MenuItemResponse,
    MenuItemUpdate,
)

router = APIRouter()

# Изменять меню могут только повар и администратор.
menu_editor = require_role(Role.COOK, Role.ADMIN)


@router.get("/items", response_model=list[MenuItemResponse])
def list_menu_items(
    only_available: bool = False,
    service: MenuService = Depends(get_menu_service),
):
    """Меню публично: чтение не требует входа. Кешируется (menu:all, 5 минут)."""
    return service.list_items(only_available=only_available)


@router.get("/categories", response_model=list[CategoryResponse])
def list_categories(service: MenuService = Depends(get_menu_service)):
    return service.list_categories()


@router.get("/categories/{category_id}", response_model=CategoryMenuResponse)
def get_category_menu(
    category_id: int,
    only_available: bool = False,
    service: MenuService = Depends(get_menu_service),
):
    """Блюда категории. Кешируется (menu:category:{id}, 10 минут)."""
    try:
        menu = service.get_category_menu(category_id, only_available=only_available)
    except DomainError as e:
        raise to_http_exception(e)
    return {"id": menu.category.id, "name": menu.category.name, "items": menu.items}


@router.post("/categories", response_model=CategoryResponse, dependencies=[Depends(menu_editor)])
def create_category(
    payload: CategoryCreate,
    service: MenuService = Depends(get_menu_service),
):
    try:
        return service.create_category(payload.name)
    except DomainError as e:
        raise to_http_exception(e)


@router.post("/items", dependencies=[Depends(menu_editor)])
def create_menu_item(
    payload: MenuItemCreate,
    service: MenuService = Depends(get_menu_service),
):
    # Техническая валидация цены и названия.
    if payload.price <= 0:
        raise HTTPException(
            status_code=400,
            detail="Цена должна быть положительной",
        )

    if len(payload.name) < 2:
        raise HTTPException(
            status_code=400,
            detail="Название блюда слишком короткое",
        )

    try:
        item = service.create_item(
            name=payload.name, price=payload.price, category_id=payload.category_id
        )
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "item_id": item.id}


@router.patch("/items/{item_id}", dependencies=[Depends(menu_editor)])
def update_menu_item(
    item_id: int,
    payload: MenuItemUpdate,
    service: MenuService = Depends(get_menu_service),
):
    # Техническая валидация нового значения цены.
    if payload.price is not None and payload.price <= 0:
        raise HTTPException(
            status_code=400,
            detail="Цена должна быть положительной",
        )

    try:
        item = service.update_item(
            item_id=item_id,
            name=payload.name,
            price=payload.price,
            is_available=payload.is_available,
            category_id=payload.category_id,
        )
    except DomainError as e:
        raise to_http_exception(e)

    return {"status": "success", "item_id": item.id}
