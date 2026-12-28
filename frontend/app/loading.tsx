export default function Loading() {
  return (
    <div className="page-shell loading-shell" role="status" aria-live="polite">
      <span className="loading-mark">с.</span>
      <h1>Собираем меню<span>.</span></h1>
      <p>Свежие блюда уже на подходе</p>
      <div className="loading-track"><span /></div>
    </div>
  );
}
