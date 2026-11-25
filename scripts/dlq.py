"""
Разбор Dead Letter Queue: задач, не выполненных после всех ретраев.

    python -m scripts.dlq list            # что лежит в очереди и почему
    python -m scripts.dlq replay          # вернуть все задачи в очередь default
    python -m scripts.dlq replay --limit 1
    python -m scripts.dlq purge           # удалить все (после разбора)

Очередь dlq — обычный Redis-список (то же видно через redis-cli lrange dlq 0 -1).
Kombu кладёт сообщения LPUSH и забирает BRPOP, поэтому самое старое — справа.
Повторный запуск безопасен: задачи идемпотентны, уже сделанное пропустится.
"""
import argparse
import base64
import json

from app.core.celery_app import DEAD_LETTER_QUEUE, DEFAULT_QUEUE, celery_app
from app.core.redis import get_redis


def decode(raw: str) -> dict:
    message = json.loads(raw)
    headers = message["headers"]
    body = message["body"]
    if message["properties"].get("body_encoding") == "base64":
        body = base64.b64decode(body)
    args, kwargs, _ = json.loads(body)
    return {
        "task": headers["task"],
        "original_task_id": headers.get("x-original-task-id"),
        "error": headers.get("x-error"),
        "failed_at": headers.get("x-failed-at"),
        "args": args,
        "kwargs": kwargs,
    }


def list_messages(redis) -> None:
    raw_messages = redis.lrange(DEAD_LETTER_QUEUE, 0, -1)
    print(f"В {DEAD_LETTER_QUEUE}: {len(raw_messages)}")
    for raw in reversed(raw_messages):
        m = decode(raw)
        print(f"- {m['failed_at']}  {m['task']}  [{m['original_task_id']}]")
        print(f"    ошибка: {m['error']}")
        print(f"    аргументы: {json.dumps(m['args'], ensure_ascii=False)}")


def replay(redis, limit: int | None) -> None:
    replayed = 0
    while limit is None or replayed < limit:
        raw = redis.rpop(DEAD_LETTER_QUEUE)
        if raw is None:
            break
        m = decode(raw)
        result = celery_app.send_task(
            m["task"], args=m["args"], kwargs=m["kwargs"], queue=DEFAULT_QUEUE
        )
        print(f"{m['task']} [{m['original_task_id']}] → {DEFAULT_QUEUE} как {result.id}")
        replayed += 1
    print(f"Возвращено в очередь: {replayed}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Dead Letter Queue Celery")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    replay_parser = sub.add_parser("replay")
    replay_parser.add_argument("--limit", type=int)
    sub.add_parser("purge")
    args = parser.parse_args()

    redis = get_redis()
    if args.command == "list":
        list_messages(redis)
    elif args.command == "replay":
        replay(redis, args.limit)
    else:
        count = redis.llen(DEAD_LETTER_QUEUE)
        redis.delete(DEAD_LETTER_QUEUE)
        print(f"Удалено задач: {count}")


if __name__ == "__main__":
    main()
