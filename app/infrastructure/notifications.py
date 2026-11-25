"""
Внешние сервисы заказа: генерация PDF-чека, почта, SMS (инфраструктура).

Настоящих PDF-сервиса, SMTP и SMS-шлюза в проекте нет, поэтому здесь
заглушки с той же «формой»: операция занимает заметное время (sleep),
у неё есть результат, который можно проверить, и она может упасть.

  * чек — настоящий PDF-файл в RECEIPTS_DIR (перезаписывается при повторе);
  * письмо и SMS — строка JSON в OUTBOX_DIR/email.log и sms.log.
    Каждый повторный вызов дописывает ещё одну строку: по этим файлам
    видно, отправлено ли уведомление дважды (проверка идемпотентности).

Почтовый сервис «недоступен» для каждого EMAIL_FAIL_EVERY-го заказа —
на этом проверяются ретраи и Dead Letter Queue.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings
from app.core.entities import OrderPlaced


class ExternalServiceError(Exception):
    """Внешний сервис временно недоступен — операцию стоит повторить."""


def generate_receipt(event: OrderPlaced) -> Path:
    """PDF-чек заказа. Повторный вызов перезаписывает тот же файл."""
    time.sleep(settings.RECEIPT_PDF_SECONDS)
    path = Path(settings.RECEIPTS_DIR) / f"order_{event.order_id}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_receipt_pdf(event))
    return path


def send_order_email(event: OrderPlaced) -> None:
    time.sleep(settings.EMAIL_SECONDS)
    every = settings.EMAIL_FAIL_EVERY
    if every and event.order_id % every == 0:
        raise ExternalServiceError("Email service unavailable")
    _append(
        "email.log",
        to=event.email,
        subject=f"Заказ № {event.order_id} принят",
        body=f"{event.item_name} × {event.quantity}, сумма {event.total_cost:.2f} ₽",
    )


def send_order_sms(event: OrderPlaced) -> None:
    time.sleep(settings.SMS_SECONDS)
    _append(
        "sms.log",
        to=event.phone,
        text=f"Сириус.Еда: заказ № {event.order_id} принят, {event.total_cost:.2f} ₽",
    )


def _append(filename: str, **message) -> None:
    path = Path(settings.OUTBOX_DIR) / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    message["sent_at"] = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(message, ensure_ascii=False) + "\n")


def _receipt_pdf(event: OrderPlaced) -> bytes:
    """
    Минимальный корректный PDF из одной страницы. Стандартные шрифты PDF
    не содержат кириллицы, поэтому текст чека латиницей.
    """
    lines = [
        "Sirius.Food - receipt",
        f"Order #{event.order_id}",
        f"Item: {event.item_name.encode('ascii', 'replace').decode()} x {event.quantity}",
        f"Total: {event.total_cost:.2f} RUB",
        f"Issued: {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC",
    ]
    text = "BT /F1 14 Tf 72 760 Td 20 TL " + " ".join(
        "(" + line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '"
        for line in lines
    ) + " ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text.encode()),
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref,
    )
    return bytes(pdf)
