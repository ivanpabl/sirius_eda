# Лабораторная работа № 9. Observability

## Realtime-трекинг доставки — трек B

- WebSocket endpoint: `WS /ws/orders/{order_id}` с JWT и проверкой владельца/курьера/администратора.
- Redis Pub/Sub межпроцессная доставка: [ADR и схема](delivery-realtime-adr.md).
- Демо и запуск двух локальных API-реплик: [инструкция](delivery-realtime-demo.md); браузерная страница — `/delivery` в `frontend-lab9`.
- Фокусные проверки: `python -m pytest -q tests/test_delivery_realtime.py tests/test_delivery_service.py tests/test_delivery_grpc.py`.

## Реализовано

| Требование | Реализация |
|---|---|
| Correlation ID | HTTP middleware принимает безопасный `X-Correlation-ID` или создаёт UUID; возвращает его в response header |
| Сквозная связь HTTP → событие → RabbitMQ → consumer | `OrderPaid` сохраняет `correlation_id` отдельно от `event_id`; publisher кладёт значение в AMQP `correlation_id` и header; consumers привязывают его к структурированным логам |
| JSON-логи | FastAPI, dispatcher, consumers и gRPC delivery пишут JSON в stdout |
| Метрики приложения | `/metrics`: HTTP request count/latency и counters публикаций/обработок/ошибок событий |
| Prometheus | Локальный scrape FastAPI и RabbitMQ Prometheus plugin |
| Grafana | Provisioned Prometheus datasource и дашборд HTTP, RabbitMQ queues/consumers, событий |
| Frontend ЛР9 | Интегрированный из Downloads ZIP дизайн-кит, адаптированный как `/observability` с локальными ссылками на Grafana/Prometheus/API metrics; подробности в [`frontend-lab9/README.md`](../frontend-lab9/README.md) |

## Локальный запуск

Из корня репозитория. Не удаляйте volumes: команды сохраняют данные существующих сервисов.

```bash
docker compose up -d db redis rabbitmq prometheus grafana
alembic upgrade head
```

Запустите процессы API, gRPC, dispatcher и consumers в отдельных терминалах, используя одинаковые локальные `DATABASE_URL`/`RABBITMQ_URL`:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8001
python delivery_server.py
python -m scripts.event_dispatcher
python -m scripts.event_consumer kitchen
python -m scripts.event_consumer delivery
python -m scripts.event_consumer saga
python -m scripts.event_consumer cancelled
```

В этой среде локальная БД доступна на `127.0.0.1:5433`; в другом окружении используйте настроенный адрес. Все опубликованные web-порты привязаны к loopback. Для ZIP frontend запустите во втором терминале: `cd frontend-lab9 && npm install && cp .env.example .env.local && npm run dev -- --hostname 127.0.0.1 --port 3100`; откройте [http://127.0.0.1:3100/observability](http://127.0.0.1:3100/observability). Frontend, Grafana и Prometheus используют разные порты.

- Prometheus: [http://127.0.0.1:9090](http://127.0.0.1:9090), targets: `/targets`
- Grafana: [http://127.0.0.1:3000](http://127.0.0.1:3000), локальный учебный вход `admin` / `admin`; затем смените пароль при необходимости
- Метрики FastAPI: `http://127.0.0.1:8001/metrics`
- Метрики RabbitMQ: `http://127.0.0.1:15692/metrics`

RabbitMQ plugin активируется конфигурацией `monitoring/rabbitmq/enabled_plugins`. При первом изменении конфигурации существующему контейнеру может потребоваться обычный restart/recreate service; существующий volume БД не удалять.

## Сквозная проверка заказа

1. Создайте заказ обычным публичным API и подтвердите его через `POST /kitchen/orders/{id}/confirm`, передав заголовок `X-Correlation-ID: lab9-order-42`.
2. В ответе должен вернуться тот же `X-Correlation-ID`.
3. В JSON stdout монолита найдите `correlation_id` и событие `OrderPaid`.
4. Dispatcher публикует Outbox-событие в RabbitMQ с тем же correlation id; kitchen и delivery consumers обрабатывают собственные копии. Их JSON-логи содержат одинаковый `correlation_id`, но отдельные `consumer` и один `event_id`.
5. На `/metrics` найдите `sirius_http_requests_total`, `sirius_http_request_duration_seconds`, `sirius_events_published_total`, `sirius_events_processed_total`. В Grafana выберите дашборд **Sirius Food · Lab 9 Observability**.

Для создания заказа требуется bearer token студента; подтверждение требует cook/admin. Не передавайте токены и пароли в shell history при демонстрации.

Пример проверки middleware на публичном endpoint без аутентификации:

```bash
curl -i -H 'X-Correlation-ID: lab9-check-42' http://127.0.0.1:8001/menu/items
```

Проверьте response header `X-Correlation-ID` и JSON-лог `http_request`. Без заголовка приложение генерирует UUID. Небезопасный/слишком длинный входной ID заменяется UUID.

## Панели Grafana

- HTTP request rate по маршрутам, методам и кодам ответа.
- p95 HTTP latency.
- RabbitMQ глубина очередей и количество consumers.
- Счётчики опубликованных и обработанных событий по типу/consumer.

`event_id` уникально идентифицирует доставляемое событие, а `correlation_id` связывает связанные операции для расследования; это разные идентификаторы.

## Тестирование

```bash
.venv/bin/pytest tests/test_events.py tests/test_lab7_dashboard.py -q
.venv/bin/pytest -q
```

Для уровней 9–10: Sentry и OpenTelemetry требуют дополнительной локальной либо явно настроенной пользователем среды. Внешняя отправка ошибок и трассировок по умолчанию не включена.
