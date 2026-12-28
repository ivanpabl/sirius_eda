"""
Слой бизнес-логики модуля delivery (круги 1–2 — Entities и Use Cases).
Импорты fastapi, sqlalchemy и grpc здесь запрещены.

После выноса доставки в микросервис (лабораторная № 6) этот класс работает
внутри delivery_server.py. В монолите он остаётся реализацией порта
DeliveryGateway для режима DELIVERY_BACKEND=local (откат по Strangler Fig).
"""
from app.core.entities import Delivery, DeliveryStatus, OrderStatus, Role, User
from app.core.exceptions import AccessDeniedError, BusinessRuleViolation, NotFoundError
from app.modules.delivery.gateway import DeliveryGateway
from app.modules.delivery.repository import DeliveryRepository
from app.modules.delivery.realtime import publish_delivery_status


class DeliveryService(DeliveryGateway):
    """Бизнес-правила назначения курьеров и завершения доставок."""

    def __init__(self, repository: DeliveryRepository):
        self.repository = repository

    def assign_courier(
        self, order_id: int, courier_id: int | None, current_user: User,
        correlation_id: str | None = None,
    ) -> int:
        """
        Назначение курьера на заказ. Возвращает id созданной доставки.
        Курьер может взять заказ только себе; администратор назначает любого курьера.
        """
        if current_user.has_role(Role.COURIER):
            if courier_id is not None and courier_id != current_user.id:
                raise AccessDeniedError("Курьер может назначить доставку только себе")
            courier_id = current_user.id
        elif not current_user.is_admin:
            raise AccessDeniedError("Недостаточно прав для назначения курьера")
        elif courier_id is None:
            raise BusinessRuleViolation("Укажите courier_id")

        self.repository.lock_order_for_delivery(order_id)
        order = self.repository.get_order_by_id(order_id)
        if not order:
            raise NotFoundError("Заказ не найден")

        # Назначить курьера можно только на оплаченный заказ.
        if order.status != OrderStatus.PAID:
            raise BusinessRuleViolation(
                "Курьера можно назначить только на оплаченный заказ"
            )

        self.repository.lock_courier_for_assignment(courier_id)
        courier = self.repository.get_user_by_id(courier_id)
        if not courier:
            raise NotFoundError("Курьер не найден")

        if not courier.has_role(Role.COURIER):
            raise BusinessRuleViolation("Пользователь не является курьером")

        if courier.is_blocked:
            self.repository.record_delivery_failure(
                order_id, courier_id, "Курьер заблокирован", compensate=True,
                correlation_id=correlation_id,
            )
            raise AccessDeniedError("Курьер заблокирован и не может быть назначен")

        # The courier row lock serializes concurrent active-delivery checks.
        self.repository.lock_courier_for_assignment(courier_id)
        if self.repository.find_courier_delivery(courier_id, DeliveryStatus.IN_PROGRESS):
            self.repository.record_delivery_failure(
                order_id, courier_id, "Курьер уже занят", compensate=True,
                correlation_id=correlation_id,
            )
            raise BusinessRuleViolation("У курьера уже есть активная доставка")

        self.repository.lock_order_for_delivery(order_id)
        delivery = self.repository.get_delivery_for_order(order_id)
        if delivery is None:
            self.repository.create_pending_delivery(order_id)
            delivery = self.repository.get_delivery_for_order(order_id)
        if delivery is None:
            raise BusinessRuleViolation("Не удалось создать ожидающую доставку")
        if delivery.status != "pending" or delivery.courier_id is not None:
            raise BusinessRuleViolation("Доставка для этого заказа уже назначена или завершена")
        delivery_id = self.repository.assign_pending_delivery(
            order_id=order_id,
            courier_id=courier_id,
            status=DeliveryStatus.IN_PROGRESS,
        )
        if delivery_id is None:
            raise BusinessRuleViolation("Не удалось назначить доставку")
        self.repository.commit()
        publish_delivery_status(delivery_id, DeliveryStatus.IN_PROGRESS, courier_id)
        return delivery_id

    def get_delivery_for_order(self, order_id: int, current_user: User) -> Delivery:
        delivery = self.repository.get_delivery_for_order(order_id)
        if not delivery:
            raise NotFoundError("Доставка не найдена")
        return self._authorize_delivery(delivery, current_user)

    def get_delivery(self, delivery_id: int, current_user: User) -> Delivery:
        """
        Проверка прав на объект (IDOR): доставку видят назначенный курьер,
        автор заказа и администратор. Чужой курьер и чужой студент — 403.
        """
        delivery = self.repository.get_delivery_by_id(delivery_id)
        if not delivery:
            raise NotFoundError("Доставка не найдена")
        return self._authorize_delivery(delivery, current_user)

    def _authorize_delivery(self, delivery: Delivery, current_user: User) -> Delivery:
        if current_user.is_admin or delivery.courier_id == current_user.id:
            return delivery
        order = self.repository.get_order_by_id(delivery.order_id)
        if order and order.user_id == current_user.id:
            return delivery
        raise AccessDeniedError("Нет доступа к чужой доставке")

    def list_courier_deliveries(self, current_user: User) -> list[Delivery]:
        """Курьер видит только свои доставки."""
        return self.repository.list_courier_deliveries(current_user.id)

    def complete_delivery(self, delivery_id: int, current_user: User) -> None:
        """Завершение доставки с переводом заказа в статус delivered."""
        delivery = self.repository.get_delivery_by_id(delivery_id)
        if not delivery:
            raise NotFoundError("Доставка не найдена")

        # Завершить доставку может только назначенный на неё курьер (или админ).
        if delivery.courier_id != current_user.id and not current_user.is_admin:
            raise AccessDeniedError("Нельзя завершить чужую доставку")

        if delivery.status == DeliveryStatus.COMPLETED:
            raise BusinessRuleViolation("Доставка уже завершена")

        if delivery.status == DeliveryStatus.CANCELLED:
            raise BusinessRuleViolation("Отменённую доставку нельзя завершить")

        self.repository.update_delivery_status(delivery.id, DeliveryStatus.COMPLETED)

        order = self.repository.get_order_by_id(delivery.order_id)
        if order:
            self.repository.update_order_status(order.id, OrderStatus.DELIVERED)

        self.repository.commit()
        publish_delivery_status(delivery.id, DeliveryStatus.COMPLETED, delivery.courier_id)
