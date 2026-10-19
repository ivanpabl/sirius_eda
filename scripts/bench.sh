#!/usr/bin/env bash
# Замер «до/после» кеширования: один и тот же Locust-сценарий против
# приложения с выключенным (baseline) и включённым (cached) кешем.
#
#   scripts/bench.sh                 # оба режима
#   scripts/bench.sh baseline        # один режим
#
# Параметры (переменные окружения): USERS=500 SPAWN_RATE=10 RUN_TIME=150s
# PORT=8000 WORKERS=1 (число процессов uvicorn).
# Результаты: docs/lab4/results/workers-<WORKERS>/<режим>_*.csv, <режим>.html, …
# Графики и таблица: python -m scripts.bench_report docs/lab4/results/workers-<WORKERS>
set -euo pipefail
cd "$(dirname "$0")/.."

USERS=${USERS:-500}
SPAWN_RATE=${SPAWN_RATE:-10}
RUN_TIME=${RUN_TIME:-150s}
PORT=${PORT:-8000}
WORKERS=${WORKERS:-1}
DB_CONTAINER=${DB_CONTAINER:-labs_clean_architecture-db-1}
REDIS_CONTAINER=${REDIS_CONTAINER:-labs_clean_architecture-redis-1}
OUT=docs/lab4/results/workers-$WORKERS
mkdir -p "$OUT"

# DATABASE_URL и прочее — из .env; DEBUG=False: без SQL-логов и Swagger, как в продакшене.
export DEBUG=False

psql_value() {
  docker exec "$DB_CONTAINER" psql -U sirius sirius_food -tAc "$1" | tr -d ' '
}

pg_transactions() {
  psql_value "select xact_commit + xact_rollback from pg_stat_database where datname = 'sirius_food'"
}

redis_stat() {
  docker exec "$REDIS_CONTAINER" redis-cli info stats | tr -d '\r' | awk -F: -v k="$1" '$1 == k {print $2}'
}

run_mode() {
  local mode=$1 cache_enabled
  case $mode in
    baseline) cache_enabled=False ;;
    cached) cache_enabled=True ;;
    *) echo "неизвестный режим: $mode" >&2; exit 1 ;;
  esac
  echo "=== $mode: $USERS пользователей, +$SPAWN_RATE/с, $RUN_TIME, воркеров uvicorn: $WORKERS"

  # Холодный старт: кеш меню пуст, его заполнит прогрев (в режиме cached).
  docker exec "$REDIS_CONTAINER" sh -c "redis-cli --scan --pattern 'menu:*' | xargs -r redis-cli del" >/dev/null

  CACHE_ENABLED=$cache_enabled uvicorn app.main:app --port "$PORT" --workers "$WORKERS" --no-access-log \
    >"$OUT/${mode}_uvicorn.log" 2>&1 &
  local server=$!
  # Дождаться остановки: иначе следующий режим не сможет занять порт.
  trap "kill $server 2>/dev/null; wait $server 2>/dev/null || true" RETURN
  until curl -sf "http://127.0.0.1:$PORT/menu/categories" >/dev/null; do
    if ! kill -0 "$server" 2>/dev/null; then
      echo "сервер не запустился, см. $OUT/${mode}_uvicorn.log" >&2
      exit 1
    fi
    sleep 0.5
  done

  local tx_before hits_before misses_before
  tx_before=$(pg_transactions)
  hits_before=$(redis_stat keyspace_hits)
  misses_before=$(redis_stat keyspace_misses)

  # Фоновый сбор load average и CPU контейнера PostgreSQL каждые 5 секунд.
  : >"$OUT/${mode}_system.csv"
  (
    while true; do
      echo "$(date +%s),$(cut -d' ' -f1 /proc/loadavg),$(docker stats --no-stream --format '{{.CPUPerc}}' "$DB_CONTAINER" | tr -d '%')" \
        >>"$OUT/${mode}_system.csv"
      sleep 5
    done
  ) &
  local sampler=$!

  # --processes 4: генератор нагрузки не должен сам стать узким местом.
  # --reset-stats: итоговая статистика — после выхода на все USERS пользователей.
  locust -f locustfile.py --headless --host "http://127.0.0.1:$PORT" \
    -u "$USERS" -r "$SPAWN_RATE" -t "$RUN_TIME" --processes 4 --reset-stats \
    --csv "$OUT/$mode" --csv-full-history --html "$OUT/$mode.html" \
    --loglevel WARNING --only-summary || true

  kill $sampler 2>/dev/null || true

  local tx_after hits_after misses_after
  tx_after=$(pg_transactions)
  hits_after=$(redis_stat keyspace_hits)
  misses_after=$(redis_stat keyspace_misses)
  cat >"$OUT/${mode}_metrics.json" <<EOF
{
  "mode": "$mode",
  "users": $USERS,
  "workers": $WORKERS,
  "spawn_rate": $SPAWN_RATE,
  "run_time": "$RUN_TIME",
  "pg_transactions": $((tx_after - tx_before)),
  "redis_hits": $((hits_after - hits_before)),
  "redis_misses": $((misses_after - misses_before))
}
EOF
  echo "PostgreSQL транзакций за прогон: $((tx_after - tx_before))"
}

modes=("$@")
[ ${#modes[@]} -eq 0 ] && modes=(baseline cached)
for mode in "${modes[@]}"; do
  run_mode "$mode"
done
