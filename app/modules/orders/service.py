"""
Слой бизнес-логики модуля orders (круги 1–2 — Entities и Use Cases).

Импорты fastapi и sqlalchemy здесь запрещены: сервис зависит только
от доменных сущностей, доменных исключений и абстракции OrderRepository.
Здесь же — проверка прав на конкретный заказ (защита от IDOR): это
бизнес-правило, его можно протестировать без HTTP и переиспользовать
в CLI или фоновом воркере.

Celery сервис тоже не импортирует: чек и уведомления он заказывает через
порт OrderNotifier, а как они выполняются (очередь или прямо в запросе),
решает composition root.
"""
from app.core.entities import Order, OrderPlaced, OrderStatus, Role, User
from app.core.events import IntegrationEvent
from app.core.exceptions import BusinessRuleViolation, NotFoundError
from app.modules.orders.exceptions import (
    AccessDeniedError,
    OrderCannotBeCancelledError,
    OrderNotFoundError,
)
from app.modules.orders.notifier import NullOrderNotifier, OrderNotifier
from app.modules.orders.repository import OrderRepository

# Заказы, которые видит кухня.
KITCHEN_STATUSES = (OrderStatus.PROCESSING, OrderStatus.PAID)


class OrderService:
    """Бизнес-правила оформления и отмены заказов."""

    def __init__(self, repository: OrderRepository, notifier: OrderNotifier | None = None):
        # Внедрение зависимости через конструктор (DIP): сервису
        # неважно, какая реализация репозитория ему передана.
        self.repository = repository
        # Как выполняются чек и уведомления (очередь Celery или прямо
        # в запросе), сервис тоже не знает.
        self.notifier = notifier or NullOrderNotifier()

    def create_order(self, user_id: int, item_id: int, quantity: int) -> int:
        """
        Сценарий оформления заказа. Возвращает идентификатор заказа.
        user_id — всегда id аутентифицированного пользователя (из JWT).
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
        order_id = self.repository.save_order(user_id, item_id, quantity, total_cost)
        self.repository.commit()

        # Бизнес-правило «после оформления — чек и уведомление клиенту».
        # Только после commit: откат транзакции не должен оставить чек
        # и письмо о заказе, которого нет.
        self.notifier.order_placed(
            OrderPlaced(
                order_id=order_id,
                user_id=user.id,
                email=user.email,
                phone=user.phone,
                item_name=item.name,
                quantity=quantity,
                total_cost=total_cost,
            )
        )
        return order_id

    def get_order(self, order_id: int, current_user: User) -> Order:
        """Заказ видят его владелец, повар и администратор."""
        order = self.repository.get_order(order_id)
        if order is None:
            raise OrderNotFoundError()
        if order.user_id != current_user.id and not current_user.has_role(
            Role.COOK, Role.ADMIN
        ):
            raise AccessDeniedError("Нет доступа к чужому заказу")
        return order

    def list_my_orders(self, current_user: User) -> list[Order]:
        return self.repository.list_orders_by_user(current_user.id)

    def get_kitchen_orders(self) -> list[Order]:
        """Очередь кухни: заказы, которые ещё не доставлены и не отменены."""
        return self.repository.list_orders_by_status(KITCHEN_STATUSES)

    def confirm_order(self, order_id: int, correlation_id: str | None = None) -> Order:
        """
        Кухня подтверждает заказ: processing → paid. После этого заказ
        можно передать курьеру, а отменить его уже нельзя.
        """
        order = self.repository.get_order(order_id)
        if order is None:
            raise OrderNotFoundError()
        if order.status != OrderStatus.PROCESSING:
            raise BusinessRuleViolation("Подтвердить можно только заказ в статусе processing")
        event = IntegrationEvent.create("OrderPaid", {
            "order_id": order.id,
            "user_id": order.user_id,
            "amount": order.total_cost,
            "item_id": order.item_id,
            "quantity": order.quantity,
        }, correlation_id=correlation_id)
        if not self.repository.confirm_order_with_outbox(order.id, event.to_dict()):
            raise BusinessRuleViolation("Заказ уже был подтверждён")
        order.status = OrderStatus.PAID
        return order

    def cancel_order(self, order_id: int, current_user: User) -> Order:
        """
        Отменяет заказ и возвращает деньги на баланс.
        Проверяет, что заказ принадлежит текущему пользователю (или он админ).
        Возбуждает OrderNotFoundError, AccessDeniedError, OrderCannotBeCancelledError.
        """
        order = self.repository.get_order(order_id)
        if order is None:
            raise OrderNotFoundError()
        if order.user_id != current_user.id and not current_user.is_admin:
            raise AccessDeniedError("Нельзя отменить чужой заказ")
        if order.status != OrderStatus.PROCESSING:
            raise OrderCannotBeCancelledError()

        owner = self.repository.get_user_by_id(order.user_id)
        if owner:
            self.repository.update_user_balance(owner.id, owner.balance + order.total_cost)

        self.repository.update_order_status(order.id, OrderStatus.CANCELLED)
        self.repository.commit()
        order.status = OrderStatus.CANCELLED
        return order
