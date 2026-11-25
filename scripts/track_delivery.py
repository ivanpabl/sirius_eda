"""
Трекинг доставки в реальном времени (server streaming, лабораторная № 6).

    python -m scripts.track_delivery 1 --as student@sirius.ru

Подписывается на TrackDelivery микросервиса и печатает статусы по мере
изменения; завершается, когда доставка завершена (или по Ctrl+C).
--as — от чьего имени смотреть: курьер доставки, автор заказа или админ
(права проверяет микросервис). Пользователь ищется в БД монолита по email:
скрипт работает на стороне монолита, как и HTTP API.
"""
import argparse
import sys

from app.core.config import settings
from app.core.exceptions import DomainError
from app.database import SessionLocal
from app.modules.delivery.grpc_client import DeliveryGrpcClient, create_channel
from app.modules.users.repository import SqlAlchemyUserRepository


def find_user(email: str):
    with SessionLocal() as db:
        user = SqlAlchemyUserRepository(db).get_by_email(email)
    if user is None:
        sys.exit(f"Пользователь {email} не найден")
    return user


def main() -> None:
    parser = argparse.ArgumentParser(description="Трекинг доставки по gRPC")
    parser.add_argument("delivery_id", type=int)
    parser.add_argument("--as", dest="email", required=True, help="email пользователя")
    parser.add_argument("--address", default=settings.DELIVERY_GRPC_ADDRESS)
    args = parser.parse_args()

    user = find_user(args.email)
    client = DeliveryGrpcClient(create_channel(args.address))
    print(f"Подписка на доставку № {args.delivery_id} от имени {user.role} #{user.id}…")
    try:
        for update in client.track_delivery(args.delivery_id, user):
            courier = f", курьер #{update['courier_id']}" if update["courier_id"] else ""
            print(f"[{update['changed_at']}] {update['status']}{courier}", flush=True)
    except DomainError as e:
        sys.exit(f"Ошибка: {e.message}")
    except KeyboardInterrupt:
        print("\nПодписка отменена")
        return
    print("Доставка завершена, поток закрыт сервером")


if __name__ == "__main__":
    main()
