import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Observability · Лабораторная 9",
  description: "Локальный мониторинг Sirius Food: Prometheus, Grafana и метрики API.",
};

const links = [
  {
    number: "01",
    title: "Дашборд Grafana",
    description: "HTTP-запросы и p95 задержка, глубина очередей RabbitMQ, consumers и события.",
    href: process.env.GRAFANA_URL ?? "http://127.0.0.1:3000/d/sirius-lab9/sirius-food-lab-9-observability",
    action: "Открыть панели",
  },
  {
    number: "02",
    title: "Prometheus",
    description: "Состояние scrape targets и запросы к метрикам локальных сервисов.",
    href: process.env.PROMETHEUS_URL ?? "http://127.0.0.1:9090/targets",
    action: "Проверить targets",
  },
  {
    number: "03",
    title: "Метрики API",
    description: "Экспорт HTTP RED-метрик и счётчиков событий в формате Prometheus.",
    href: process.env.METRICS_URL ?? "http://127.0.0.1:8001/metrics",
    action: "Открыть /metrics",
  },
];

export default function ObservabilityPage() {
  return (
    <main className="page-shell observability-page">
      <section className="hero-panel observability-hero">
        <div>
          <p className="hero-kicker"><span /> ЛАБОРАТОРНАЯ РАБОТА № 9</p>
          <h1>Видеть систему.<br /><em>Понимать события.</em></h1>
          <p className="hero-description">
            Локальная панель observability для Sirius Food: от HTTP-запроса до обработки события в RabbitMQ.
          </p>
          <a className="hero-link" href={links[0].href} target="_blank" rel="noreferrer">
            Открыть Grafana <span aria-hidden="true">↗</span>
          </a>
        </div>
        <div className="observability-art" aria-hidden="true">
          <div className="observability-orbit observability-orbit--outer" />
          <div className="observability-orbit observability-orbit--inner" />
          <div className="observability-core"><span>trace</span><strong>↗</strong><small>correlation id</small></div>
          <span className="observability-node observability-node--http">HTTP</span>
          <span className="observability-node observability-node--event">EVENT</span>
          <span className="observability-node observability-node--queue">QUEUE</span>
        </div>
        <span className="hero-side-note">LOCAL / OBSERVABILITY</span>
      </section>

      <section className="tech-panel observability-facts" aria-label="Ключевые компоненты">
        <div className="tech-panel__intro">
          <span className="tech-panel__kicker">СКВОЗНАЯ НАБЛЮДАЕМОСТЬ</span>
          <strong>Один correlation ID<br />на всём пути запроса</strong>
        </div>
        <div className="tech-fact"><span className="tech-fact__number">01</span><div><strong>FastAPI</strong><small>HTTP RED metrics</small></div></div>
        <div className="tech-fact"><span className="tech-fact__number">02</span><div><strong>RabbitMQ</strong><small>queues & consumers</small></div></div>
        <div className="tech-fact"><span className="tech-fact__number">03</span><div><strong>JSON logs</strong><small>event correlation</small></div></div>
      </section>

      <section className="menu-section observability-resources">
        <div className="section-heading">
          <div>
            <p className="eyebrow">ИНСТРУМЕНТЫ <span className="eyebrow-line" /></p>
            <h2>Пульс системы<span className="heading-period">.</span></h2>
            <p className="section-description">Все ссылки ведут на локальные сервисы разработки.</p>
          </div>
          <span className="ssr-note__badge"><i /> LOCAL SERVICES</span>
        </div>
        <div className="dish-grid observability-grid">
          {links.map((link) => (
            <article className="dish-card observability-card" key={link.number}>
              <div className="observability-card__top"><span>{link.number}</span><span aria-hidden="true">↗</span></div>
              <div className="dish-card__content">
                <h3 className="dish-card__title">{link.title}</h3>
                <p className="dish-card__note">{link.description}</p>
                <a className="observability-card__link" href={link.href} target="_blank" rel="noreferrer">
                  {link.action}<span aria-hidden="true"> ↗</span>
                </a>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="ssr-note observability-note">
        <span className="ssr-note__icon" aria-hidden="true">↗</span>
        <div><strong>Trace the request. Follow the event.</strong><p>Сравните X-Correlation-ID в JSON-логах API и consumers; метрики и dashboard доступны в Grafana.</p></div>
        <a className="ssr-note__link" href={links[2].href} target="_blank" rel="noreferrer">Метрики API <span>↗</span></a>
      </section>
    </main>
  );
}
