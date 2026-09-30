# Лабораторная работа № 3. Аутентификация и авторизация в Clean Architecture

Пет-проект «Сириус.Еда»: FastAPI + SQLAlchemy + PostgreSQL + Redis.
В проект из лабораторной № 2 (трёхслойные модули `router → service → repository`)
добавлены JWT-аутентификация, ролевая модель (RBAC), защита от IDOR, bcrypt,
rate limiting на Redis и настройки Secure by Default.

- Описание лабораторной № 2 (рефакторинг в Clean Architecture): [docs/lab2-README.md](docs/lab2-README.md)
- Устройство слоёв и поток данных: [ARCHITECTURE.md](ARCHITECTURE.md)

## Что сделано

| Уровень | Требование | Где |
|---|---|---|
| 6–7 | JWT: access (15 мин) + refresh (7 дней), `POST /auth/login` | `app/core/jwt.py`, `app/modules/auth/` |
| 6–7 | `get_current_user`, `user_id` убран из тела запроса | `app/core/dependencies.py`, `app/schemas.py` (`OrderCreate`) |
| 6–7 | RBAC: `require_role("cook")` и т.д. | `app/core/dependencies.py`, все `router.py` |
| 6–7 | IDOR закрыт в Service-слое | `OrderService.cancel_order`, `UserService._get_owned_user`, `DeliveryService.get_delivery / complete_delivery` |
| 6–7 | Пароли — bcrypt | `app/core/security.py`, `UserService.register` |
| 6–7 | Миграции Alembic | `alembic/versions/` |
| 8 | Тесты безопасности (100 шт.), README | `tests/test_security.py`, `tests/test_auth_service.py` |
| 9 | Rate limiting на Redis (429) | `app/core/rate_limit.py` |
| 9 | Секреты в `.env`, CORS только для своих доменов, Swagger выключен в продакшене | `app/core/config.py`, `app/main.py`, `.env.example` |
| 10 | **Вариант А.** Refresh Token rotation с обнаружением повторного использования | `AuthService.refresh`, `POST /auth/refresh` |
| 10 | **Вариант Б.** Защищены все модули: `users`, `menu`, `delivery` (а не один) | см. матрицу доступа ниже |
| — | CI: тесты + проверка миграций на PostgreSQL | `.github/workflows/tests.yml` |

Всего 187 тестов, СУБД и Redis для них не нужны.

## Запуск

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # заполнить SECRET_KEY, для локальной разработки DEBUG=True
docker compose up -d db redis
alembic upgrade head          # схема БД и роли
python -m app.cli create-user admin@sirius.ru --role admin   # пароль спросит без эха
uvicorn app.main:app --reload
```

Swagger: <http://127.0.0.1:8000/docs> (только при `DEBUG=True`).
Кнопка **Authorize**: в поле `username` вводится email, `password` — пароль.
Повара и курьера создаёт администратор: `PATCH /users/{id}/role` или
`python -m app.cli create-user cook@sirius.ru --role cook`.

**Пользователи из лабораторной № 2.** Миграция назначила им роль `student`, а вместо
пароля записала маркер `!` (он не является bcrypt-хешем, поэтому с ним не совпадёт ни
один пароль). Пароль им задаёт администратор: `python -m app.cli set-password <email>`.

Тесты:

```bash
pytest -v
```

## Структура (новое относительно лабораторной № 2)

```text
app/
├── core/
│   ├── config.py         # Pydantic Settings: секреты и настройки из .env
│   ├── jwt.py            # create_access_token, create_refresh_token, decode_token
│   ├── security.py       # hash_password, verify_password (bcrypt), hash_token (SHA-256)
│   ├── dependencies.py   # get_current_user, require_role
│   ├── rate_limit.py     # rate_limit dependency (Redis)
│   ├── entities.py       # + Role, User.role, RefreshToken, OrderStatus.CANCELLED
│   └── exceptions.py     # + AuthenticationError (401) и наследники
├── modules/
│   ├── auth/             # новый модуль: router / service / repository
│   ├── orders/
│   │   └── exceptions.py # OrderNotFoundError, AccessDeniedError, OrderCannotBeCancelledError
│   └── users | menu | delivery/
├── cli.py                # create-user, set-password (переиспользует UserService)
alembic/versions/         # initial schema → password_hash/roles/refresh_tokens → orders.total_cost
tests/test_security.py    # 401 / 403 / IDOR / 429 / ротация / Secure by Default
tests/test_auth_service.py
```

## Схема безопасности

### Путь запроса

```mermaid
sequenceDiagram
    autonumber
    participant C as Клиент
    participant RL as rate_limit (Redis)
    participant GCU as get_current_user
    participant RR as require_role
    participant R as router.py
    participant S as service.py
    participant Repo as repository.py

    C->>RL: POST /auth/login {email, password}
    RL-->>C: 429, если > 5 попыток за 60 с с IP
    RL->>S: AuthService.login
    S->>Repo: get_by_email
    Note over S: bcrypt.verify → 401 при ошибке<br/>(одинаковый ответ для «нет email» и «не тот пароль»)
    S->>Repo: save_refresh_token(SHA-256 токена)
    S-->>C: {access_token, refresh_token}

    C->>GCU: POST /orders/1/cancel<br/>Authorization: Bearer <access>
    Note over GCU: подпись, exp, type=access → иначе 401<br/>пользователь из БД, is_blocked → 403
    GCU->>RR: current_user (роль читается из БД, а не из токена)
    Note over RR: роль не из списка → 403 (RBAC)
    RR->>R: current_user
    R->>S: cancel_order(order_id, current_user)
    S->>Repo: get_order(order_id)
    Note over S: заказ не найден → OrderNotFoundError (404)<br/>order.user_id ≠ current_user.id и не admin →<br/>AccessDeniedError (403) — защита от IDOR
    S-->>R: order
    R-->>C: 200 {"status": "success"}
```

Разделение ответственности:

| Проверка | Вопрос | Слой | Ответ при отказе |
|---|---|---|---|
| `get_current_user` | Кто ты? (аутентификация) | API (dependency) | 401 |
| `require_role(...)` | Можно ли твоей роли вызывать этот эндпоинт? (RBAC) | API (dependency) | 403 |
| `service.*(…, current_user)` | Можно ли тебе работать с **этим** объектом? (IDOR) | Service | 403 (`AccessDeniedError`) |
| `rate_limit(...)` | Не слишком ли часто? | API (dependency) | 429 |

Service-слой по-прежнему не импортирует `fastapi`/`sqlalchemy`/`jose` — это проверяет
`tests/test_architecture.py`. Он же проверяет, что **каждый** эндпоинт, кроме явного
списка публичных, зависит от `get_current_user`: новый эндпоинт без защиты уронит тесты.

### Матрица доступа

| Эндпоинт | Кто может вызвать (RBAC) | Проверка объекта в сервисе (IDOR) |
|---|---|---|
| `POST /auth/login`, `POST /auth/token` | все, 5 попыток / 60 с на IP (общая квота) | — |
| `POST /auth/refresh` | все, 10 / 60 с | refresh-токен есть в БД и не отозван |
| `POST /auth/logout` | все | — |
| `POST /users/register` | все, 5 / 60 с; роль всегда `student` | — |
| `GET /users/me` | любой вошедший | — |
| `GET /users/{id}`, `POST /users/{id}/topup` | любой вошедший | только свой профиль; admin — любой |
| `PATCH /users/{id}/role`, `PATCH /users/{id}/block` | admin | нельзя менять/блокировать себя |
| `GET /menu/items` | все | — |
| `POST /menu/items`, `PATCH /menu/items/{id}` | cook, admin | — |
| `POST /orders/create` | student | `user_id` — из JWT |
| `GET /orders/my` | любой вошедший | только свои |
| `GET /orders/{id}` | любой вошедший | владелец, cook, admin |
| `POST /orders/{id}/cancel` | любой вошедший | владелец или admin |
| `GET /kitchen/orders`, `POST /kitchen/orders/{id}/confirm` | cook, admin | — |
| `POST /delivery/assign` | courier, admin | курьер — только себе; admin — любому пользователю с ролью courier |
| `GET /delivery/my` | courier | только свои |
| `GET /delivery/{id}` | любой вошедший | назначенный курьер, автор заказа, admin |
| `PATCH /delivery/{id}/complete` | courier, admin | назначенный курьер или admin |

### Токены

- **Access** — 15 минут, **refresh** — 7 дней, HS256, ключ — `SECRET_KEY` из `.env`.
- Payload: `sub` (id), `exp`, `type` (`access`/`refresh`), `jti` (случайный id). Ни email,
  ни роли: payload читается кем угодно, а роль берётся из БД на каждом запросе — поэтому
  смена роли или блокировка действует сразу, а не через 15 минут.
- `type` проверяется: refresh-токен нельзя использовать как access и наоборот.
- В БД хранится только SHA-256 refresh-токена. bcrypt здесь не нужен: у токена и так
  высокая энтропия, а детерминированный хеш позволяет найти его индексом.

### Refresh Token rotation (вариант А на 10 баллов)

```mermaid
sequenceDiagram
    participant U as Пользователь
    participant X as Злоумышленник
    participant A as /auth/refresh

    U->>A: refresh R1
    A-->>U: access A2 + refresh R2 (R1 отозван)
    X->>A: refresh R1 (украден раньше)
    Note over A: R1 уже is_revoked → утечка:<br/>отзываются ВСЕ refresh-токены пользователя
    A-->>X: 401 «Refresh-токен уже использован…»
    U->>A: refresh R2
    A-->>U: 401 — нужно войти заново
```

Отзыв атомарный (`UPDATE … WHERE is_revoked = false`): если два запроса одновременно
предъявят один и тот же токен, пройдёт только один, второй сбросит сессии.
`POST /auth/logout` отзывает предъявленный refresh-токен.

### Rate limiting

Фиксированное окно в Redis: `INCR` + `EXPIRE … NX` + `TTL` в одной транзакции (ключ
не останется без срока жизни, если процесс упадёт между командами). В ответе 429 есть
`Retry-After`. Ключ — `rate_limit:<scope>:<ip>`; оба эндпоинта входа делят scope
`login`, иначе, чередуя их, можно было бы удвоить число попыток.

Если Redis недоступен, лимит не применяется и в лог пишется предупреждение
(fail-open): падение Redis не должно класть вход для всех. Для системы, где перебор
опаснее простоя, это место меняется на 503.

### Secure by Default

1. `SECRET_KEY` и `DATABASE_URL` без значений по умолчанию — без `.env` приложение не
   стартует, а не запускается с ключом `"secret"`.
2. `DEBUG=False` по умолчанию: выключены `/docs`, `/redoc` **и `/openapi.json`**
   (только `docs_url=None` схему API не скрывает), SQL-логи не пишутся.
3. CORS: `ALLOWED_ORIGINS=[]` по умолчанию, методы и заголовки — только нужные.
4. Регистрация всегда даёт `student`: поле `role` в запросе игнорируется.
5. Порты PostgreSQL и Redis в `docker-compose.yml` открыты только на `127.0.0.1`.
6. `.env` в `.gitignore`, в репозитории — только `.env.example`.
7. Ответ на неудачный вход не раскрывает, зарегистрирован ли email; время ответа
   выравнивается проверкой фиктивного хеша.

## Отличия от методички и почему

- **`passlib` + `bcrypt==4.0.1`.** passlib 1.7.4 не работает с bcrypt ≥ 4.1 (падает
  при инициализации бэкенда), версия зафиксирована в `requirements.txt`.
- **`POST /auth/token`** в дополнение к JSON-эндпоинту `/auth/login`. Кнопка Authorize
  в Swagger отправляет form-data по OAuth2 password flow, поэтому `tokenUrl` указывает
  на form-эндпоинт. Сервис и квота попыток у них общие.
- **`get_current_user` ходит в БД через `AuthService` и репозиторий**, а не через
  `db.query(User)`: так он работает и с PostgreSQL, и с in-memory бэкендом из
  лабораторной № 2, а роутеры по-прежнему не знают про ORM.
- **Миграция `password_hash`.** В методичке `alter_column(password_hash, nullable=False)`
  упадёт на уже существующих пользователях (у них `NULL`). Им записывается маркер `!`.
- **Базовая миграция** `initial schema from lab 2`: раньше таблицы создавал
  `create_all`. На БД из лабораторной № 2 она ничего не делает (таблицы есть), на
  пустой — создаёт их. `create_all` из `main.py` убран: схемой владеет Alembic.
- **`orders.total_cost`.** При отмене заказа деньги возвращаются на баланс. Если
  считать возврат по текущей цене блюда, повышение цены после заказа позволило бы
  «заработать» на отмене; поэтому списанная сумма хранится в заказе.
- **`POST /kitchen/orders/{id}/confirm`.** Назначить курьера можно только на заказ в
  статусе `paid`, но в API не было способа перевести в него заказ. Теперь это делает
  кухня; подтверждённый заказ отменить нельзя.
- В сущностях поле владельца заказа называется `user_id` (как в лабораторной № 2),
  в методичке — `customer_id`.
- Администратор допущен туда же, куда повар/курьер (`require_role` принимает
  несколько ролей).

## Проверка по сценариям методички

Проверено на PostgreSQL + Redis (uvicorn + curl) и автотестами:

| Сценарий | Результат | Тест |
|---|---|---|
| 1. `POST /orders/create` без токена | 401 | `test_no_token_returns_401` |
| 2. Студент входит и создаёт заказ | 200 | `test_full_order_flow` |
| 3. Второй студент отменяет чужой заказ | 403 | `test_foreign_object_returns_403`, `test_idor_leaves_object_unchanged` |
| 4. Студент: `GET /kitchen/orders` | 403 | `test_wrong_role_returns_403` |
| 5. 6 неверных входов подряд | 401 ×5, 429 | `test_login_rate_limit_returns_429` |

Ещё проверяется: подделанный/просроченный/чужой подписью/`alg=none` токен → 401;
`user_id` в теле запроса игнорируется; роль при регистрации не выбирается;
заблокированный пользователь отсекается сразу; ротация и повторное использование
refresh-токена; в хранилище только хеши; Swagger и `/openapi.json` выключены; CORS
пропускает только разрешённый домен.

## Ответы на контрольные вопросы

**1. Аутентификация и авторизация.** Аутентификация — «кто ты?» (проверка пароля,
подписи токена). Авторизация — «что тебе можно?» (роль, владение объектом). Ошибка
аутентификации: сервер принимает токен без проверки подписи или с `alg=none` —
злоумышленник пишет в `sub` чужой id и становится другим пользователем. Ошибка
авторизации: пользователь вошёл честно, но `POST /orders/{id}/cancel` не проверяет
владельца — и он отменяет чужой заказ (IDOR).

**2. Почему `user_id` берут из JWT.** Тело запроса целиком под контролем клиента:
подставить чужой `user_id` может кто угодно. JWT подписан `SECRET_KEY` сервера —
изменить в нём `sub` без ключа нельзя, подпись не сойдётся. Поэтому `OrderCreate`
больше не содержит `user_id`, а если клиент его пришлёт, поле игнорируется
(`test_user_id_in_payload_is_ignored`).

**3. IDOR и слой защиты.** IDOR — сервер доверяет пришедшему от клиента id объекта и
не проверяет, есть ли у пользователя права на этот объект. Защищаемся в Service:
это бизнес-правило («отменить заказ может владелец или администратор»), для него нужен
сам объект из репозитория, и оно должно действовать при любом способе вызова —
HTTP, CLI, фоновый воркер. В сервисе оно тестируется без HTTP
(`test_cancel_foreign_order_is_denied`). В роутере его пришлось бы дублировать в
каждом транспорте, и его легко забыть.

**4. Почему payload JWT не защищён.** Payload только закодирован в Base64URL, не
зашифрован: `base64 -d` показывает его содержимое. Подпись защищает от **изменения**,
но не от **чтения**. Поэтому в токене нет email, телефона, баланса и роли — только
`sub`, `exp`, `type`, `jti` (`test_jwt_payload_has_no_personal_data`).

**5. Роль — в API, объект — в Service.** Проверка роли зависит только от
пользователя и эндпоинта, объект для неё не нужен: её удобно объявить декларативно
(`Depends(require_role("cook"))`) и отказать ещё до вызова сервиса. Проверка прав на
объект требует загрузить объект и сравнить `order.user_id` с `current_user.id` — это
логика предметной области, ей место рядом с остальными правилами о заказе.

**6. Rate limiting в Redis, а не в памяти.** При нескольких репликах (uvicorn
workers, pod'ы) у каждой своя память и свой счётчик: 5 попыток на одной реплике, ещё 5
на другой, и лимит умножается на число реплик. Счётчик в памяти также обнуляется при
перезапуске. Redis — общее хранилище для всех реплик, с атомарным `INCR` и TTL.

**7. Secure by Default.** Без явной настройки система безопасна, а небезопасное
нужно включать явно. Примеры из проекта: без `SECRET_KEY` приложение не запускается;
`DEBUG=False` по умолчанию — Swagger и `/openapi.json` выключены; CORS по умолчанию
никому не разрешён; регистрация всегда даёт `student`; новый эндпоинт без
`get_current_user` роняет `test_every_non_public_route_requires_authentication`.

**8. `service.py` импортирует `HTTPException`.** Это нарушает правило зависимостей:
зависимости направлены внутрь, к бизнес-логике, а `HTTPException` — деталь внешнего
круга (веб-фреймворка). Сервис перестанет работать без FastAPI: в CLI или воркере
403 не имеет смысла, а тесту сервиса понадобится HTTP-стек. Правильно — доменное
исключение (`AccessDeniedError`), которое транспортный слой переводит в 403
(`app/api/errors.py`). Это проверяет `test_service_has_no_framework_imports`.
