"""
Наполнение меню для нагрузочного тестирования: 10 категорий по 20 блюд.

    python -m scripts.seed_menu

Идёт через MenuService и кеширующий репозиторий — как обычный запрос:
бизнес-правила (уникальность названий) соблюдаются, кеш после записи
сбрасывается. Повторный запуск ничего не дублирует.
"""
from app import container
from app.core.redis import get_redis
from app.database import SessionLocal
from app.modules.menu.repository import SqlAlchemyMenuRepository
from app.modules.menu.service import MenuService

CATEGORIES = [
    "Супы", "Салаты", "Горячее", "Гарниры", "Выпечка",
    "Завтраки", "Десерты", "Напитки", "Вегетарианское", "Блюда дня",
]
ITEMS_PER_CATEGORY = 20


def main() -> None:
    with SessionLocal() as db:
        repository = container.with_menu_cache(SqlAlchemyMenuRepository(db), get_redis())
        service = MenuService(repository)
        created = 0
        for index, name in enumerate(CATEGORIES):
            category = repository.get_category_by_name(name) or service.create_category(name)
            for n in range(1, ITEMS_PER_CATEGORY + 1):
                item_name = f"{name} № {n}"
                if repository.get_by_name(item_name):
                    continue
                service.create_item(
                    item_name, price=50 + 10 * ((index + n) % 25), category_id=category.id
                )
                created += 1
        total = len(service.list_items())
    print(f"Создано блюд: {created}, всего в меню: {total}")


if __name__ == "__main__":
    main()
