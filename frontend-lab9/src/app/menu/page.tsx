import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Меню",
  description: "Витрина «Сириус.Еды»: блюда кампуса из REST API.",
};

// TODO (6–7 баллов): реализуйте SSR списка блюд.
// 1) Импортируйте getMenuItems из "@/lib/api" и DishCard из "@/components/DishCard".
// 2) Сделайте компонент async и получите данные: const items = await getMenuItems();
// 3) Отрендерите список: items.map((item) => <DishCard key={item.id} item={item} />).
// 4) Проверьте SSR: Ctrl+U на /menu или ./check.sh — названия блюд должны быть в HTML.
//
// НА 8 БАЛЛОВ добавьте в этот файл: export const revalidate = 60;
export default function MenuPage() {
  return (
    <main className="page-shell">
      <section className="empty-state">
        <span aria-hidden="true">🍽️</span>
        <h3>Витрина ещё не реализована</h3>
        <p>
          Откройте src/app/menu/page.tsx и выполните задания из комментария TODO.
          Данные придут из REST API по адресу из .env.local.
        </p>
      </section>
    </main>
  );
}
