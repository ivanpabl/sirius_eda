# Лабораторная работа № 2. Рефакторинг MVP-модулей «Сириус.Еда» в Clean Architecture

Все четыре модуля (`orders`, `users`, `menu`, `delivery`) переведены из MVP-стиля
(HTTP, бизнес-правила и SQL в одной функции) в трёхслойную архитектуру
`router.py` → `service.py` → `repository.py`.

Полное описание архитектуры, функционала и потока данных — в [ARCHITECTURE.md](../ARCHITECTURE.md).

Что сделано сверх базового задания (уровни 9–10):

- отрефакторены все четыре модуля, а не один;
- в каждом `repository.py` выделен абстрактный интерфейс (ABC) с двумя реализациями:
  PostgreSQL (SQLAlchemy) и in-memory;
- реализации переключаются без изменения `service.py` и `router.py`:
  переменная окружения `REPOSITORY_BACKEND=memory` или подмена в тестах (принцип подстановки Лисков);
- 52 теста: unit-тесты всех сервисов без СУБД, архитектурные тесты правила зависимостей,
  API-тесты, прогоняющие одни и те же сценарии на обеих реализациях репозиториев.

## Структура проекта

```text
lab2/
├── app/
│   ├── main.py                 # точка входа FastAPI
│   ├── container.py            # composition root: выбор реализаций, сборка слоёв
│   ├── database.py, models.py  # SQLAlchemy: engine, сессии, ORM-модели
│   ├── schemas.py              # Pydantic-схемы (техническая валидация)
│   ├── core/
│   │   ├── entities.py         # доменные сущности (dataclass), статусы
│   │   └── exceptions.py       # доменные исключения: NotFound / AccessDenied / BusinessRuleViolation
│   ├── api/
│   │   └── errors.py           # трансляция доменных исключений в HTTP-статусы
│   ├── infrastructure/
│   │   ├── mappers.py          # ORM-модель → доменная сущность
│   │   └── memory.py           # общее in-memory хранилище
│   └── modules/
│       └── orders | users | menu | delivery/
│           ├── router.py       # транспортный слой
│           ├── service.py      # бизнес-логика
│           └── repository.py   # ABC + SqlAlchemy…Repository + InMemory…Repository
├── tests/
├── docker-compose.yml
└── requirements.txt
```

## Слои и их соответствие модели Мартина

| Слой | Файлы | Круг модели | Ответственность |
|---|---|---|---|
| API (транспортный) | `router.py`, `api/errors.py`, `schemas.py` | 4. Frameworks & Drivers | HTTP, техническая валидация, перевод исключений в статусы |
| Business Logic | `service.py`, `core/entities.py`, `core/exceptions.py` | 1–2. Entities, Use Cases | бизнес-правила, оркестрация сценария |
| Infrastructure | `repository.py`, `infrastructure/*`, `models.py` | 3. Interface Adapters | SQL, транзакции, преобразование ORM ↔ сущности |
| Composition root | `container.py` | 4 | выбор реализации репозитория, сборка сервиса |

## Путь запроса через слои (`POST /orders/create`)

```mermaid
sequenceDiagram
    autonumber
    participant C as Клиент
    participant R as orders/router.py
    participant DI as container.py
    participant S as OrderService
    participant Repo as OrderRepository (ABC)
    participant DB as PostgreSQL / память

    C->>R: POST /orders/create {user_id, item_id, quantity}
    Note over R: Pydantic: типы полей (422)<br/>quantity > 0 (400)
    R->>DI: Depends(get_order_service)
    DI-->>R: OrderService(SqlAlchemyOrderRepository(db))<br/>или OrderService(InMemoryOrderRepository)
    R->>S: create_order(user_id, item_id, quantity)
    S->>Repo: get_user_by_id / get_menu_item_by_id
    Repo->>DB: SELECT
    DB-->>Repo: строки
    Repo-->>S: доменные сущности User, MenuItem
    Note over S: правила: существование, доступность,<br/>достаточность баланса → DomainError
    S->>Repo: update_user_balance, save_order, commit
    Repo->>DB: UPDATE users + INSERT orders, COMMIT (одна транзакция)
    Repo-->>S: order_id
    S-->>R: order_id
    R-->>C: 200 {"status": "success", "order_id": N}
    Note over R,C: DomainError → to_http_exception → 404 / 403 / 400
```

Направление зависимостей в коде (стрелка — «импортирует»):

```text
router.py ──► service.py ──► repository.py (ABC) ◄── SqlAlchemy…Repository ──► models.py, sqlalchemy
    │              │                            ◄── InMemory…Repository  ──► infrastructure/memory.py
    │              └──► core/entities.py, core/exceptions.py
    └──► container.py (выбор реализации) ──► fastapi, database.py
```

`service.py` не импортирует ни `fastapi`, ни `sqlalchemy`, ни `app.models` — это проверяет
`tests/test_architecture.py`.

## Что изменилось по сравнению с MVP

1. **Репозитории.** Все запросы `db.query(...)`, `add/commit/refresh` перенесены в
   `SqlAlchemy…Repository`. Наружу отдаются доменные сущности (`app/core/entities.py`), а не
   ORM-объекты, поэтому сервис не может случайно изменить строку в БД в обход репозитория.
2. **Сервисы.** Все бизнес-правила (уникальность email и названия блюда, лимит пополнения
   50 000 ₽, запрет операций для заблокированных, достаточность баланса, «один курьер — одна
   активная доставка», допустимые переходы статусов доставки) перенесены в `service.py`.
   Репозиторий передаётся в конструктор сервиса (инверсия зависимостей).
3. **Доменные исключения вместо `ValueError`.** Методичка предлагает бросать `ValueError`
   и превращать его в 400. Тогда «Пользователь не найден» вернул бы 400 вместо исходного 404
   и ответы API изменились бы. Поэтому сервис бросает `NotFoundError`, `AccessDeniedError`,
   `BusinessRuleViolation`, а `api/errors.py` превращает их в 404/403/400.
   Все они наследуются от `ValueError`, так что код в стиле методички тоже работает.
4. **Роутеры.** Остались техническая валидация (`quantity > 0`, `amount > 0`, `price > 0`,
   длина названия и телефона), вызов сервиса и трансляция исключений. Слои собирает
   `container.py`, а не роутер: иначе при смене хранилища пришлось бы менять и роутер.
5. **Атомарность заказа.** В MVP списание баланса и создание заказа шли одним `commit`.
   В примере из методички два отдельных `commit`, и при сбое между ними деньги
   списались бы без заказа. Здесь `save_order` делает `flush` (INSERT и получение id),
   а сервис вызывает `commit()` один раз.
6. **Мелочи окружения.** В `requirements.txt` версии указаны как `>=`: закреплённые
   `pydantic==2.6.4` и другие не собираются на Python 3.13+. `class Config` заменён на
   `model_config = ConfigDict(...)` (стиль Pydantic v2), у engine включён `echo=True` для
   SQL-логов, из `docker-compose.yml` убрано устаревшее поле `version`.

### Совпадение ответов API

Один и тот же сценарий из 30 запросов (все успешные и ошибочные ветки четырёх модулей)
выполнили на MVP-версии (первый коммит) и на отрефакторенной версии. Статусы и тела
ответов, итоговые баланс и статус заказа совпали полностью.

Одно отличие теоретически возможно в граничных случаях, где запрос нарушает сразу
техническое и бизнес-правило. Технические проверки теперь всегда выполняются в роутере
раньше бизнес-проверок. Например, `PATCH /menu/items/999` с `price: -1` в MVP вернул
бы 404, а теперь вернёт 400 «Цена должна быть положительной». Это следствие того, что
техническая валидация отделена от бизнес-правил.

## Запуск

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d db redis
uvicorn app.main:app --reload
```

Swagger: http://127.0.0.1:8000/docs. В терминале видны SQL-логи `INSERT`/`UPDATE`.

Запуск без СУБД. Те же роутеры и сервисы работают на in-memory репозиториях:

```bash
REPOSITORY_BACKEND=memory uvicorn app.main:app --reload
```

Тесты. СУБД не нужна: API-тесты используют SQLite в памяти и in-memory репозитории.

```bash
pytest -v
```

Пример проверки в Swagger: `POST /users/register` → `POST /users/1/topup?amount=1000` →
`POST /menu/items {"name": "Плов", "price": 250}` →
`POST /orders/create {"user_id": 1, "item_id": 1, "quantity": 2}` →
ответ `{"status": "success", "order_id": 1}`, баланс уменьшился до 500.

## История коммитов

```text
Исходная MVP-версия проекта «Сириус.Еда» (Приложение А)
Добавлен доменный каркас: сущности, доменные исключения, трансляция в HTTP, in-memory хранилище
Рефакторинг модуля orders: repository (ABC + PostgreSQL + in-memory), service, router
Рефакторинг модуля users: …
Рефакторинг модуля menu: …
Рефакторинг модуля delivery: …
Тесты: …
README …
```

## Ответы на контрольные вопросы

**1. Какому кругу соответствует `repository.py`?**
Кругу 3, Interface Adapters. Репозиторий — адаптер: он переводит запросы сценария,
сформулированные в терминах предметной области (`get_user_by_id`, `save_order`), в операции
конкретного драйвера (SQLAlchemy/SQL), а строки таблиц — в доменные сущности. Сама СУБД и ORM
относятся к кругу 4.

**2. Почему в `service.py` запрещены `fastapi` и `sqlalchemy`?**
Так соблюдается правило зависимостей: зависимости направлены только внутрь, и внутренний
круг ничего не знает о внешних. Бизнес-правила не должны меняться при замене веб-фреймворка
или СУБД. Кроме того, сервис можно тестировать без сервера и базы и переиспользовать вне HTTP.

**3. Где проверять формат email, а где его уникальность?**
Формат проверяется в транспортном слое (`EmailStr` в Pydantic-схеме, ответ 422). Это
техническая проверка, для неё не нужны данные системы. Уникальность — бизнес-правило,
которому нужно состояние системы. Её проверяет `UserService.register` через
`UserRepository.get_by_email`. Сам поиск выполняет репозиторий, а решение «дубликат —
ошибка» принимает сервис.

**4. Что такое DIP и как он реализован?**
Модули верхнего уровня (бизнес-логика) не зависят от модулей нижнего уровня (БД), и те и
другие зависят от абстракции. Здесь абстракция — `OrderRepository(ABC)`. `OrderService`
получает её через конструктор, а конкретную реализацию (`SqlAlchemyOrderRepository` или
`InMemoryOrderRepository`) выбирает `container.py`. Зависимость от интерфейса «перевёрнута»:
интерфейс описывает потребности сервиса, а инфраструктура под него подстраивается.

**5. Что менять при переходе с PostgreSQL на MongoDB?**
Нужно добавить классы `Mongo…Repository`, реализующие те же ABC, в `repository.py` модулей,
подключение к MongoDB (вместо `database.py`/`models.py`) и выбор реализации в `container.py`.
`service.py`, `router.py`, `core/*` и unit-тесты сервисов не меняются.

**6. Можно ли использовать `OrderService` в CLI или Celery?**
Да. Сервис не зависит от HTTP: ему нужен только объект, реализующий `OrderRepository`.
В CLI-утилите или задаче Celery достаточно создать сессию, собрать
`OrderService(SqlAlchemyOrderRepository(session))`, вызвать `create_order(...)` и
обработать `DomainError` удобным для этой среды способом (код выхода, повтор задачи).

**7. Техническая валидация и бизнес-валидация.**
Техническая проверяет форму данных без знания о состоянии системы: тип и наличие полей,
формат email, `quantity > 0`, длину телефона, `price > 0`. Она живёт в роутере или схеме.
Бизнес-валидация проверяет правила предметной области, часто с учётом текущих данных:
хватает ли средств, доступно ли блюдо, уникален ли email, не заблокирован ли пользователь,
есть ли у курьера активная доставка, лимит пополнения 50 000 ₽. Она живёт в сервисе.

**8. «`service.py` импортирует `HTTPException` для ошибки 400» — что нарушено?**
Нарушено правило зависимостей: внутренний слой начинает зависеть от внешнего фреймворка
(круг 4) и от транспортного протокола. Такой сервис нельзя вызвать из CLI или Celery, где
нет HTTP, а замена FastAPI потребует переписать бизнес-логику. Правильно бросать доменное
исключение, а перевести его в HTTP-статус должен роутер (здесь это `api/errors.py`).
