"""
Слой бизнес-логики модуля delivery (круги 1–2 — Entities и Use Cases).
Импорты fastapi и sqlalchemy здесь запрещены.
"""
from app.core.entities import DeliveryStatus, OrderStatus
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.modules.delivery.repository import DeliveryRepository


class DeliveryService:
    """Бизнес-правила назначения курьеров и завершения доставок."""

    def __init__(self, repository: DeliveryRepository):
        self.repository = repository

    def assign_courier(self, order_id: int, courier_id: int) -> int:
        """Назначение курьера на заказ. Возвращает id созданной доставки."""
        order = self.repository.get_order_by_id(order_id)
        if not order:
            raise NotFoundError("Заказ не найден")

        # Назначить курьера можно только на оплаченный заказ.
        if order.status != OrderStatus.PAID:
            raise BusinessRuleViolation(
                "Курьера можно назначить только на оплаченный заказ"
            )

        courier = self.repository.get_user_by_id(courier_id)
        if not courier:
            raise NotFoundError("Курьер не найден")

        if courier.is_blocked:
            raise AccessDeniedError("Курьер заблокирован и не может быть назначен")

        # Один курьер — одна активная доставка.
        if self.repository.find_courier_delivery(courier_id, DeliveryStatus.IN_PROGRESS):
            raise BusinessRuleViolation("У курьера уже есть активная доставка")

        return self.repository.add_delivery(
            order_id=order_id,
            courier_id=courier_id,
            status=DeliveryStatus.IN_PROGRESS,
        )

    def complete_delivery(self, delivery_id: int) -> None:
        """Завершение доставки с переводом заказа в статус delivered."""
        delivery = self.repository.get_delivery_by_id(delivery_id)
        if not delivery:
            raise NotFoundError("Доставка не найдена")

        if delivery.status == DeliveryStatus.COMPLETED:
            raise BusinessRuleViolation("Доставка уже завершена")

        if delivery.status == DeliveryStatus.CANCELLED:
            raise BusinessRuleViolation("Отменённую доставку нельзя завершить")

        self.repository.update_delivery_status(delivery.id, DeliveryStatus.COMPLETED)

        order = self.repository.get_order_by_id(delivery.order_id)
        if order:
            self.repository.update_order_status(order.id, OrderStatus.DELIVERED)

        self.repository.commit()
