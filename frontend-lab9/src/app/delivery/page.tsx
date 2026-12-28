"use client";

import { useEffect, useRef, useState } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export default function DeliveryPage() {
  const [orderId, setOrderId] = useState("");
  const [token, setToken] = useState("");
  const [status, setStatus] = useState("Ожидание подключения");
  const [connection, setConnection] = useState("Не подключено");
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => () => socketRef.current?.close(), []);

  function connect() {
    socketRef.current?.close();
    if (!orderId.trim() || !token.trim()) {
      setStatus("Укажите номер заказа и access token");
      return;
    }

    const url = new URL(`/ws/orders/${encodeURIComponent(orderId)}`, apiBase);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    url.searchParams.set("access_token", token.trim());
    const socket = new WebSocket(url);
    socketRef.current = socket;
    setConnection("Подключение…");
    setStatus("Ожидание статуса доставки");

    socket.onopen = () => setConnection("Подключено");
    socket.onmessage = (event) => {
      try {
        const update = JSON.parse(event.data) as { status?: string; courier_id?: number | null };
        setStatus(`${update.status ?? "Статус неизвестен"}${update.courier_id ? ` · курьер ${update.courier_id}` : ""}`);
      } catch {
        setStatus("Получено некорректное сообщение");
      }
    };
    socket.onerror = () => setConnection("Ошибка соединения или доступа");
    socket.onclose = (event) => setConnection(`Отключено (${event.code})`);
  }

  return (
    <main className="page-shell">
      <section className="empty-state">
        <h1>Отслеживание доставки</h1>
        <label>
          Номер заказа
          <input value={orderId} onChange={(event) => setOrderId(event.target.value)} inputMode="numeric" />
        </label>
        <label>
          Access token
          <input value={token} onChange={(event) => setToken(event.target.value)} type="password" autoComplete="off" />
        </label>
        <button type="button" onClick={connect}>Подключиться</button>
        <p role="status">Соединение: {connection}</p>
        <p>Доставка: {status}</p>
        <p>Для браузерного WebSocket токен передаётся в query string. Используйте только локальный access token и не делитесь ссылкой с токеном.</p>
      </section>
    </main>
  );
}
