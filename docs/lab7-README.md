# Лабораторная работа № 7. Event-driven: RabbitMQ, Saga и DLQ

В ЛР7 монолит публикует события заказа через Transactional Outbox в RabbitMQ. Kitchen и delivery получают собственные копии `OrderPaid` в независимых очередях; повторная доставка сообщения безопасна благодаря inbox (`processed_events`). Delivery consumer создаёт ожидающую доставку без курьера: назначение по-прежнему выполняет курьер вручную для себя или администратор через API.

RabbitMQ используется для межмодульных событий ЛР7. Celery/Redis из ЛР5 остаются отдельным механизмом фоновых чеков и уведомлений, а gRPC из ЛР6 продолжает обслуживать HTTP-сценарии доставки. В этой учебной версии сервис доставки и монолит используют одну PostgreSQL-БД; распределённое владение отдельными базами не заявляется.

## Состав

| Возможность | Реализация |
|---|---|
| Контракт события с `event_id`, типом, временем, payload и `schema_version` | `app/core/events.py` |
| Durable topic exchange и независимые очереди | `app/events/rabbitmq.py` |
| Атомарный переход `processing → paid` и запись `OrderPaid` | `OrderService` + `outbox_events` |
| Publisher confirm и ограниченная публикация batch до 10 событий | отдельный dispatcher |
| Идемпотентная обработка | `processed_events`, уникальная пара consumer/event |
| Ограниченные retry с TTL и DLQ | очереди `.retry.N` и `.dlq` |
| Учёт принятого кухней заказа | таблица `kitchen_orders` |
| Ручное назначение | delivery consumer создаёт `pending`, `courier_id=NULL` |
| Saga-компенсация | `DeliveryFailed` → возврат сохранённой суммы и `OrderCancelled` при разрешённых состояниях |

## Демонстрационная веб-страница

Открой [http://127.0.0.1:8001/lab7](http://127.0.0.1:8001/lab7), войди под учётной записью администратора и используй панель как маршрут защиты по критериям 0–10. Страница обновляет агрегированное состояние каждые 15 секунд, показывает очередь RabbitMQ, outbox/inbox и последние события, а в каждой строке содержит ссылки на исходный код, тесты и этот отчёт. API-сводка доступна только администратору через `GET /lab7/api/status`; RabbitMQ Management credentials остаются на стороне сервера.

Live-индикаторы показывают состояние стенда, но не доказывают транзакционность/идемпотентность/Saga: эти гарантии демонстрируются исходным кодом и тестами. Страница не выполняет повторную публикацию и очистку DLQ.

## Архитектурная схема

```mermaid
flowchart LR
    API[FastAPI / OrderService] -->|одна транзакция| DB[(PostgreSQL: orders + outbox)]
    DISP[Outbox dispatcher] -->|persistent + publisher confirm| EX((sirius_events topic))
    DB --> DISP
    EX -->|order.paid| KQ[[kitchen.order_paid]]
    EX -->|order.paid| DQ[[delivery.order_paid]]
    KQ --> KC[Kitchen consumer]
    DQ --> DC[Delivery consumer]
    KC --> DB
    DC --> DB
    API2[Ручное назначение через delivery API/gRPC] --> DB
    API2 -->|окончательный бизнес-отказ| DB
    DB -->|delivery.failed| EX
    EX -->|delivery.failed| SQ[[orders.delivery_failed]]
    SQ --> SC[Saga consumer]
    SC -->|refund + cancelled + outbox| DB
    EX -->|order.cancelled| CQ[[orders.order_cancelled]]
```

## Локальный запуск

Переменные локальной конфигурации задаются через `.env` (не добавлять реальные секреты в git). Для стандартного Compose RabbitMQ использует учебные credentials из `docker-compose.yml`, доступные только на localhost.

```bash
docker compose up -d db redis rabbitmq
alembic upgrade head
```

В отдельных терминалах запустить dispatcher и независимые consumers:

```bash
python -m scripts.event_dispatcher
python -m scripts.event_consumer kitchen
python -m scripts.event_consumer delivery
python -m scripts.event_consumer saga
python -m scripts.event_consumer cancelled
```

`cancelled` — необязательный audit consumer для очереди `OrderCancelled`; он не изменяет заказ.

Обычный API/gRPC/Celery запуск остаётся описанным в [README ЛР6](lab6-README.md) и [README ЛР5](lab5-README.md). Для обработки событий необходимо, чтобы приложение и отдельные процессы использовали одинаковые `DATABASE_URL` и `RABBITMQ_URL`.

RabbitMQ Management UI: [http://127.0.0.1:15672](http://127.0.0.1:15672). UI предназначен для локального Compose; не открывать management-порт наружу.

## Демонстрационный поток

1. Создать заказ и подтвердить его штатным API. Сервис меняет состояние заказа на `paid` и записывает `OrderPaid` в `outbox_events` той же транзакцией.
2. Dispatcher публикует событие с persistent delivery mode и ждёт broker confirm, после чего проставляет `published_at`.
3. В RabbitMQ показать две независимые очереди `kitchen.order_paid` и `delivery.order_paid`. Kitchen consumer добавляет строку в `kitchen_orders`; delivery consumer добавляет `pending`-доставку без курьера.
4. Повторно доставить то же сообщение с тем же `event_id`: inbox обеспечивает однократный эффект отдельно для каждого consumer.
5. Назначить курьера обычным endpoint `delivery/assign`. Событие оплаты само по себе курьера не назначает.
6. Окончательный бизнес-отказ при попытке назначения занятому/заблокированному курьеру создаёт `DeliveryFailed`. Saga возвращает сохранённую `total_cost` и отменяет только всё ещё оплаченный заказ с отсутствующей или незанятой pending-доставкой. Если доставка уже назначена или заказ сменил статус, возврата нет.

Для retry/DLQ можно проверить отдельные очереди `*.retry.1`, `*.retry.2`, `*.dlq`. Повторы выполняются с TTL-задержкой; после лимита сообщение отправляется в соответствующую DLQ. DLQ не подключена к рабочему consumer автоматически: сначала inspect, исправить причину, затем выполнить контролируемый replay вручную. Не публиковать ядовитые сообщения обратно циклически.

## Схема БД и миграции

Миграция `2b41c9d20f7a_lab7_event_infrastructure` создаёт `outbox_events`, `processed_events`, `kitchen_orders` и уникальность `deliveries.order_id`; следующая `9d5c04321eff` выравнивает индекс уникальности Outbox с ORM-метаданными. Перед применением первой миграции на существующей БД необходимо убедиться, что у заказа нет нескольких строк deliveries: наличие дублей нарушит создание unique constraint. Миграции применяются поверх текущих данных; не удалять Docker volume и не пересоздавать таблицы.

## Проверки

```bash
pytest -q tests/test_events.py tests/test_orders_service.py tests/test_delivery_service.py tests/test_api.py
pytest -q
alembic check
```

Интеграционный end-to-end требует локальных `db` и `rabbitmq`; обычные unit/API-тесты не должны зависеть от запущенного брокера.
