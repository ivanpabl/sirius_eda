"""
Порт модуля delivery: сценарии доставки, которые нужны HTTP-слою монолита.

Strangler Fig: у порта две реализации, переключаются настройкой DELIVERY_BACKEND:
  * grpc  — DeliveryGrpcClient (grpc_client.py): вызовы уходят в микросервис
    доставки (delivery_server.py), монолит с таблицей deliveries не работает;
  * local — DeliveryService (service.py) прямо в процессе монолита: старый путь,
    оставлен для отката, пока микросервис не проверен в бою.
Роутеру всё равно, где выполняется сценарий: локально или по сети.
"""
from abc import ABC, abstractmethod

from app.core.entities import Delivery, User


class DeliveryGateway(ABC):
    @abstractmethod
    def assign_courier(self, order_id: int, courier_id: int | None, current_user: User) -> int:
        """Назначение курьера на заказ. Возвращает id доставки."""

    @abstractmethod
    def get_delivery_for_order(self, order_id: int, current_user: User) -> Delivery:
        raise NotImplementedError

    @abstractmethod
    def get_delivery(self, delivery_id: int, current_user: User) -> Delivery:
        """Доставка, если у пользователя есть на неё права (IDOR)."""

    @abstractmethod
    def list_courier_deliveries(self, current_user: User) -> list[Delivery]:
        """Доставки текущего курьера."""

    @abstractmethod
    def complete_delivery(self, delivery_id: int, current_user: User) -> None:
        """Завершение доставки."""
