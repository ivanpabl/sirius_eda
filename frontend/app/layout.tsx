import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "Сириус.Еда — вкус рядом",
    template: "%s | Сириус.Еда",
  },
  description: "Меню кафе Сириус.Еда: свежие блюда, приготовленные с заботой.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ru">
      <body>
        <header className="site-header">
          <Link className="brand" href="/menu" aria-label="Сириус.Еда — главная">
            <span className="brand-mark">с.</span>
            <span>сириус<span className="brand-period">.</span>еда</span>
          </Link>
          <nav aria-label="Основная навигация">
            <Link href="/menu">Меню</Link>
            <Link href="/menu-csr">CSR версия</Link>
          </nav>
          <Link className="header-note" href="/menu">Хороший день начинается со вкуса <span>↗</span></Link>
        </header>
        <main>{children}</main>
        <footer className="site-footer">
          <span className="footer-brand">сириус.еда</span>
          <span>Просто вкусно. Каждый день.</span>
          <span>© Сириус.Еда</span>
        </footer>
      </body>
    </html>
  );
}
