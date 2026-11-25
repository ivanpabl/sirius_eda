"""
Фоновые задачи заказа: PDF-чек, письмо, SMS.

Три отдельные задачи, а не одна: они падают и повторяются независимо.
Если почта недоступна, ретраится только письмо — чек не генерируется
заново, SMS не уходит второй раз.

Каждая задача идемпотентна (IdempotencyGuard): ключ idempotency:<операция>:<заказ>
в Redis. Повтор после ретрая, повторная доставка (воркер упал, acks_late)
или повторный разбор DLQ не создаёт второй чек и не шлёт второе письмо.
"""
import logging
from dataclasses import asdict

from app.core.celery_app import celery_app
from app.core.entities import OrderPlaced
from app.infrastructure import notifications
from app.modules.orders.notifier import OrderNotifier
from app.tasks.base import OrderTask, guard

logger = logging.getLogger(__name__)


def _run_once(operation: str, event: dict, action) -> str:
    order = OrderPlaced(**event)
    key = f"idempotency:{operation}:{order.order_id}"
    if guard().run_once(key, lambda: action(order)):
        return f"{operation} done for order {order.order_id}"
    logger.info("%s для заказа %s уже выполнено — повтор пропущен", operation, order.order_id)
    return f"skipped: {operation} already done for order {order.order_id}"


@celery_app.task(base=OrderTask, name="orders.generate_order_pdf")
def generate_order_pdf(event: dict) -> str:
    """Генерация PDF-чека (~2 с)."""
    return _run_once("pdf", event, notifications.generate_receipt)


@celery_app.task(base=OrderTask, name="orders.send_order_email")
def send_order_email(event: dict) -> str:
    """Письмо о заказе (~1 с). Почта «недоступна» для каждого 5-го заказа."""
    return _run_once("email", event, notifications.send_order_email)


@celery_app.task(base=OrderTask, name="orders.send_order_sms")
def send_order_sms(event: dict) -> str:
    """SMS о заказе (~1 с)."""
    return _run_once("sms", event, notifications.send_order_sms)


class CeleryOrderNotifier(OrderNotifier):
    """
    Реализация порта OrderNotifier через очередь: .delay() кладёт задачу
    в Redis и сразу возвращает управление, HTTP-ответ не ждёт PDF и почту.
    """

    def order_placed(self, event: OrderPlaced) -> None:
        payload = asdict(event)
        tasks = [generate_order_pdf, send_order_email]
        if event.phone:
            tasks.append(send_order_sms)
        for task in tasks:
            try:
                task.delay(payload)
            except Exception:
                # Брокер недоступен. Заказ уже оплачен и сохранён — ответ
                # клиенту не должен стать ошибкой 500. Надёжная доставка
                # таких событий — паттерн Transactional Outbox (см. README).
                logger.exception("Задача %s для заказа %s не поставлена", task.name, event.order_id)
