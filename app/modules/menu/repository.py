"""
Инфраструктурный слой модуля menu (круг 3 — Interface Adapters).

MenuRepository — абстрактный интерфейс; реализации:
  * SqlAlchemyMenuRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryMenuRepository — хранение в памяти.
"""
from abc import ABC, abstractmethod

from sqlalchemy.orm import Session

from app import models
from app.core.entities import Category, CategoryMenu, MenuItem
from app.infrastructure.mappers import category_to_entity, menu_item_to_entity
from app.infrastructure.memory import InMemoryStorage


class MenuRepository(ABC):
    @abstractmethod
    def get_by_id(self, item_id: int) -> MenuItem | None:
        """Поиск блюда по идентификатору."""

    @abstractmethod
    def get_by_name(self, name: str) -> MenuItem | None:
        """Поиск блюда по названию."""

    @abstractmethod
    def list_all(self) -> list[MenuItem]:
        """Все блюда меню."""

    @abstractmethod
    def add(self, name: str, price: float, category_id: int | None = None) -> MenuItem:
        """Создание доступного к заказу блюда (с фиксацией)."""

    @abstractmethod
    def update(self, item: MenuItem) -> MenuItem:
        """Сохранение изменённого блюда (с фиксацией)."""

    @abstractmethod
    def get_category(self, category_id: int) -> Category | None:
        """Поиск категории по идентификатору."""

    @abstractmethod
    def get_category_by_name(self, name: str) -> Category | None:
        """Поиск категории по названию."""

    @abstractmethod
    def list_categories(self) -> list[Category]:
        """Все категории."""

    @abstractmethod
    def add_category(self, name: str) -> Category:
        """Создание категории (с фиксацией)."""

    @abstractmethod
    def get_category_menu(self, category_id: int) -> CategoryMenu | None:
        """Категория и её блюда; None, если категории нет."""


class SqlAlchemyMenuRepository(MenuRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, item_id: int) -> MenuItem | None:
        row = (
            self.db.query(models.MenuItem)
            .filter(models.MenuItem.id == item_id)
            .first()
        )
        return menu_item_to_entity(row) if row else None

    def get_by_name(self, name: str) -> MenuItem | None:
        row = (
            self.db.query(models.MenuItem)
            .filter(models.MenuItem.name == name)
            .first()
        )
        return menu_item_to_entity(row) if row else None

    def list_all(self) -> list[MenuItem]:
        rows = self.db.query(models.MenuItem).order_by(models.MenuItem.id)
        return [menu_item_to_entity(row) for row in rows]

    def add(self, name: str, price: float, category_id: int | None = None) -> MenuItem:
        row = models.MenuItem(
            name=name, price=price, is_available=True, category_id=category_id
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return menu_item_to_entity(row)

    def update(self, item: MenuItem) -> MenuItem:
        row = self.db.get(models.MenuItem, item.id)
        row.name = item.name
        row.price = item.price
        row.is_available = item.is_available
        row.category_id = item.category_id
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return menu_item_to_entity(row)

    def get_category(self, category_id: int) -> Category | None:
        row = self.db.get(models.Category, category_id)
        return category_to_entity(row) if row else None

    def get_category_by_name(self, name: str) -> Category | None:
        row = self.db.query(models.Category).filter(models.Category.name == name).first()
        return category_to_entity(row) if row else None

    def list_categories(self) -> list[Category]:
        rows = self.db.query(models.Category).order_by(models.Category.id)
        return [category_to_entity(row) for row in rows]

    def add_category(self, name: str) -> Category:
        row = models.Category(name=name)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return category_to_entity(row)

    def get_category_menu(self, category_id: int) -> CategoryMenu | None:
        category = self.get_category(category_id)
        if category is None:
            return None
        rows = (
            self.db.query(models.MenuItem)
            .filter(models.MenuItem.category_id == category_id)
            .order_by(models.MenuItem.id)
        )
        return CategoryMenu(category, [menu_item_to_entity(row) for row in rows])


class InMemoryMenuRepository(MenuRepository):
    def __init__(self, storage: InMemoryStorage):
        self.storage = storage

    def get_by_id(self, item_id: int) -> MenuItem | None:
        return self.storage.copy(self.storage.menu_items.get(item_id))

    def get_by_name(self, name: str) -> MenuItem | None:
        found = next(
            (i for i in self.storage.menu_items.values() if i.name == name), None
        )
        return self.storage.copy(found)

    def list_all(self) -> list[MenuItem]:
        return [self.storage.copy(i) for i in self.storage.menu_items.values()]

    def add(self, name: str, price: float, category_id: int | None = None) -> MenuItem:
        item_id = self.storage.next_id("menu_items")
        item = MenuItem(
            id=item_id, name=name, price=price, is_available=True, category_id=category_id
        )
        self.storage.menu_items[item_id] = item
        return self.storage.copy(item)

    def update(self, item: MenuItem) -> MenuItem:
        self.storage.menu_items[item.id] = self.storage.copy(item)
        return self.storage.copy(item)

    def get_category(self, category_id: int) -> Category | None:
        return self.storage.copy(self.storage.categories.get(category_id))

    def get_category_by_name(self, name: str) -> Category | None:
        found = next(
            (c for c in self.storage.categories.values() if c.name == name), None
        )
        return self.storage.copy(found)

    def list_categories(self) -> list[Category]:
        return [self.storage.copy(c) for c in self.storage.categories.values()]

    def add_category(self, name: str) -> Category:
        category_id = self.storage.next_id("categories")
        category = Category(id=category_id, name=name)
        self.storage.categories[category_id] = category
        return self.storage.copy(category)

    def get_category_menu(self, category_id: int) -> CategoryMenu | None:
        category = self.get_category(category_id)
        if category is None:
            return None
        items = [
            self.storage.copy(i)
            for i in self.storage.menu_items.values()
            if i.category_id == category_id
        ]
        return CategoryMenu(category, items)

