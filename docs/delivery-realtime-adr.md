# ADR: realtime-отслеживание доставки

## Статус

Принято для локального учебного проекта.

## Решение

Клиент подключается к FastAPI по WebSocket `/ws/orders/{order_id}`. API проверяет access JWT, находит доставку по `order_id` и применяет те же правила доступа, что и REST. Начальный статус отправляется сразу. Дальнейшие статусы читаются из Redis Pub/Sub канала `delivery:status:{delivery_id}`. Любой процесс, который зафиксировал изменение доставки, публикует событие в этот канал; поэтому WebSocket на одной API-реплике получает событие от другой.

## Почему Pub/Sub

Redis уже используется проектом, а Pub/Sub даёт простую межпроцессную доставку без привязки клиента к конкретной API-реплике. RabbitMQ остаётся для надёжных бизнес-событий и очередей: Pub/Sub не хранит сообщения, поэтому отключённый потребитель пропустит промежуточное событие. Клиент может получить актуальное состояние повторным подключением.

## Поток

```mermaid
sequenceDiagram
    participant B as Браузер
    participant A as API-реплика A
    participant R as Redis Pub/Sub
    participant D as Delivery gRPC service
    participant C as API-реплика B / command

    B->>A: WebSocket + access JWT + order_id
    A->>D: GetDelivery(actor, delivery_id)
    D-->>A: delivery + ownership check
    A->>R: SUBSCRIBE delivery:status:{delivery_id}
    A-->>B: начальный статус
    C->>D: CompleteDelivery
    D->>D: commit изменения в БД
    D->>R: PUBLISH status event
    R-->>A: status event
    A-->>B: новый статус
    B-xA: disconnect
    A->>R: UNSUBSCRIBE / cleanup
```

## Компромиссы и ограничения

- Pub/Sub — best effort, не event log и не очередь гарантированной доставки.
- Подписка очищается при disconnect; активный счётчик WebSocket не заменяет rate limit попыток подключения.
- JWT передаётся в query string только как браузерный fallback, поскольку браузерный WebSocket API не позволяет задать Authorization header. Не включайте query string в access logs и используйте только короткоживущие access tokens.
- Текущий учебный микросервис использует PostgreSQL, общий с монолитом; эта схема не претендует на отдельное владение базой.
