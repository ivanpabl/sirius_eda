import Link from "next/link";

type PageProps = {
  // В Next.js 16 params — это Promise.
  params: Promise<{ id: string }>;
};

// TODO (6–7 баллов): реализуйте SSR карточки блюда.
// 1) const { id } = await params;              // обязательно дождаться params
// 2) const item = await getMenuItem(id);       // из "@/lib/api"
// 3) if (!item) notFound();                    // из "next/navigation"
// 4) Отрендерите название, категорию и цену (formatPrice, presentDish, DishArtwork).
// 5) Проверка: Ctrl+U на /menu/2 — название и цена в HTML; /menu/999999 — 404.
//
// НА 8 БАЛЛОВ добавьте в этот файл: export const revalidate = 60;
// НА 9 БАЛЛОВ (вариант А) добавьте generateMetadata с title, description и openGraph.
export default async function MenuItemPage({ params }: PageProps) {
  const { id } = await params;

  return (
    <main className="page-shell detail-page">
      <div className="breadcrumbs">
        <Link href="/menu">Меню</Link>
        <span aria-hidden="true">/</span>
        <span>блюдо #{id}</span>
      </div>
      <section className="empty-state">
        <span aria-hidden="true">🍽️</span>
        <h3>Карточка блюда ещё не реализована</h3>
        <p>
          Откройте src/app/menu/[id]/page.tsx и выполните задания из комментария TODO.
        </p>
      </section>
    </main>
  );
}
