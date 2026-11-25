"""
Замер «до/после» для POST /orders/create (лабораторная № 5).

    python -m scripts.bench_orders                 # оба режима + отчёт
    python -m scripts.bench_orders --report-only   # только графики по готовым данным

Один и тот же код приложения в двух режимах:
  * baseline — BACKGROUND_TASKS_ENABLED=False: PDF, email и SMS выполняются в запросе;
  * celery   — BACKGROUND_TASKS_ENABLED=True: запрос ставит три задачи в очередь.
Воркер Celery должен быть запущен заранее (в режиме baseline он простаивает).

Для каждого режима:
  1. последовательные запросы одного студента — время ответа; для celery ещё
     и время до появления PDF-чека (фоновая работа никуда не делась);
  2. CONCURRENCY студентов одновременно в течение DURATION секунд — RPS и
     перцентили времени ответа;
  3. для celery — за сколько воркер разобрал очередь после нагрузки.
Студенты bench<N>@sirius.ru создаются при первом запуске, баланс пополняется.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

from app import models
from app.core.config import settings
from app.core.entities import Role
from app.core.jwt import create_access_token
from app.core.redis import get_redis
from app.database import SessionLocal
from app.modules.users.repository import SqlAlchemyUserRepository
from app.modules.users.service import UserService

OUT = Path("docs/lab5/results")
MODES = {"baseline": "False", "celery": "True"}
BALANCE = 1_000_000_000.0


def prepare_students(count: int) -> list[tuple[int, str]]:
    """Студенты с большим балансом и их access-токены (без /auth/login и его лимита)."""
    students = []
    with SessionLocal() as db:
        repository = SqlAlchemyUserRepository(db)
        service = UserService(repository)
        for n in range(1, count + 1):
            email = f"bench{n}@sirius.ru"
            user = repository.get_by_email(email) or service.register(
                email, "bench-password", phone=f"+7900000{n:04d}"
            )
            assert user.role == Role.STUDENT
            repository.update_balance(user.id, BALANCE)
            students.append((user.id, create_access_token(user.id)))
    return students


def first_menu_item_id() -> int:
    with SessionLocal() as db:
        item = (
            db.query(models.MenuItem)
            .filter(models.MenuItem.is_available.is_(True))
            .order_by(models.MenuItem.id)
            .first()
        )
    if item is None:
        sys.exit("Меню пустое: выполните python -m scripts.seed_menu")
    return item.id


def start_server(port: int, background: str) -> subprocess.Popen:
    env = {**os.environ, "BACKGROUND_TASKS_ENABLED": background, "DEBUG": "False"}
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--no-access-log"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(100):
        try:
            httpx.get(f"http://127.0.0.1:{port}/menu/categories", timeout=1)
            return server
        except httpx.HTTPError:
            time.sleep(0.2)
    server.kill()
    sys.exit("uvicorn не запустился")


def create_order(client: httpx.Client, token: str, item_id: int) -> tuple[float, int | None]:
    started = time.perf_counter()
    r = client.post(
        "/orders/create",
        json={"item_id": item_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    elapsed = (time.perf_counter() - started) * 1000
    return elapsed, r.json().get("order_id") if r.status_code == 200 else None


def wait_for_receipt(order_id: int, started: float, timeout: float = 30) -> float | None:
    path = Path(settings.RECEIPTS_DIR) / f"order_{order_id}.pdf"
    while time.perf_counter() - started < timeout:
        if path.exists():
            return (time.perf_counter() - started) * 1000
        time.sleep(0.01)
    return None


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def summarize(latencies: list[float]) -> dict:
    return {
        "count": len(latencies),
        "mean_ms": round(statistics.fmean(latencies), 1),
        "p50_ms": round(percentile(latencies, 50), 1),
        "p95_ms": round(percentile(latencies, 95), 1),
        "max_ms": round(max(latencies), 1),
    }


def sequential(base_url, token, item_id, requests: int, track_receipt: bool) -> dict:
    latencies, receipts = [], []
    with httpx.Client(base_url=base_url, timeout=60) as client:
        create_order(client, token, item_id)  # прогрев соединения и импорта
        for _ in range(requests):
            started = time.perf_counter()
            elapsed, order_id = create_order(client, token, item_id)
            latencies.append(elapsed)
            if track_receipt and order_id:
                ready = wait_for_receipt(order_id, started)
                if ready is not None:
                    receipts.append(ready)
    result = summarize(latencies)
    if receipts:
        result["receipt_ready_p50_ms"] = round(percentile(receipts, 50), 1)
    return result


def concurrent(base_url, students, item_id, duration: float) -> dict:
    latencies: list[float] = []
    errors = 0
    lock = threading.Lock()
    deadline = time.perf_counter() + duration

    def user(token: str) -> None:
        nonlocal errors
        with httpx.Client(base_url=base_url, timeout=120) as client:
            while time.perf_counter() < deadline:
                elapsed, order_id = create_order(client, token, item_id)
                with lock:
                    if order_id:
                        latencies.append(elapsed)
                    else:
                        errors += 1

    started = time.perf_counter()
    threads = [threading.Thread(target=user, args=(token,)) for _, token in students]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.perf_counter() - started
    result = summarize(latencies)
    result.update(users=len(students), duration_s=round(wall, 1),
                  rps=round(len(latencies) / wall, 1), errors=errors)
    return result


def wait_queue_drained(timeout: float = 600) -> float:
    """Секунд до того, как воркер выполнил все задачи: очередь пуста и нет взятых в работу."""
    redis = get_redis()
    started = time.perf_counter()
    while (redis.llen("default") or redis.hlen("unacked")) and time.perf_counter() - started < timeout:
        time.sleep(0.2)
    return round(time.perf_counter() - started, 1)


def run(args) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    students = prepare_students(args.concurrency)
    item_id = first_menu_item_id()
    base_url = f"http://127.0.0.1:{args.port}"
    for mode, background in MODES.items():
        print(f"=== {mode}")
        server = start_server(args.port, background)
        try:
            seq = sequential(base_url, students[0][1], item_id, args.requests, mode == "celery")
            print("последовательно:", seq)
            load = concurrent(base_url, students, item_id, args.duration)
            print(f"{args.concurrency} одновременно:", load)
        finally:
            server.terminate()
            server.wait()
        result = {"mode": mode, "sequential": seq, "concurrent": load}
        if mode == "celery":
            result["queue_drain_s"] = wait_queue_drained()
            print("очередь разобрана за", result["queue_drain_s"], "с")
        (OUT / f"{mode}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))


def report() -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    data = {mode: json.loads((OUT / f"{mode}.json").read_text()) for mode in MODES}
    base, cel = data["baseline"], data["celery"]
    labels = ["Синхронно\n(baseline)", "Celery"]
    colors = ["#c0504d", "#4f81bd"]

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    ax = axes[0]
    seq = [base["sequential"]["p50_ms"], cel["sequential"]["p50_ms"]]
    bars = ax.bar(labels, seq, color=colors)
    ax.bar_label(bars, labels=[f"{v:,.0f} мс".replace(",", " ") for v in seq])
    ax.set_title("Один запрос: медиана времени ответа")
    ax.set_ylabel("мс")

    ax = axes[1]
    p95 = [base["concurrent"]["p95_ms"], cel["concurrent"]["p95_ms"]]
    bars = ax.bar(labels, p95, color=colors)
    ax.bar_label(bars, labels=[f"{v:,.0f} мс".replace(",", " ") for v in p95])
    ax.set_title(f"{base['concurrent']['users']} студентов одновременно: p95")
    ax.set_ylabel("мс")

    ax = axes[2]
    rps = [base["concurrent"]["rps"], cel["concurrent"]["rps"]]
    bars = ax.bar(labels, rps, color=colors)
    ax.bar_label(bars, labels=[f"{v:g}" for v in rps])
    ax.set_title("Пропускная способность, заказов/с")
    ax.set_ylabel("RPS")

    fig.suptitle("POST /orders/create: синхронно и через Celery")
    fig.tight_layout()
    fig.savefig(OUT / "orders_create.png", dpi=110)

    def row(name, b, c, digits=0):
        ratio = f"× {b / c:.0f}" if c and b / c >= 2 else (f"× {c / b:.1f}" if b and c / b >= 2 else "")
        fmt = f"{{:,.{digits}f}}"
        return f"| {name} | {fmt.format(b).replace(',', ' ')} | {fmt.format(c).replace(',', ' ')} | {ratio} |"

    bs, cs, bc, cc = base["sequential"], cel["sequential"], base["concurrent"], cel["concurrent"]
    lines = [
        "| Метрика | Синхронно | Celery | Изменение |",
        "|---|---:|---:|---:|",
        row("Один запрос: среднее, мс", bs["mean_ms"], cs["mean_ms"], 1),
        row("Один запрос: медиана, мс", bs["p50_ms"], cs["p50_ms"], 1),
        row("Один запрос: p95, мс", bs["p95_ms"], cs["p95_ms"], 1),
        row(f"{bc['users']} одновременно: RPS", bc["rps"], cc["rps"], 1),
        row(f"{bc['users']} одновременно: медиана, мс", bc["p50_ms"], cc["p50_ms"]),
        row(f"{bc['users']} одновременно: p95, мс", bc["p95_ms"], cc["p95_ms"]),
        row(f"Заказов за {bc['duration_s']:.0f} с", bc["count"], cc["count"]),
        f"| Ошибки | {bc['errors']} | {cc['errors']} | |",
    ]
    if "receipt_ready_p50_ms" in cs:
        lines.append(f"| PDF-чек готов через, мс (медиана) | {bs['p50_ms']:.0f} (в ответе) | "
                     f"{cs['receipt_ready_p50_ms']:.0f} (в фоне) | |")
    if "queue_drain_s" in cel:
        lines.append(f"| Очередь разобрана после нагрузки за, с | — | {cel['queue_drain_s']} | |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--requests", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if not args.report_only:
        run(args)
    report()


if __name__ == "__main__":
    main()
