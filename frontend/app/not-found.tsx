import Link from "next/link";

export default function NotFound() {
  return (
    <div className="page-shell error-shell not-found-shell">
      <p className="eyebrow">СТРАНИЦА НЕ НАЙДЕНА <span className="eyebrow-line" /></p>
      <h1>Такого блюда<br /><span>пока нет.</span></h1>
      <p>Возможно, оно уже закончилось или ссылка устарела.</p>
      <Link className="retry-button" href="/menu">Вернуться в меню <span aria-hidden="true">↗</span></Link>
    </div>
  );
}
