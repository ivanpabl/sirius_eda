"use client";

import { useEffect, useState } from "react";
import { MenuItemCard } from "@/components/menu-item-card";
import { menuApiUrl, type MenuItem } from "@/lib/menu";

type LoadState = "loading" | "ready" | "error";

export function CsrMenu() {
  const [items, setItems] = useState<MenuItem[]>([]);
  const [state, setState] = useState<LoadState>("loading");

  useEffect(() => {
    const controller = new AbortController();
    fetch(menuApiUrl("/menu/items"), { cache: "no-store", signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`Menu API returned HTTP ${response.status}`);
        return response.json() as Promise<MenuItem[]>;
      })
      .then((data) => {
        setItems(data);
        setState("ready");
      })
      .catch((error: unknown) => {
        if (error instanceof Error && error.name === "AbortError") return;
        setState("error");
      });
    return () => controller.abort();
  }, []);

  if (state === "loading") {
    return <div className="csr-state" role="status"><span className="loading-mark">с.</span><h2>Загружаем меню<span>.</span></h2><p>Запрос выполняется в браузере</p></div>;
  }

  if (state === "error") {
    return <div className="csr-state" role="alert"><h2>Не удалось загрузить меню</h2><p>Проверьте доступность API и обновите страницу.</p><button className="retry-button" onClick={() => window.location.reload()}>Попробовать снова <span aria-hidden="true">↻</span></button></div>;
  }

  return items.length ? <div className="menu-grid">{items.map((item, index) => <MenuItemCard key={item.id} item={item} index={index} />)}</div> : <div className="empty-state"><span>☼</span><h3>Меню обновляется</h3><p>Скоро здесь появятся наши блюда.</p></div>;
}
