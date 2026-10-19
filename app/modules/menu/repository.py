"""
Инфраструктурный слой модуля menu (круг 3 — Interface Adapters).

MenuRepository — абстрактный интерфейс; реализации:
  * SqlAlchemyMenuRepository — PostgreSQL через SQLAlchemy ORM;
  * InMemoryMenuRepository — хранение в памяти;
  * CachedMenuRepository — Cache-Aside на Redis поверх любой из них.
"""
from abc import ABC, abstractmethod
from dataclasses import asdict

from sqlalchemy.orm import Session

from app import models
from app.core.entities import Category, CategoryMenu, MenuItem
from app.infrastructure.cache import RedisCache
from app.infrastructure.mappers import category_to_entity, menu_item_to_entity
from app.infrastructure.memory import InMemoryStorage

# Ключи кеша меню.
MENU_ALL_KEY = "menu:all"


def category_key(category_id: int) -> str:
    return f"menu:category:{category_id}"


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


def _items_from_cache(data: list[dict]) -> list[MenuItem]:
    return [MenuItem(**item) for item in data]


def _category_menu_from_cache(data: dict) -> CategoryMenu:
    return CategoryMenu(Category(**data["category"]), _items_from_cache(data["items"]))


class CachedMenuRepository(MenuRepository):
    """
    Cache-Aside поверх любой реализации MenuRepository (паттерн «Декоратор»).

    Чтение меню целиком (menu:all, TTL 5 минут) и меню категории
    (menu:category:{id}, TTL 10 минут) — сначала из Redis, при промахе из БД.
    Запись — в БД, затем событийная инвалидация затронутых ключей. Сброс
    после фиксации транзакции: иначе параллельный запрос мог бы успеть
    положить в кеш ещё старые данные.

    Сервис не знает о кеше: для него это обычный MenuRepository.
    """

    def __init__(
        self,
        inner: MenuRepository,
        cache: RedisCache,
        menu_ttl: int,
        category_ttl: int,
    ):
        self.inner = inner
        self.cache = cache
        self.menu_ttl = menu_ttl
        self.category_ttl = category_ttl

    # --- чтение через кеш ---------------------------------------------------

    def list_all(self) -> list[MenuItem]:
        return self.cache.get_or_load(
            MENU_ALL_KEY,
            self.menu_ttl,
            loader=self.inner.list_all,
            dump=lambda items: [asdict(item) for item in items],
            load=_items_from_cache,
        )

    def get_category_menu(self, category_id: int) -> CategoryMenu | None:
        return self.cache.get_or_load(
            category_key(category_id),
            self.category_ttl,
            loader=lambda: self.inner.get_category_menu(category_id),
            dump=asdict,
            load=_category_menu_from_cache,
        )

    def warm_up(self) -> int:
        """Прогрев: заполнить menu:all из БД, не дожидаясь первого запроса."""
        items = self.inner.list_all()
        self.cache.set(MENU_ALL_KEY, self.menu_ttl, [asdict(item) for item in items])
        return len(items)

    # --- запись с инвалидацией ----------------------------------------------

    def add(self, name: str, price: float, category_id: int | None = None) -> MenuItem:
        item = self.inner.add(name, price, category_id)
        self._invalidate(item.category_id)
        return item

    def update(self, item: MenuItem) -> MenuItem:
        before = self.inner.get_by_id(item.id)
        updated = self.inner.update(item)
        # Блюдо могло переехать в другую категорию — сбрасываем обе.
        self._invalidate(before.category_id if before else None, updated.category_id)
        return updated

    def add_category(self, name: str) -> Category:
        # Новая категория пуста, а промахи (None) не кешируются — сбрасывать нечего.
        return self.inner.add_category(name)

    def _invalidate(self, *category_ids: int | None) -> None:
        keys = {MENU_ALL_KEY}
        keys.update(category_key(c) for c in category_ids if c is not None)
        self.cache.invalidate(*keys)

    # --- точечные чтения — напрямую из БД -----------------------------------
    # Они нужны для проверок перед записью; устаревшие данные здесь недопустимы.

    def get_by_id(self, item_id: int) -> MenuItem | None:
        return self.inner.get_by_id(item_id)

    def get_by_name(self, name: str) -> MenuItem | None:
        return self.inner.get_by_name(name)

    def get_category(self, category_id: int) -> Category | None:
        return self.inner.get_category(category_id)

    def get_category_by_name(self, name: str) -> Category | None:
        return self.inner.get_category_by_name(name)

    def list_categories(self) -> list[Category]:
        return self.inner.list_categories()
