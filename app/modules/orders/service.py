"""
Слой бизнес-логики модуля orders (круги 1–2 — Entities и Use Cases).

Импорты fastapi и sqlalchemy здесь запрещены: сервис зависит только
от доменных сущностей, доменных исключений и абстракции OrderRepository.
"""
from app.core.exceptions import BusinessRuleViolation, NotFoundError
from app.modules.orders.repository import OrderRepository


class OrderService:
    """Бизнес-правила оформления заказов."""

    def __init__(self, repository: OrderRepository):
        # Внедрение зависимости через конструктор (DIP): сервису
        # неважно, какая реализация репозитория ему передана.
        self.repository = repository

    def create_order(self, user_id: int, item_id: int, quantity: int) -> int:
        """
        Сценарий оформления заказа. Возвращает идентификатор заказа.
        Возбуждает DomainError при нарушении бизнес-правил.
        """
        user = self.repository.get_user_by_id(user_id)
        if not user:
            raise NotFoundError("Пользователь не найден")

        item = self.repository.get_menu_item_by_id(item_id)
        if not item:
            raise NotFoundError("Блюдо не найдено")

        if not item.is_available:
            raise BusinessRuleViolation("Блюдо недоступно")

        total_cost = item.price * quantity
        if user.balance < total_cost:
            raise BusinessRuleViolation("Недостаточно средств на балансе студента")

        # Изменение состояния доменных данных.
        self.repository.update_user_balance(user.id, user.balance - total_cost)

        # Делегирование сохранения инфраструктурному слою.
        order_id = self.repository.save_order(user_id, item_id, quantity)
        self.repository.commit()
        return order_id
