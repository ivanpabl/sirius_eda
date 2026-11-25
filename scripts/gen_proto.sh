#!/usr/bin/env bash
# Генерация Python-кода из контракта proto/delivery.proto (лабораторная № 6).
#   delivery_pb2.py       — классы сообщений;
#   delivery_pb2.pyi      — подсказки типов для IDE;
#   delivery_pb2_grpc.py  — Stub (клиент) и Servicer (сервер).
# Запускать после каждого изменения .proto; сгенерированные файлы — в Git,
# чтобы проект запускался без grpcio-tools.
set -euo pipefail
cd "$(dirname "$0")/.."
python -m grpc_tools.protoc -Iproto --python_out=. --pyi_out=. --grpc_python_out=. proto/delivery.proto
echo "Сгенерированы delivery_pb2.py, delivery_pb2.pyi, delivery_pb2_grpc.py"
