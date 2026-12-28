# ЛР9 — локальная observability-панель Sirius Food

Визуальная часть использует дизайн-кит из `sirius-food-frontend.zip` (Next.js App Router, компоненты и CSS-токены) и добавляет страницу `/observability` для перехода к Grafana, Prometheus и метрикам API. Исходник ZIP оставлен отдельно в `/home/pablo/Documents/sirius-food-frontend-zip-inspection`; рабочая копия интеграции находится здесь. Публичная витрина ЛР8 остаётся в `frontend/`.

## Локальный запуск

Сначала из корня репозитория запустите API/monitoring по инструкции [ЛР9](../docs/lab9-README.md). Затем в этой папке:

```bash
npm install
cp .env.example .env.local
npm run dev -- --hostname 127.0.0.1 --port 3100
```

Откройте [http://127.0.0.1:3100/observability](http://127.0.0.1:3100/observability). Страница открывает Grafana dashboard, Prometheus targets и API `/metrics` в отдельных вкладках. По умолчанию ссылки ведут на `127.0.0.1`; при изменении локальных портов поправьте `.env.local` и перезапустите Next.js. Не используйте здесь production/staging URL или секреты.

## Локальные переменные

`API_URL` задаёт REST API для server-side fetch; `NEXT_PUBLIC_API_URL` нужен браузерной ссылке на API docs и допустим только как публичный адрес. `GRAFANA_URL`, `PROMETHEUS_URL`, `METRICS_URL` задают ссылки инструментов мониторинга. В `.env.example` приведены несекретные локальные значения. API `/metrics` возвращает Prometheus exposition format, он предназначен для чтения Prometheus/Grafana, не JSON-клиентом браузерной страницы.

## Архив и использованные части

ZIP содержит дизайн-кит для ЛР8, а не готовую observability-панель. Здесь сохранены его `globals.css`, корневой layout, шапка/подвал и оформление hero/tech-panel. Поверх этого добавлены `/observability`, локальные ссылки на monitoring-сервисы и адаптивная схема цепочки HTTP → event → queue. TODO-заглушки архива по SSR-меню намеренно не запускаются на главном маршруте ЛР9.

## Проверка

```bash
npm run build
npm run start -- --hostname 127.0.0.1 --port 3100
```

Проверьте `/observability`: страница должна отрендериться на сервере и содержать локальные ссылки на Grafana, Prometheus и `/metrics`. Статусы самих сервисов проверяются по адресам из [инструкции ЛР9](../docs/lab9-README.md); frontend не подменяет Grafana UI и не парсит Prometheus-формат самостоятельно.
