# Локальная демонстрация realtime-доставки

Требуются локальные PostgreSQL, Redis и delivery gRPC service; никаких внешних окружений не используется.

1. Запустить локальные зависимости: `docker compose up -d db redis`.
2. Убедиться, что конфигурация локального API использует PostgreSQL на host-порту `5433`, Redis на `6380` и `DELIVERY_BACKEND=grpc`. Не вставлять значения `.env` в команды/логи.
3. Запустить delivery gRPC service в одном терминале: `python delivery_server.py`.
4. Запустить две API-реплики с одинаковыми локальными настройками, например `uvicorn app.main:app --host 127.0.0.1 --port 8000` и второй процесс на `8002`. Оба процесса должны подключаться к одному локальному Redis и одной локальной БД.
5. Создать/оплатить заказ и назначить курьера через доступные локальные UI/API-сценарии. Войти владельцем и получить access token через `POST /auth/login`.
6. Открыть `http://127.0.0.1:3001/delivery`, указать order ID и access token. Запрос WebSocket идёт к первой API-реплике (настроить `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000` до старта frontend).
7. Для black-box проверки в терминале можно запустить `python scripts/check_delivery_realtime.py http://127.0.0.1:8000 <order_id> <access_token>`. Скрипт выведет только начальный и следующий статус, не печатая токен.
8. Завершить доставку запросом к другой реплике (порт `8002`). В браузере/скрипте должен появиться статус `completed`; вторая реплика публикует изменение через общий Redis канал.
8. Повторить подключение с чужим пользователем: сервер закроет соединение с кодом авторизации. Отключить браузерную вкладку и проверить, что Redis Pub/Sub subscriber закрыт.

Проверки без внешних сервисов: `python -m pytest -q tests/test_delivery_realtime.py tests/test_delivery_service.py tests/test_delivery_grpc.py`. Полный набор: `python -m pytest -q`.
