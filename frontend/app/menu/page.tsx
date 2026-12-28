import type { Metadata } from "next";
import { connection } from "next/server";
import { MenuItemCard } from "@/components/menu-item-card";
import { getMenuItems } from "@/lib/menu";

export const metadata: Metadata = {
  title: "Меню",
  description: "Посмотрите меню Сириус.Еда: блюда, цены и наличие сегодня.",
};

export default async function MenuPage() {
  await connection();
  const items = await getMenuItems();

  return (
    <div className="page-shell">
      <section className="menu-hero">
        <div className="hero-copy">
          <p className="eyebrow"><span /> КАФЕ СИРИУС.ЕДА <span className="eyebrow-line" /></p>
          <h1>Хороший вкус<br />собирает <span>вместе.</span></h1>
          <p className="hero-description">Блюда, которые хочется разделить.<br />Выбирайте своё — мы уже готовим.</p>
          <a className="hero-link" href="#menu-list">Открыть меню <span aria-hidden="true">↓</span></a>
        </div>
        <div className="hero-visual" aria-hidden="true">
          <div className="visual-plate"><div className="plate-center"><span>с.</span></div></div>
          <div className="visual-orbit orbit-one" />
          <div className="visual-orbit orbit-two" />
          <span className="visual-spark spark-one">✳</span>
          <span className="visual-spark spark-two">✳</span>
          <span className="visual-label label-top">СВЕЖЕЕ<br />КАЖДЫЙ ДЕНЬ</span>
          <span className="visual-label label-bottom">СО ВКУСОМ<br />И ЗАБОТОЙ</span>
        </div>
        <span className="hero-side-note">МЕНЮ / 2026</span>
      </section>

      <section id="menu-list" className="menu-section">
        <div className="section-heading">
          <div>
            <p className="eyebrow">НАШЕ МЕНЮ <span className="eyebrow-line" /></p>
            <h2>Выбирайте <span>любимое.</span></h2>
          </div>
          <p className="section-count"><strong>{String(items.length).padStart(2, "0")}</strong> позиций<br />в меню</p>
        </div>
        {items.length ? (
          <div className="menu-grid">
            {items.map((item, index) => <MenuItemCard key={item.id} item={item} index={index} />)}
          </div>
        ) : (
          <div className="empty-state"><span>☼</span><h3>Меню обновляется</h3><p>Скоро здесь появятся наши блюда.</p></div>
        )}
      </section>
      <section className="closing-note"><span className="closing-star">✳</span><p>Еда — это больше, чем еда.<br /><span>Это маленький повод собраться.</span></p><span className="closing-star">✳</span></section>
    </div>
  );
}
