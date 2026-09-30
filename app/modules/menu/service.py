"""
Слой бизнес-логики модуля menu (круги 1–2 — Entities и Use Cases).
Импорты fastapi и sqlalchemy здесь запрещены.
"""
from app.core.entities import MenuItem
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

    def create_item(self, name: str, price: float) -> MenuItem:
        """Добавление блюда. Название блюда должно быть уникальным."""
        if self.repository.get_by_name(name):
            raise BusinessRuleViolation("Блюдо с таким названием уже существует")
        return self.repository.add(name=name, price=price)

    def update_item(
        self,
        item_id: int,
        name: str | None = None,
        price: float | None = None,
        is_available: bool | None = None,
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

        return self.repository.update(item)
