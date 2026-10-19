"""
Слой бизнес-логики модуля menu (круги 1–2 — Entities и Use Cases).
Импорты fastapi, sqlalchemy и redis здесь запрещены: сервис не знает,
пришли данные из PostgreSQL или из кеша, — кеш спрятан в репозитории.
"""
from app.core.entities import Category, CategoryMenu, MenuItem
from app.core.exceptions import BusinessRuleViolation, NotFoundError
from app.modules.menu.repository import MenuRepository


class MenuService:
    """Бизнес-правила ведения меню столовой."""

    def __init__(self, repository: MenuRepository):
        self.repository = repository

    def list_items(self, only_available: bool = False) -> list[MenuItem]:
        items = self.repository.list_all()
        if only_available:
            items = [item for item in items if item.is_available]
        return items

    def create_item(
        self, name: str, price: float, category_id: int | None = None
    ) -> MenuItem:
        """Добавление блюда. Название блюда должно быть уникальным."""
        if self.repository.get_by_name(name):
            raise BusinessRuleViolation("Блюдо с таким названием уже существует")
        if category_id is not None:
            self._get_category(category_id)
        return self.repository.add(name=name, price=price, category_id=category_id)

    def update_item(
        self,
        item_id: int,
        name: str | None = None,
        price: float | None = None,
        is_available: bool | None = None,
        category_id: int | None = None,
    ) -> MenuItem:
        """Частичное обновление блюда: меняются только переданные поля."""
        item = self.repository.get_by_id(item_id)
        if not item:
            raise NotFoundError("Блюдо не найдено")

        if name is not None:
            item.name = name
        if price is not None:
            item.price = price
        if is_available is not None:
            item.is_available = is_available
        if category_id is not None:
            self._get_category(category_id)
            item.category_id = category_id

        return self.repository.update(item)

    def list_categories(self) -> list[Category]:
        return self.repository.list_categories()

    def create_category(self, name: str) -> Category:
        """Добавление категории. Название категории должно быть уникальным."""
        if self.repository.get_category_by_name(name):
            raise BusinessRuleViolation("Категория с таким названием уже существует")
        return self.repository.add_category(name)

    def get_category_menu(
        self, category_id: int, only_available: bool = False
    ) -> CategoryMenu:
        menu = self.repository.get_category_menu(category_id)
        if menu is None:
            raise NotFoundError("Категория не найдена")
        if only_available:
            menu.items = [item for item in menu.items if item.is_available]
        return menu

    def _get_category(self, category_id: int) -> Category:
        category = self.repository.get_category(category_id)
        if category is None:
            raise NotFoundError("Категория не найдена")
        return category
