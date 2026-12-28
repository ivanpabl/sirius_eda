import type { Metadata } from "next";
import { CsrMenu } from "@/components/csr-menu";

export const metadata: Metadata = {
  title: "Меню — загрузка в браузере",
  description: "Демонстрационная версия меню с загрузкой данных на клиенте.",
};

export default function CsrMenuPage() {
  return (
    <div className="page-shell csr-page">
      <section className="csr-hero">
        <p className="eyebrow">СРАВНЕНИЕ РЕНДЕРИНГА <span className="eyebrow-line" /></p>
        <h1>Меню в вашем<br /><span>браузере.</span></h1>
        <p>Эта версия загружает позиции после открытия страницы — сравните её с серверной версией.</p>
        <span className="render-badge">CLIENT SIDE RENDERING</span>
      </section>
      <section className="menu-section csr-menu-section">
        <div className="section-heading"><div><p className="eyebrow">НАШЕ МЕНЮ <span className="eyebrow-line" /></p><h2>Выбирайте <span>любимое.</span></h2></div><span className="csr-tag">ДАННЫЕ ИЗ БРАУЗЕРА</span></div>
        <CsrMenu />
      </section>
    </div>
  );
}
