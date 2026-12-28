import Link from "next/link";
import type { MenuItem } from "@/lib/menu";

const currency = new Intl.NumberFormat("ru-RU", {
  style: "currency",
  currency: "RUB",
  maximumFractionDigits: 0,
});

export function MenuItemCard({ item, index = 0 }: { item: MenuItem; index?: number }) {
  return (
    <article className="menu-card" style={{ animationDelay: `${index * 70}ms` }}>
      <div className="card-topline">
        <span className="item-number">№ {String(item.id).padStart(2, "0")}</span>
        <span className={item.is_available ? "status status-available" : "status status-unavailable"}>
          <span className="status-dot" />
          {item.is_available ? "Сегодня в меню" : "Скоро вернётся"}
        </span>
      </div>
      <div className="dish-art" aria-hidden="true">
        <span>{item.name.trim().charAt(0).toLocaleUpperCase("ru-RU")}</span>
      </div>
      <div className="card-info">
        <div>
          <h2>{item.name}</h2>
          <p className="item-caption">Приготовлено с заботой</p>
        </div>
        <p className="price">{currency.format(item.price)}</p>
      </div>
      <Link className="card-link" href={`/menu/${item.id}`} aria-label={`Подробнее о блюде ${item.name}`}>
        Подробнее <span aria-hidden="true">↗</span>
      </Link>
    </article>
  );
}
