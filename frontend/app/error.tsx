"use client";

export default function Error({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="page-shell error-shell" role="alert">
      <p className="eyebrow">НЕ УДАЛОСЬ ЗАГРУЗИТЬ <span className="eyebrow-line" /></p>
      <h1>Похоже, меню<br /><span>временно недоступно.</span></h1>
      <p>Проверьте соединение с сервером и попробуйте ещё раз.</p>
      <button className="retry-button" onClick={() => reset()}>Попробовать снова <span aria-hidden="true">↻</span></button>
    </div>
  );
}
