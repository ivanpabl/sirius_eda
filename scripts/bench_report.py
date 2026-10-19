"""
Графики и таблица «до/после» по результатам scripts/bench.sh.

    python -m scripts.bench_report docs/lab4/results/workers-1

Читает результаты прогона из указанной папки и туда же пишет графики
(rps.png, latency_p95.png, summary.png) и таблицу summary.md.
"""
import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

RESULTS = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/lab4/results/workers-1")
FIGURES = RESULTS
MODES = {"baseline": "Без кеша (PostgreSQL)", "cached": "С кешем (Redis)"}
COLORS = {"baseline": "#2a78d6", "cached": "#eb6834"}
SURFACE, INK, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def summary(mode: str) -> dict:
    rows = {r["Name"]: r for r in read_csv(RESULTS / f"{mode}_stats.csv")}
    metrics = json.loads((RESULTS / f"{mode}_metrics.json").read_text())
    system = [r for r in csv.reader((RESULTS / f"{mode}_system.csv").open()) if len(r) == 3]
    load = [float(r[1]) for r in system]
    db_cpu = [float(r[2]) for r in system if r[2]]
    agg, menu = rows["Aggregated"], rows["/menu/items"]
    requests = int(agg["Request Count"])
    return {
        "rps": float(agg["Requests/s"]),
        "menu_rps": float(menu["Requests/s"]),
        "avg": float(agg["Average Response Time"]),
        "p50": float(agg["50%"]),
        "p95": float(agg["95%"]),
        "p99": float(agg["99%"]),
        "menu_p95": float(menu["95%"]),
        "fail_pct": 100 * int(agg["Failure Count"]) / max(requests, 1),
        "load_max": max(load, default=0),
        "load_avg": sum(load) / max(len(load), 1),
        "db_cpu": sum(db_cpu) / max(len(db_cpu), 1),
        "pg_tx": metrics["pg_transactions"],
        "redis_hits": metrics["redis_hits"],
        "redis_misses": metrics["redis_misses"],
        "users": metrics["users"],
        "workers": metrics.get("workers", 1),
    }


def history(mode: str) -> tuple[list[float], dict[str, list]]:
    rows = [r for r in read_csv(RESULTS / f"{mode}_stats_history.csv") if r["Name"] == "Aggregated"]
    t0 = int(rows[0]["Timestamp"])
    series = {"t": [], "rps": [], "p50": [], "p95": [], "users": []}
    for r in rows:
        series["t"].append(int(r["Timestamp"]) - t0)
        series["rps"].append(num(r["Requests/s"]))
        series["p50"].append(num(r["50%"]))
        series["p95"].append(num(r["95%"]))
        series["users"].append(num(r["User Count"]))
    return series["t"], series


def style(ax, title: str, ylabel: str, legend_above: bool = False) -> None:
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold", pad=30 if legend_above else 12)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.tick_params(colors=MUTED, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)


def line_chart(name: str, key: str, title: str, ylabel: str, log: bool = False) -> None:
    title = f"{title} · воркеров uvicorn: {WORKERS}"
    fig, ax = plt.subplots(figsize=(9, 4.2), facecolor=SURFACE)
    for mode, label in MODES.items():
        t, s = history(mode)
        # Время ответа 0 — за окно не завершился ни один запрос: это разрыв, а не 0 мс.
        ys = [
            float("nan") if y is None or (key != "rps" and y == 0) else y
            for y in s[key]
        ]
        ax.plot(t, ys, color=COLORS[mode], linewidth=2, label=label)
        # Прямая подпись последнего значения.
        x, y = next((x, y) for x, y in zip(reversed(t), reversed(ys)) if y == y)
        ax.annotate(f"{y:,.0f}".replace(",", " "), (x, y), xytext=(6, 0),
                    textcoords="offset points", va="center", color=INK, fontsize=9)
    # Момент выхода на полную нагрузку: Locust сбрасывает статистику
    # (--reset-stats), поэтому сразу после него значения кратко падают.
    t, s = history("cached")
    full = next((x for x, u in zip(t, s["users"]) if u and u >= max(s["users"])), None)
    if full is not None:
        ax.axvline(full, color=MUTED, linewidth=1, linestyle="--")
        ax.annotate("все пользователи запущены,\nсброс статистики", (full, 1), xycoords=("data", "axes fraction"),
                    xytext=(4, -4), textcoords="offset points", va="top", color=MUTED, fontsize=8)
    if log:
        ax.set_yscale("log")
        # Обычные числа вместо «6×10²».
        ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt(v)))
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.tick_params(which="minor", length=0)
    ax.set_xlabel("секунды от начала прогона", color=MUTED)
    style(ax, title, ylabel, legend_above=True)
    ax.legend(frameon=False, labelcolor=INK, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2)
    fig.tight_layout()
    fig.savefig(FIGURES / name, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def bars(data: dict[str, dict]) -> None:
    panels = [
        ("rps", "Пропускная способность", "запросов/с"),
        ("avg", "Среднее время ответа", "мс"),
        ("p95", "95-й перцентиль", "мс"),
        ("pg_tx", "Транзакции PostgreSQL", "за прогон"),
    ]
    fig, axes = plt.subplots(1, len(panels), figsize=(13, 3.8), facecolor=SURFACE)
    for ax, (key, title, unit) in zip(axes, panels):
        values = [data[m][key] for m in MODES]
        ax.bar(range(len(values)), values, color=[COLORS[m] for m in MODES], width=0.6)
        for i, v in enumerate(values):
            ax.annotate(fmt(v), (i, v), xytext=(0, 4),
                        textcoords="offset points", ha="center", color=INK, fontsize=10)
        ax.set_xticks(range(len(values)), ["без кеша", "с кешем"])
        style(ax, title, unit)
        ax.margins(y=0.15)
    fig.tight_layout()
    fig.savefig(FIGURES / "summary.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fmt(v: float, digits: int | None = None) -> str:
    if digits is None:
        digits = 1 if 0 < abs(v) < 10 else 0
    return f"{v:,.{digits}f}".replace(",", " ")


def table(data: dict[str, dict]) -> str:
    b, c = data["baseline"], data["cached"]

    def ratio(before, after, higher_is_better):
        if not before or not after:
            return "—"
        k = after / before if higher_is_better else before / after
        return f"× {k:.1f}"

    rows = [
        ("RPS, всего", fmt(b["rps"]), fmt(c["rps"]), ratio(b["rps"], c["rps"], True)),
        ("RPS, GET /menu/items", fmt(b["menu_rps"]), fmt(c["menu_rps"]), ratio(b["menu_rps"], c["menu_rps"], True)),
        ("Среднее время ответа, мс", fmt(b["avg"]), fmt(c["avg"]), ratio(b["avg"], c["avg"], False)),
        ("Медиана (p50), мс", fmt(b["p50"]), fmt(c["p50"]), ratio(b["p50"], c["p50"], False)),
        ("95-й перцентиль, мс", fmt(b["p95"]), fmt(c["p95"]), ratio(b["p95"], c["p95"], False)),
        ("99-й перцентиль, мс", fmt(b["p99"]), fmt(c["p99"]), ratio(b["p99"], c["p99"], False)),
        ("Ошибки, %", fmt(b["fail_pct"], 2), fmt(c["fail_pct"], 2), ""),
        ("Транзакций в PostgreSQL за прогон", fmt(b["pg_tx"]), fmt(c["pg_tx"]), ratio(b["pg_tx"], c["pg_tx"], False)),
        ("CPU контейнера PostgreSQL, % (среднее)", fmt(b["db_cpu"]), fmt(c["db_cpu"]), ""),
        ("Load average 1 мин (среднее / макс.)", f"{b['load_avg']:.1f} / {b['load_max']:.1f}",
         f"{c['load_avg']:.1f} / {c['load_max']:.1f}", ""),
        ("Попаданий / промахов в Redis", f"{fmt(b['redis_hits'])} / {fmt(b['redis_misses'])}",
         f"{fmt(c['redis_hits'])} / {fmt(c['redis_misses'])}", ""),
    ]
    lines = ["| Метрика | Без кеша | С кешем | Изменение |", "|---|---:|---:|---:|"]
    lines += [f"| {a} | {b_} | {c_} | {d} |" for a, b_, c_, d in rows]
    return "\n".join(lines) + "\n"


WORKERS = 1


def main() -> None:
    global WORKERS
    data = {mode: summary(mode) for mode in MODES}
    WORKERS = data["cached"]["workers"]
    line_chart("rps.png", "rps", "Пропускная способность при росте нагрузки", "запросов/с")
    line_chart("latency_p95.png", "p95", "95-й перцентиль времени ответа", "мс (логарифмическая шкала)", log=True)
    bars(data)
    (RESULTS / "summary.md").write_text(table(data), encoding="utf-8")
    print(table(data))


if __name__ == "__main__":
    main()
