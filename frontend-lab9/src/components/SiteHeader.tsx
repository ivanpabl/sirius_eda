import Link from "next/link";

import { PUBLIC_API_URL } from "@/lib/api";

const grafanaUrl = process.env.GRAFANA_URL ?? "http://127.0.0.1:3000/d/sirius-lab9/sirius-food-lab-9-observability";

export function SiteHeader() {
  return (
    <header className="site-header">
      <Link className="brand" href="/menu" aria-label="Сириус.Еда — к меню">
        <span className="brand-mark" aria-hidden="true">с.</span>
        <span className="brand-copy">
          <strong>Сириус.Еда</strong>
          <small>Кухня рядом</small>
        </span>
      </Link>

      <nav className="main-nav" aria-label="Основная навигация">
        <Link href="/observability">Мониторинг <span aria-hidden="true">↗</span></Link>
        <a href={`${PUBLIC_API_URL}/docs`} target="_blank" rel="noreferrer">
          API <span aria-hidden="true">↗</span>
        </a>
      </nav>

      <a className="header-action" href={grafanaUrl} target="_blank" rel="noreferrer">
        Открыть Grafana <span aria-hidden="true">↗</span>
      </a>
    </header>
  );
}
