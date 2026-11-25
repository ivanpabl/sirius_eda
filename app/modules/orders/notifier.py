"""
Порт «что сделать после оформления заказа»: чек и уведомления.

Сервис вызывает notifier.order_placed(event) и не знает, как это выполняется.
Реализации:
  * CeleryOrderNotifier (app/tasks/orders.py) — ставит задачи в очередь,
    клиент получает ответ сразу, чек и уведомления делает воркер;
  * InlineOrderNotifier — выполняет всё прямо в запросе (baseline для
    замера и аварийный режим без воркеров: BACKGROUND_TASKS_ENABLED=False);
  * NullOrderNotifier — ничего не делает (unit-тесты сервиса).
Выбирает реализацию composition root (app/container.py).
"""
import logging
from abc import ABC, abstractmethod

from app.core.entities import OrderPlaced
from app.infrastructure import notifications

logger = logging.getLogger(__name__)


class OrderNotifier(ABC):
    @abstractmethod
    def order_placed(self, event: OrderPlaced) -> None:
        """Заказ оформлен и зафиксирован в БД: сформировать чек, уведомить клиента."""


class NullOrderNotifier(OrderNotifier):
    def order_placed(self, event: OrderPlaced) -> None:
        pass


class InlineOrderNotifier(OrderNotifier):
    """Синхронно, в потоке запроса: клиент ждёт PDF + email + SMS (~4 с)."""

    def order_placed(self, event: OrderPlaced) -> None:
        # Заказ уже оплачен и сохранён: сбой уведомления не должен
        # превращать успешный заказ в ошибку 500.
        steps = [notifications.generate_receipt, notifications.send_order_email]
        if event.phone:
            steps.append(notifications.send_order_sms)
        for step in steps:
            try:
                step(event)
            except Exception:
                logger.exception("%s для заказа %s не выполнено", step.__name__, event.order_id)
