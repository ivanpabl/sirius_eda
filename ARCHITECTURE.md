# Архитектура приложения «Сириус.Еда»

> Документ описывает базовую архитектуру после лабораторной № 2. Последующие изменения
> описаны в отчётах: безопасность — [№ 3](docs/lab3-README.md), кеш меню — [№ 4](docs/lab4-README.md),
> Celery — [№ 5](docs/lab5-README.md), gRPC-микросервис доставки — [№ 6](docs/lab6-README.md),
> RabbitMQ, Outbox и Saga — [№ 7](docs/lab7-README.md). Репозитории доставки и монолита
> пока используют общую PostgreSQL-БД.

Документ описывает устройство приложения после рефакторинга: из каких частей оно
состоит, что умеет каждый эндпоинт и как данные проходят от HTTP-запроса до базы
данных и обратно.

---

## 1. Назначение и предметная область

«Сириус.Еда» — бэкенд студенческой столовой. Студент регистрируется, пополняет
внутренний баланс и заказывает блюда из меню. Стоимость заказа списывается с баланса.
Оплаченный заказ передаётся курьеру, который его доставляет.

| Понятие | Сущность | Таблица |
|---|---|---|
| Пользователь (студент или курьер) | `User` | `users` |
| Блюдо в меню | `MenuItem` | `menu_items` |
| Заказ | `Order` | `orders` |
| Доставка | `Delivery` | `deliveries` |

## 2. Технологический стек

| Назначение | Технология |
|---|---|
| Язык | Python 3.11+ |
| Веб-фреймворк, OpenAPI/Swagger | FastAPI + Uvicorn (ASGI) |
| Валидация входных данных | Pydantic v2 (`EmailStr` через `email-validator`) |
| ORM и доступ к БД | SQLAlchemy 2.x, драйвер `psycopg2` |
| СУБД | PostgreSQL 15 (Docker) |
| Redis | rate limiting (лабораторная № 3), кеш меню Cache-Aside (№ 4), брокер Celery (№ 5) |
| Фоновые задачи | Celery: воркер, Beat, мониторинг Flower (лабораторная № 5) |
| Межсервисное взаимодействие | gRPC + Protocol Buffers: микросервис доставки (лабораторная № 6) |
| Тесты | pytest, `fastapi.testclient`, SQLite в памяти |

## 3. Архитектурный стиль

### 3.1. Модульный монолит

Приложение — один процесс и одна база данных, но код разбит на четыре независимых
модуля предметной области: `users`, `menu`, `orders`, `delivery`. Каждый модуль
подключается в `main.py` как отдельный `APIRouter` со своим URL-префиксом.

### 3.2. Clean Architecture внутри модуля

Каждый модуль разделён на три слоя. Общие для всех модулей части вынесены в `app/core`,
`app/api` и `app/infrastructure`.

```mermaid
flowchart TB
    subgraph L4["Круг 4. Frameworks & Drivers"]
        direction TB
        FastAPI["FastAPI / Uvicorn"]
        Router["modules/*/router.py"]
        Errors["api/errors.py"]
        Schemas["schemas.py (Pydantic)"]
        Container["container.py (composition root)"]
        DB[("PostgreSQL / SQLAlchemy engine")]
    end
    subgraph L3["Круг 3. Interface Adapters"]
        Repo["modules/*/repository.py<br/>SqlAlchemy…Repository / InMemory…Repository"]
        Mappers["infrastructure/mappers.py"]
        Memory["infrastructure/memory.py"]
        Models["models.py, database.py"]
    end
    subgraph L12["Круги 1–2. Entities + Use Cases"]
        Service["modules/*/service.py"]
        Port["…Repository (ABC) — порт"]
        Entities["core/entities.py"]
        Exc["core/exceptions.py"]
    end

    Router --> Service
    Router --> Errors
    Router --> Schemas
    Router --> Container
    Container --> Repo
    Container --> Service
    Service --> Port
    Service --> Entities
    Service --> Exc
    Repo -. реализует .-> Port
    Repo --> Mappers
    Repo --> Models
    Repo --> Memory
    Models --> DB
```

**Правило зависимостей.** Стрелки «импортирует» направлены только внутрь.
`service.py` знает лишь доменные сущности, доменные исключения и абстрактный интерфейс
репозитория. Он не импортирует `fastapi`, `sqlalchemy`, `app.models` и `app.database`,
и это проверяет `tests/test_architecture.py`.

**Инверсия зависимостей.** Интерфейс репозитория (`OrderRepository(ABC)` и т. п.)
описывает то, что нужно сервису. Конкретные реализации его наследуют. Сервис получает
реализацию через конструктор, а выбирает её только `container.py`.

> Оговорка: по требованию методички ABC-интерфейс и его реализации лежат в одном файле
> `repository.py`. Поэтому при импорте интерфейса Python загружает и модуль с SQLAlchemy,
> хотя в тексте `service.py` импортов фреймворков нет. Если вынести ABC в отдельный
> файл (например, `ports.py`), граница станет строгой и на уровне загрузки модулей.

## 4. Структура каталогов

```text
lab2/
├── app/
│   ├── main.py                   # создание FastAPI, подключение роутеров, create_all
│   ├── container.py              # composition root: сессия БД, выбор репозиториев, сборка сервисов
│   ├── database.py               # engine (echo=True), SessionLocal, Base, get_db()
│   ├── models.py                 # ORM-модели SQLAlchemy (таблицы)
│   ├── schemas.py                # Pydantic-схемы входных данных
│   ├── core/
│   │   ├── entities.py           # dataclass-сущности User, MenuItem, Order, Delivery; статусы
│   │   └── exceptions.py         # DomainError и подклассы
│   ├── api/
│   │   └── errors.py             # DomainError → HTTPException (404/403/400)
│   ├── infrastructure/
│   │   ├── mappers.py            # ORM-строка → доменная сущность
│   │   └── memory.py             # InMemoryStorage — «база данных» в памяти
│   └── modules/
│       ├── users/     router.py · service.py · repository.py
│       ├── menu/      router.py · service.py · repository.py
│       ├── orders/    router.py · service.py · repository.py
│       └── delivery/  router.py · service.py · repository.py
├── tests/                        # unit-, архитектурные и API-тесты
├── docker-compose.yml            # postgres:15, redis:7
├── requirements.txt
└── pytest.ini
```

## 5. Компоненты

### 5.1. Доменное ядро (`app/core`)

**`entities.py`** — обычные dataclass-объекты без зависимостей:

| Сущность | Поля |
|---|---|
| `User` | `id`, `email`, `phone`, `balance=0.0`, `is_blocked=False` |
| `MenuItem` | `id`, `name`, `price`, `is_available=True` |
| `Order` | `id`, `user_id`, `item_id`, `quantity`, `status="processing"` |
| `Delivery` | `id`, `order_id`, `courier_id`, `status="pending"` |

Константы статусов:
`OrderStatus` = `processing | paid | delivered`,
`DeliveryStatus` = `pending | in_progress | completed | cancelled`.

**`exceptions.py`** — иерархия ошибок предметной области:

```text
ValueError
└── DomainError(message)
    ├── NotFoundError          → HTTP 404
    ├── AccessDeniedError      → HTTP 403
    └── BusinessRuleViolation  → HTTP 400
```

`DomainError` наследуется от `ValueError`, поэтому код в стиле методички
(`except ValueError`) тоже работает.

### 5.2. Транспортный слой

- **`modules/*/router.py`** принимает запрос, выполняет техническую валидацию,
  получает готовый сервис через `Depends(get_*_service)`, вызывает метод сервиса,
  ловит `DomainError` и собирает JSON-ответ. SQL и бизнес-правил здесь нет.
- **`schemas.py`** — Pydantic-модели тела запроса: `UserCreate`, `MenuItemCreate`,
  `MenuItemUpdate`, `OrderCreate`, `DeliveryAssign`. Ошибка типов или формата
  приводит к автоматическому ответу 422 ещё до вызова обработчика.
- **`api/errors.py`** — функция `to_http_exception(error)` подбирает HTTP-статус по
  классу исключения и кладёт `error.message` в `detail`.

### 5.3. Слой бизнес-логики (`modules/*/service.py`)

| Сервис | Методы |
|---|---|
| `UserService` | `register(email, phone) -> User`, `top_up_balance(user_id, amount) -> float` |
| `MenuService` | `create_item(name, price) -> MenuItem`, `update_item(item_id, name?, price?, is_available?) -> MenuItem` |
| `OrderService` | `create_order(user_id, item_id, quantity) -> int` |
| `DeliveryService` | `assign_courier(order_id, courier_id) -> int`, `complete_delivery(delivery_id) -> None` |

Каждый сервис получает репозиторий в конструкторе и хранит его в `self.repository`.

### 5.4. Инфраструктурный слой (`modules/*/repository.py`, `app/infrastructure`)

В каждом модуле есть три класса:

| Модуль | Интерфейс (ABC) | PostgreSQL | Память |
|---|---|---|---|
| users | `UserRepository` | `SqlAlchemyUserRepository` | `InMemoryUserRepository` |
| menu | `MenuRepository` | `SqlAlchemyMenuRepository` | `InMemoryMenuRepository` |
| orders | `OrderRepository` | `SqlAlchemyOrderRepository` | `InMemoryOrderRepository` |
| delivery | `DeliveryRepository` | `SqlAlchemyDeliveryRepository` | `InMemoryDeliveryRepository` |

Для меню есть четвёртая реализация — `CachedMenuRepository`: декоратор поверх любой
из двух, добавляющий кеш Redis (Cache-Aside). Подробнее — в README лабораторной № 4.

Методы интерфейсов:

- `UserRepository`: `get_by_id`, `get_by_email`, `add(email, phone)`, `update_balance(user_id, new_balance)`;
- `MenuRepository`: `get_by_id`, `get_by_name`, `add(name, price)`, `update(item)`;
- `OrderRepository`: `get_user_by_id`, `get_menu_item_by_id`, `update_user_balance`, `save_order`, `commit`;
- `DeliveryRepository`: `get_order_by_id`, `get_user_by_id`, `get_delivery_by_id`,
  `find_courier_delivery(courier_id, status)`, `add_delivery`, `update_delivery_status`,
  `update_order_status`, `commit`.

Как устроены реализации:

- **SQLAlchemy.** Методы выполняют `db.query(...)`, `db.get(...)`, `add`, `flush` и
  `commit` и возвращают не ORM-объекты, а доменные сущности, полученные через
  `infrastructure/mappers.py`. Поэтому сервис не может изменить строку в БД в обход
  репозитория.
- **In-memory.** Все реализации работают с одним объектом `InMemoryStorage`: словари
  `users`, `menu_items`, `orders`, `deliveries` и счётчики id. Наружу отдаются копии
  сущностей, поэтому их изменение без вызова метода репозитория ничего не меняет в
  хранилище, как и в настоящей СУБД. Метод `commit()` здесь ничего не делает.

### 5.5. Composition root (`container.py`) и точка входа (`main.py`)

```text
get_session()             → Session из get_db()        (REPOSITORY_BACKEND=postgres, по умолчанию)
                          → None                       (REPOSITORY_BACKEND=memory)
get_<x>_repository(db)    → SqlAlchemy<X>Repository(db) | InMemory<X>Repository(memory_storage)
get_<x>_service(repo)     → <X>Service(repo)
```

- FastAPI кэширует зависимости в пределах одного запроса, поэтому на запрос
  открывается ровно одна сессия БД, а после ответа `get_db()` её закрывает (`finally: db.close()`).
- `memory_storage` — один объект на весь процесс, поэтому в режиме `memory` данные
  хранятся, пока работает сервер.
- `main.py` вызывает `Base.metadata.create_all()` только для PostgreSQL, создаёт `FastAPI`
  и подключает роутеры с префиксами `/users`, `/menu`, `/orders`, `/delivery`.

### 5.6. Конфигурация

| Переменная окружения | По умолчанию | Назначение |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg2://sirius:sirius@localhost:5432/sirius_food` | строка подключения SQLAlchemy |
| `REPOSITORY_BACKEND` | `postgres` | `postgres` или `memory` — выбор реализации репозиториев |

## 6. Модель данных

```mermaid
erDiagram
    users ||--o{ orders : "user_id"
    menu_items ||--o{ orders : "item_id"
    orders ||--o{ deliveries : "order_id"
    users ||--o{ deliveries : "courier_id"

    users {
        int id PK
        string email "UNIQUE, NOT NULL"
        string phone "NULL"
        float balance "default 0.0"
        bool is_blocked "default false"
    }
    menu_items {
        int id PK
        string name "NOT NULL"
        float price "NOT NULL"
        bool is_available "default true"
    }
    orders {
        int id PK
        int user_id FK
        int item_id FK
        int quantity "NOT NULL"
        string status "default processing"
    }
    deliveries {
        int id PK
        int order_id FK
        int courier_id FK "NULL"
        string status "default pending"
    }
```

Курьер — это обычная запись в `users`. Отдельной роли у него нет.

### Жизненный цикл статусов

```mermaid
stateDiagram-v2
    direction LR
    state "Заказ" as O {
        [*] --> processing : POST /orders/create
        processing --> paid : (эндпоинта нет — только вручную в БД)
        paid --> delivered : PATCH /delivery/{id}/complete
    }
```

```mermaid
stateDiagram-v2
    direction LR
    state "Доставка" as D {
        [*] --> in_progress : POST /delivery/assign
        in_progress --> completed : PATCH /delivery/{id}/complete
        pending --> completed : complete
        cancelled --> [*] : завершить нельзя
        completed --> [*] : повторно завершить нельзя
    }
```

## 7. Функционал (API)

Все ошибки возвращаются в формате FastAPI: `{"detail": "<сообщение>"}`.
Ошибки Pydantic (неверный тип, некорректный email, нет обязательного поля) дают **422**.

### 7.1. Пользователи (`/users`)

#### `POST /users/register` — регистрация

- **Тело:** `{"email": "student@sirius.ru", "phone": "+79991234567"}`, поле `phone` необязательно.
- **Техническая валидация:**
  - `email` должен быть корректным адресом (Pydantic `EmailStr`), иначе 422;
  - если `phone` передан, в нём должно быть не меньше 10 символов, иначе
    400 «Некорректный формат номера телефона».
- **Бизнес-правило:** email уникален, иначе 400 «Пользователь с таким email уже зарегистрирован».
- **Результат:** пользователь создаётся с балансом `0.0` и `is_blocked = false`.
- **Ответ 200:** `{"status": "success", "user_id": 1, "email": "student@sirius.ru"}`.
- **SQL:** `SELECT … WHERE email=?`, затем `INSERT INTO users`, `COMMIT`.

#### `POST /users/{user_id}/topup?amount=<число>` — пополнение баланса

- `amount` передаётся в query-строке, а не в теле.
- **Техническая валидация:** `amount > 0`, иначе 400 «Сумма пополнения должна быть положительной».
- **Бизнес-правила, по порядку:**
  1. пользователь существует, иначе 404 «Пользователь не найден»;
  2. пользователь не заблокирован, иначе 403 «Пользователь заблокирован. Пополнение невозможно»;
  3. `amount ≤ 50000`, иначе 400 «Максимальная сумма пополнения — 50000 рублей».
- **Ответ 200:** `{"status": "success", "new_balance": 1000.0}`.
- **SQL:** `SELECT`, затем `UPDATE users SET balance`, `COMMIT`.

### 7.2. Меню (`/menu`)

#### `POST /menu/items` — добавление блюда

- **Тело:** `{"name": "Плов", "price": 250}`.
- **Техническая валидация:**
  - `price > 0`, иначе 400 «Цена должна быть положительной»;
  - `len(name) ≥ 2`, иначе 400 «Название блюда слишком короткое».
- **Бизнес-правило:** название уникально, иначе 400 «Блюдо с таким названием уже существует».
- **Результат:** блюдо создаётся с `is_available = true`.
- **Ответ 200:** `{"status": "success", "item_id": 1}`.

#### `PATCH /menu/items/{item_id}` — частичное обновление блюда

- **Тело:** любое подмножество полей `{"name", "price", "is_available"}`.
- **Техническая валидация:** если передан `price`, он должен быть > 0, иначе 400.
- **Бизнес-правило:** блюдо существует, иначе 404 «Блюдо не найдено».
- **Результат:** меняются только переданные поля. Уникальность нового названия
  не проверяется, как и в MVP.
- **Ответ 200:** `{"status": "success", "item_id": 1}`.

### 7.3. Заказы (`/orders`)

#### `POST /orders/create` — оформление заказа

- **Тело:** `{"user_id": 1, "item_id": 1, "quantity": 2}`.
- **Техническая валидация:** `quantity > 0`, иначе 400 «Количество должно быть больше нуля».
- **Бизнес-правила, по порядку:**
  1. пользователь существует, иначе 404 «Пользователь не найден»;
  2. блюдо существует, иначе 404 «Блюдо не найдено»;
  3. блюдо доступно (`is_available`), иначе 400 «Блюдо недоступно»;
  4. `balance ≥ price × quantity`, иначе 400 «Недостаточно средств на балансе студента».
- **Результат:** с баланса списывается `price × quantity` и создаётся заказ со статусом
  `processing`. Обе операции выполняются в **одной транзакции**.
- **Ответ 200:** `{"status": "success", "order_id": 1}`.
- **SQL:** `SELECT users`, `SELECT menu_items`, затем `UPDATE users SET balance`,
  `INSERT INTO orders … RETURNING id`, `COMMIT`.

Заблокированный пользователь может сделать заказ: это правило из MVP сохранено.

### 7.4. Доставка (`/delivery`)

#### `POST /delivery/assign` — назначение курьера

- **Тело:** `{"order_id": 1, "courier_id": 2}`.
- **Бизнес-правила, по порядку:**
  1. заказ существует, иначе 404 «Заказ не найден»;
  2. заказ в статусе `paid`, иначе 400 «Курьера можно назначить только на оплаченный заказ»;
  3. курьер существует, иначе 404 «Курьер не найден»;
  4. курьер не заблокирован, иначе 403 «Курьер заблокирован и не может быть назначен»;
  5. у курьера нет доставки в статусе `in_progress`, иначе 400 «У курьера уже есть активная доставка».
- **Результат:** создаётся доставка со статусом `in_progress`.
- **Ответ 200:** `{"status": "success", "delivery_id": 1}`.

#### `PATCH /delivery/{delivery_id}/complete` — завершение доставки

- **Бизнес-правила:**
  1. доставка существует, иначе 404 «Доставка не найдена»;
  2. доставка не `completed`, иначе 400 «Доставка уже завершена»;
  3. доставка не `cancelled`, иначе 400 «Отменённую доставку нельзя завершить».
- **Результат:** доставка переходит в `completed`, связанный заказ — в `delivered`.
  Оба изменения фиксируются одной транзакцией.
- **Ответ 200:** `{"status": "success"}`.

### 7.5. Сводная таблица эндпоинтов

| Метод | Путь | Сервис.метод | Успех | Ошибки |
|---|---|---|---|---|
| POST | `/users/register` | `UserService.register` | `user_id`, `email` | 400, 422 |
| POST | `/users/{id}/topup` | `UserService.top_up_balance` | `new_balance` | 400, 403, 404, 422 |
| POST | `/menu/items` | `MenuService.create_item` | `item_id` | 400, 422 |
| PATCH | `/menu/items/{id}` | `MenuService.update_item` | `item_id` | 400, 404, 422 |
| POST | `/orders/create` | `OrderService.create_order` | `order_id` | 400, 404, 422 |
| POST | `/delivery/assign` | `DeliveryService.assign_courier` | `delivery_id` | 400, 403, 404, 422 |
| PATCH | `/delivery/{id}/complete` | `DeliveryService.complete_delivery` | — | 400, 404, 422 |

## 8. Поток данных

### 8.1. Общий цикл обработки любого запроса

```mermaid
flowchart TD
    A[HTTP-запрос] --> B{Pydantic:<br/>типы и формат}
    B -- ошибка --> E422[422 Unprocessable Entity]
    B -- ok --> C[DI: container.py<br/>get_session → get_repository → get_service]
    C --> D{router.py:<br/>техническая валидация}
    D -- ошибка --> E400[HTTPException 400]
    D -- ok --> S["service.метод(примитивы)"]
    S --> R[repository: чтение]
    R --> M[(БД / память)]
    M --> R
    R -- доменные сущности --> S
    S --> BR{бизнес-правила}
    BR -- нарушено --> DE[raise DomainError]
    DE --> T[router: to_http_exception] --> EH[404 / 403 / 400]
    BR -- ok --> W[repository: запись + commit]
    W --> M
    W -- id / сущность --> S
    S -- результат --> J[router: собирает dict]
    J --> OK[200 JSON]
    OK --> Z[get_db: session.close]
    EH --> Z
    E400 --> Z
```

Формы данных по пути запроса:

| Этап | Представление данных |
|---|---|
| Сеть → FastAPI | JSON / query-строка |
| FastAPI → router | Pydantic-объект (`OrderCreate`) или примитивы (`user_id: int`, `amount: float`) |
| router → service | только примитивы (`int`, `str`, `float`, `bool`) — сервис не знает о Pydantic |
| service ↔ repository | доменные сущности (`User`, `MenuItem`, …) и примитивы |
| repository ↔ СУБД | ORM-модели SQLAlchemy → SQL; в памяти — копии dataclass |
| service → router | `int` (id), `float` (баланс), сущность или `None` |
| router → клиент | `dict` → JSON |
| ошибки | `DomainError` → `HTTPException` → `{"detail": …}` |

### 8.2. Оформление заказа (`POST /orders/create`)

```mermaid
sequenceDiagram
    autonumber
    participant C as Клиент
    participant F as FastAPI
    participant DI as container.py
    participant R as orders/router.py
    participant S as OrderService
    participant Repo as SqlAlchemyOrderRepository
    participant DB as PostgreSQL

    C->>F: POST /orders/create {"user_id":1,"item_id":1,"quantity":2}
    F->>F: OrderCreate (Pydantic), иначе 422
    F->>DI: get_session() → Session
    DI->>DI: get_order_repository(db) → SqlAlchemyOrderRepository(db)
    DI->>DI: get_order_service(repo) → OrderService(repo)
    F->>R: create_order(payload, service)
    R->>R: quantity > 0 ? иначе 400
    R->>S: create_order(1, 1, 2)
    S->>Repo: get_user_by_id(1)
    Repo->>DB: SELECT … FROM users WHERE id=1
    DB-->>Repo: строка
    Repo-->>S: User(id=1, balance=1000.0, …)
    S->>Repo: get_menu_item_by_id(1)
    Repo->>DB: SELECT … FROM menu_items WHERE id=1
    Repo-->>S: MenuItem(price=250, is_available=True)
    S->>S: is_available? 250×2=500 ≤ 1000?
    S->>Repo: update_user_balance(1, 500.0)
    Note right of Repo: изменение в сессии,<br/>без commit
    S->>Repo: save_order(1, 1, 2)
    Repo->>DB: UPDATE users SET balance=500<br/>INSERT INTO orders … RETURNING id (flush)
    Repo-->>S: 1
    S->>Repo: commit()
    Repo->>DB: COMMIT
    S-->>R: 1
    R-->>C: 200 {"status":"success","order_id":1}
    F->>DB: session.close()
```

Если любое бизнес-правило нарушено, исключение возникает **до** первой записи.
Сессия закрывается без `commit`, и в базе ничего не меняется. Если исключение
возникнет между `flush` и `commit`, сессия откатит и `UPDATE`, и `INSERT`, так что
списания без заказа быть не может.

### 8.3. Регистрация и пополнение

```mermaid
sequenceDiagram
    participant C as Клиент
    participant R as users/router.py
    participant S as UserService
    participant Repo as UserRepository
    participant DB as БД

    C->>R: POST /users/register {email, phone}
    R->>R: EmailStr (422), len(phone) ≥ 10 (400)
    R->>S: register(email, phone)
    S->>Repo: get_by_email(email)
    Repo->>DB: SELECT
    alt email уже занят
        S-->>R: BusinessRuleViolation
        R-->>C: 400
    else свободен
        S->>Repo: add(email, phone)
        Repo->>DB: INSERT + COMMIT
        Repo-->>S: User
        R-->>C: 200 {user_id, email}
    end

    C->>R: POST /users/1/topup?amount=1000
    R->>R: amount > 0 (400)
    R->>S: top_up_balance(1, 1000)
    S->>Repo: get_by_id(1)
    S->>S: существует (404)? не заблокирован (403)? ≤ 50000 (400)?
    S->>Repo: update_balance(1, balance + 1000)
    Repo->>DB: UPDATE + COMMIT
    R-->>C: 200 {new_balance}
```

### 8.4. Меню

```text
POST /menu/items   → router: price>0, len(name)≥2 → MenuService.create_item
                     → get_by_name (уникальность) → add → INSERT+COMMIT → {item_id}
PATCH /menu/items/ → router: price>0 если передан → MenuService.update_item
                     → get_by_id (404) → изменяет копию сущности → update(item) → UPDATE+COMMIT
```

### 8.5. Доставка

```mermaid
sequenceDiagram
    participant C as Клиент
    participant R as delivery/router.py
    participant S as DeliveryService
    participant Repo as DeliveryRepository
    participant DB as БД

    C->>R: POST /delivery/assign {order_id, courier_id}
    R->>S: assign_courier(order_id, courier_id)
    S->>Repo: get_order_by_id → 404 / status≠paid → 400
    S->>Repo: get_user_by_id(courier) → 404 / is_blocked → 403
    S->>Repo: find_courier_delivery(courier, in_progress) → 400
    S->>Repo: add_delivery(order, courier, in_progress)
    Repo->>DB: INSERT + COMMIT
    R-->>C: 200 {delivery_id}

    C->>R: PATCH /delivery/{id}/complete
    R->>S: complete_delivery(id)
    S->>Repo: get_delivery_by_id → 404 / completed → 400 / cancelled → 400
    S->>Repo: update_delivery_status(id, completed)
    S->>Repo: get_order_by_id → update_order_status(order, delivered)
    S->>Repo: commit()
    Repo->>DB: UPDATE deliveries, UPDATE orders, COMMIT
    R-->>C: 200 {"status":"success"}
```

### 8.6. Поток ошибок

```text
service:   raise NotFoundError("Пользователь не найден")
router:    except DomainError as e: raise to_http_exception(e)
errors.py: NotFoundError → 404, AccessDeniedError → 403, BusinessRuleViolation → 400
FastAPI:   HTTPException → {"detail": "Пользователь не найден"}, status 404
```

Порядок проверок всегда одинаковый:

1. Pydantic (422);
2. техническая валидация в роутере (400);
3. бизнес-правила в сервисе (404/403/400).

Любое другое исключение (например, недоступная БД) FastAPI превращает в 500.

### 8.7. Транзакции

| Операция | Транзакций | Что входит |
|---|---|---|
| register, topup, create menu item, update menu item, assign courier | 1 | одна запись + COMMIT внутри метода репозитория |
| create order | 1 | UPDATE баланса + INSERT заказа, COMMIT вызывает сервис через `repository.commit()` |
| complete delivery | 1 | UPDATE доставки + UPDATE заказа, COMMIT через `repository.commit()` |

## 9. Режимы хранения и подмена реализаций

```mermaid
flowchart LR
    Router[router.py] --> Service[service.py]
    Service --> ABC[[…Repository ABC]]
    ABC -.-> PG[SqlAlchemy…Repository] --> Postgres[(PostgreSQL)]
    ABC -.-> MEM[InMemory…Repository] --> Store[(InMemoryStorage)]
    ABC -.-> SQLITE[SqlAlchemy…Repository] --> Lite[(SQLite — в тестах)]
    ABC -.-> MOCK[Mock spec=…Repository — в unit-тестах]
```

- `uvicorn app.main:app` — PostgreSQL.
- `REPOSITORY_BACKEND=memory uvicorn app.main:app` — хранение в памяти, СУБД не нужна.
- `DATABASE_URL=sqlite:///./dev.db uvicorn app.main:app` — те же SQLAlchemy-репозитории
  на SQLite.
- В тестах реализации подменяются через `app.dependency_overrides`.

Во всех случаях `service.py` и `router.py` не меняются.

## 10. Тестирование

| Файл | Что проверяет | СУБД |
|---|---|---|
| `test_orders_service.py` | правила заказа, отсутствие побочных эффектов при ошибке, работа с `Mock` | нет |
| `test_users_service.py` | регистрация, уникальность email, лимит и блокировка при пополнении | нет |
| `test_menu_service.py` | уникальность названия, частичное обновление | нет |
| `test_delivery_service.py` | переходы статусов, одна активная доставка на курьера | нет |
| `test_architecture.py` | три файла в каждом модуле; в `service.py` нет fastapi/sqlalchemy/models; `router.py` не обращается к БД | нет |
| `test_api.py` | все эндпоинты по HTTP, каждый сценарий на двух реализациях (SQLAlchemy+SQLite и in-memory) | SQLite в памяти |

Всего 52 теста, все проходят. Запуск: `pytest -v`.

## 11. Известные ограничения

Большинство ограничений унаследовано от MVP. Рефакторинг сохранял внешнее поведение
и их не исправлял.

1. **Нет эндпоинта оплаты заказа.** Заказ создаётся в статусе `processing`, а назначить
   курьера можно только на `paid`. Через API перевести заказ в `paid` нельзя, только вручную в БД.
2. **Нет аутентификации и ролей.** Любой клиент может пополнить любой баланс, а курьером
   может стать любой пользователь.
3. **Нет GET-эндпоинтов** для просмотра пользователей, меню и заказов.
4. **Деньги хранятся в `float`.** Для сумм правильнее `Decimal` или целые копейки.
5. **Гонки.** Проверки «email уникален» и «баланса хватает» — это отдельные SELECT без
   блокировок. При параллельных запросах возможны двойное списание или ошибка
   уникального индекса (500). Решения: `SELECT … FOR UPDATE` или обработка `IntegrityError`.
6. **Одна доставка на заказ не гарантируется.** На один оплаченный заказ можно назначить
   нескольких разных курьеров.
7. **Схема БД создаётся через `create_all`**, миграций (Alembic) нет.
8. **In-memory хранилище** не потокобезопасно и не поддерживает откат транзакций.
   Оно предназначено для тестов и демонстрации.
9. **Redis** поднимается в `docker-compose.yml`, но приложение его не использует.
