"""
Чат клиента и курьера по доставке (bidirectional streaming, лабораторная № 6).

В двух терминалах:
    python -m scripts.delivery_chat 1 --as student@sirius.ru
    python -m scripts.delivery_chat 1 --as courier@sirius.ru

Строка, введённая в одном терминале, сразу появляется в другом; сообщения,
написанные до подключения собеседника, он увидит при входе. Выход — Ctrl+D
или Ctrl+C. Писать могут курьер доставки, автор заказа и админ.
"""
import argparse
import sys
import threading

from app.core.config import settings
from app.core.exceptions import DomainError
from app.modules.delivery.grpc_client import DeliveryGrpcClient, create_channel
from scripts.track_delivery import find_user


def typed_lines():
    """Строки с клавиатуры. Читаются в потоке gRPC, отправка не ждёт приёма."""
    for line in sys.stdin:
        yield line.rstrip("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Чат с курьером по gRPC")
    parser.add_argument("delivery_id", type=int)
    parser.add_argument("--as", dest="email", required=True, help="email пользователя")
    parser.add_argument("--address", default=settings.DELIVERY_GRPC_ADDRESS)
    args = parser.parse_args()

    user = find_user(args.email)
    client = DeliveryGrpcClient(create_channel(args.address))
    session = client.chat(args.delivery_id, user, typed_lines())
    finished = threading.Event()

    def show_incoming():
        try:
            for m in session:
                time = m["sent_at"][11:19]
                who = "•" if m["sender_role"] == "system" else f"{m['sender_role']} #{m['sender_id']}:"
                print(f"[{time}] {who} {m['text']}", flush=True)
        except DomainError as e:
            print(f"Ошибка: {e.message}", file=sys.stderr)
        finally:
            finished.set()

    threading.Thread(target=show_incoming, daemon=True).start()
    try:
        finished.wait()
    except KeyboardInterrupt:
        session.close()
        print("\nВы вышли из чата")


if __name__ == "__main__":
    main()
