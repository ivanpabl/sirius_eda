# Практическая работа № 6. Вынос delivery в gRPC-микросервис

Проект «Сириус.Еда»: постепенный вынос модуля доставки из FastAPI-монолита в отдельный процесс по паттерну Strangler Fig. Контракт описан в Protocol Buffers; внутренние вызовы монолита к delivery выполняются по gRPC/HTTP/2.

> Подробное описание реализации, архитектурной схемы и контрольных вопросов: [корневой README.md](../README.md).

## Результат

| Критерий | Реализация |
|---|---|
| Unary gRPC | Назначение курьера, получение доставки, список доставок курьера, завершение доставки |
| Strangler Fig | `DELIVERY_BACKEND=grpc` направляет сценарий в микросервис; `local` оставляет прежний путь для отката |
| Отказоустойчивость | Unary вызовы ограничены дедлайном; `UNAVAILABLE` и `DEADLINE_EXCEEDED` преобразуются в HTTP 503; чтения могут повторяться |
| Server Streaming | `TrackDelivery` посылает текущий статус и последующие изменения доставки |
| Bidirectional Streaming | `ChatWithCourier` обеспечивает обмен сообщениями между участниками комнаты доставки |
| Тестирование | `tests/test_delivery_grpc.py` поднимает gRPC-сервер на локальном порту и проверяет интеграцию с HTTP API |

## Архитектура

```mermaid
flowchart LR
    User[Клиент] -->|HTTP + JWT| Router[FastAPI delivery router]
    Router --> Gateway[DeliveryGateway]
    Gateway -->|DELIVERY_BACKEND=grpc| Client[DeliveryGrpcClient]
    Client -->|gRPC / Protobuf / HTTP2| Server[delivery_server.py]
    Server --> Service[DeliveryService]
    Service --> Repository[SqlAlchemyDeliveryRepository]
    Repository --> DB[(PostgreSQL)]
    Gateway -. DELIVERY_BACKEND=local, fallback .-> Service
```

Router зависит от порта `DeliveryGateway`, а не от gRPC-клиента. Сервер вызывает существующий `DeliveryService`, поэтому бизнес-правила переносились вместе с модулем, а не дублировались в новом приложении. Реализация пока использует общую PostgreSQL-БД: сервис доставки пишет `deliveries`, читает `orders`/`users` и обновляет статус заказа. Это учебный промежуточный шаг, а не полная изоляция данных микросервиса.

### Контракт

`proto/delivery.proto` — источник правды; после изменения контракта сгенерируйте Python-код:

```bash
scripts/gen_proto.sh
```

Контракт содержит unary-методы `AssignCourier`, `CompleteDelivery`, `GetDelivery`, `ListCourierDeliveries`, server-streaming `TrackDelivery` и bidirectional-streaming `ChatWithCourier`. Сгенерированные модули `delivery_pb2.py` и `delivery_pb2_grpc.py` хранятся в корне проекта.

## Локальный запуск

Требуются Python и Docker. Порт Redis в этом checkout опубликован на хосте как `6380`, поскольку `6379` занят другим локальным сервисом. В `.env` нужен адрес `REDIS_URL=redis://localhost:6380`.

```bash
cd /home/pablo/Documents/labs_clean_architecture
source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d db redis
alembic upgrade head
```

Убедитесь, что локальная конфигурация содержит `DELIVERY_BACKEND=grpc`, `DELIVERY_GRPC_ADDRESS=localhost:50051` и `DELIVERY_GRPC_PORT=50051` (это значения по умолчанию).

Запустите процессы в отдельных терминалах:

```bash
python delivery_server.py
```

```bash
uvicorn app.main:app --reload
```

Для части других функций проекта могут понадобиться Celery worker/Beat — они не заменяют gRPC-сервер и не нужны для unary delivery-вызова. Swagger при `DEBUG=True`: <http://127.0.0.1:8000/docs>.

## Проверка unary-вызовов

1. Авторизуйтесь в Swagger пользователем с нужной ролью.
2. Создайте заказ студентом, затем подтвердите его поваром или администратором: доставка назначается только на оплаченный заказ.
3. Курьер может назначить себя через `POST /delivery/assign`; администратор может назначить курьера явно.
4. Покажите `GET /delivery/my`, `GET /delivery/{delivery_id}` и завершение через `PATCH /delivery/{delivery_id}/complete`.
5. В терминале gRPC-сервера видны имена вызванных методов и результат (`OK`, `NOT_FOUND` и т. п.).

Формат HTTP-запросов и ограничения ролей описаны в OpenAPI Swagger. Пользовательские данные и меню должны существовать в выбранной локальной БД; не считайте тестовые адреса автоматически созданными в рабочей базе.

## Server Streaming: трекинг

В терминале монолита подпишитесь на существующую доставку от имени её курьера, автора заказа или администратора:

```bash
python -m scripts.track_delivery <delivery_id> --as <email-пользователя>
```

Скрипт печатает текущий статус и каждое замеченное изменение. Поток завершится при финальном статусе (`completed`/`cancelled`) либо при отмене подписки. Статус меняется через HTTP API, например завершением доставки в Swagger. Сервер опрашивает БД с интервалом `DELIVERY_TRACK_POLL_SECONDS` (по умолчанию 1 секунда), поэтому это не push из БД и задержка может составить до интервала опроса.

## Bidirectional Streaming: чат

Откройте два терминала и подключите участников одной доставки:

```bash
python -m scripts.delivery_chat <delivery_id> --as <email-студента>
```

```bash
python -m scripts.delivery_chat <delivery_id> --as <email-курьера>
```

Введите сообщение в одном терминале — оно появится у другого участника. Для чата нужна существующая доставка, а участник должен иметь право видеть её. История последних сообщений хранится в памяти процесса; для нескольких реплик сервиса потребовалось бы общее хранилище/брокер.

## Сетевые ошибки и ограничения безопасности

Unary-вызовы используют `DELIVERY_GRPC_TIMEOUT` (по умолчанию 5 секунд). Недоступность сервера (`UNAVAILABLE`) и превышение дедлайна (`DEADLINE_EXCEEDED`) становятся HTTP 503 в монолите. Повторы включены только для чтений: повтор изменяющего вызова назначения после потери ответа мог бы создать дубликат.

Текущая конфигурация предназначена для локальной учебной демонстрации: gRPC использует insecure channel, а сервер слушает wildcard-интерфейс. Монолит передаёт установленную им личность (`Actor`/metadata), а микросервис доверяет этим данным. **Не публикуйте порт 50051 в недоверенную сеть.** Для production потребуются внутренний сетевой периметр и аутентификация межсервисного вызова, например mTLS или проверяемый сервисом подписанный токен. Также для полной автономности delivery следует перейти на собственную БД и обмен событиями вместо совместной схемы PostgreSQL.

## Проверки

```bash
pytest -q tests/test_delivery_grpc.py
pytest -q
```

Интеграционные тесты проверяют gRPC-сервер, HTTP-маршруты монолита, сетевые ошибки/дедлайны и основные сценарии обоих streaming-методов. В тестах сервер запускается на локальном свободном порту; внешний сервис не нужен.
