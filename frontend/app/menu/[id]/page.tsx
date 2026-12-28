import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { MenuItemCard } from "@/components/menu-item-card";
import { getMenuItem, getMenuItems } from "@/lib/menu";

type MenuDetailPageProps = {
  params: Promise<{ id: string }>;
};

export async function generateMetadata({ params }: MenuDetailPageProps): Promise<Metadata> {
  const { id } = await params;
  if (!/^\\d+$/.test(id)) return { title: "Блюдо не найдено" };
  const item = await getMenuItem(id);
  if (!item) return { title: "Блюдо не найдено" };
  return {
    title: item.name,
    description: `${item.name} — ${item.price} ₽. ${item.is_available ? "В наличии сегодня." : "Скоро вернётся в меню."}`,
  };
}

export default async function MenuDetailPage({ params }: MenuDetailPageProps) {
  await connection();
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();

  const item = await getMenuItem(id);
  if (!item) notFound();
  const items = await getMenuItems();

  return (
    <div className="page-shell detail-shell">
      <nav className="breadcrumbs" aria-label="Хлебные крошки">
        <Link href="/menu">Меню</Link><span>/</span><span>{item.name}</span>
      </nav>
      <div className="detail-layout">
        <div className="detail-art" aria-hidden="true"><div className="detail-art-ring"><span>{item.name.trim().charAt(0).toLocaleUpperCase("ru-RU")}</span></div><span className="detail-art-caption">СИРИУС.ЕДА / № {String(item.id).padStart(2, "0")}</span></div>
        <section className="detail-copy">
          <p className="eyebrow">ИЗ НАШЕГО МЕНЮ <span className="eyebrow-line" /></p>
          <h1>{item.name}<span className="detail-period">.</span></h1>
          <p className="detail-description">Готовим с вниманием к каждому ингредиенту. Просто, свежо и с заботой — для хорошего дня.</p>
          <div className="detail-divider" />
          <div className="detail-facts">
            <div><span>СТОИМОСТЬ</span><strong>{new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 0 }).format(item.price)}</strong></div>
            <div><span>НАЛИЧИЕ</span><strong className={item.is_available ? "detail-available" : "detail-unavailable"}>{item.is_available ? "Сегодня в меню" : "Скоро вернётся"}</strong></div>
          </div>
          <Link className="back-link" href="/menu"><span aria-hidden="true">←</span> Вернуться ко всем блюдам</Link>
        </section>
      </div>
      <section className="related-section"><p className="eyebrow">ЕЩЁ В МЕНЮ <span className="eyebrow-line" /></p><div className="menu-grid related-grid">{items.filter((entry) => entry.id !== item.id).slice(0, 3).map((entry, index) => <MenuItemCard key={entry.id} item={entry} index={index} />)}</div></section>
    </div>
  );
}
