#!/usr/bin/env bash
# Пачка заказов для демонстрации фоновых задач во Flower (лабораторная № 5).
#
#   scripts/demo_orders.sh            # 15 заказов от lab-student@sirius.ru
#   scripts/demo_orders.sh 30
#
# Каждый заказ — три задачи (PDF, email, SMS); заказ с номером, кратным 5,
# даёт упавшее письмо: 3 ретрая, затем DLQ. Параметры: EMAIL, PASSWORD, HOST.
set -euo pipefail

COUNT=${1:-15}
EMAIL=${EMAIL:-lab-student@sirius.ru}
PASSWORD=${PASSWORD:-password123}
HOST=${HOST:-http://127.0.0.1:8000}

TOKEN=$(curl -sf -X POST "$HOST/auth/login" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}" |
  python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')

for _ in $(seq 1 "$COUNT"); do
  curl -s -w "  %{time_total} с\n" -X POST "$HOST/orders/create" \
    -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    -d '{"item_id": 1, "quantity": 1}'
done
echo "Создано заказов: $COUNT — смотрите http://localhost:5555"
