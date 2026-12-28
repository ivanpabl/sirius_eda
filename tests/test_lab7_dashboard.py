def test_lab7_page_and_assets_are_served(client):
    page = client.get("/lab7")
    assert page.status_code == 200
    assert "Критерии защиты" in page.text
    assert "0—3" in page.text
    assert "Transactional Outbox" in page.text

    stylesheet = client.get("/lab7/assets/app.css")
    script = client.get("/lab7/assets/app.js")
    assert stylesheet.status_code == 200
    assert "rubric-row" in stylesheet.text
    assert script.status_code == 200
    assert "/lab7/api/status" in script.text
    assert client.get("/lab7/assets/secrets.txt").status_code == 404


def test_lab7_status_requires_admin(client, student, staff):
    forbidden = client.get("/lab7/api/status", headers=student)
    assert forbidden.status_code == 403

    unauthenticated = client.get("/lab7/api/status")
    assert unauthenticated.status_code == 401


def test_lab7_status_returns_bounded_db_summary_for_admin(client, backend, student, staff, monkeypatch):
    client.post("/users/1/topup", params={"amount": 200}, headers=student)
    client.post("/menu/items", json={"name": "Demo", "price": 20}, headers=staff["cook"])
    client.post("/orders/create", json={"item_id": 1, "quantity": 1}, headers=student)
    client.post("/kitchen/orders/1/confirm", headers=staff["cook"])
    from app.modules.lab7_dashboard import router as dashboard

    monkeypatch.setattr(dashboard, "_broker_status", lambda: {
        "available": True,
        "version": "3.13.7",
        "required_bindings_ready": True,
        "queues": [
            {"name": "kitchen.order_paid", "exists": True, "messages_ready": 0,
             "messages_unacknowledged": 0, "consumers": 1},
            {"name": "delivery.order_paid", "exists": True, "messages_ready": 0,
             "messages_unacknowledged": 0, "consumers": 1},
            {"name": "orders.delivery_failed", "exists": True, "messages_ready": 0,
             "messages_unacknowledged": 0, "consumers": 1},
            {"name": "orders.order_cancelled", "exists": True, "messages_ready": 0,
             "messages_unacknowledged": 0, "consumers": 1},
        ],
    })

    response = client.get("/lab7/api/status", headers=staff["admin"])
    assert response.status_code == 200
    data = response.json()
    assert data["broker"]["required_queues_ready"] is True
    assert data["broker"]["required_bindings_ready"] is True
    assert set(data["consumers"]) == {"kitchen", "delivery", "saga", "cancelled"}
    assert data["orders"]["by_status"].get("paid") == 1
    assert data["outbox"]["pending"] == 1
    assert len(data["outbox"]["recent"]) <= 8
    assert len(data["recent_processed"]) <= 12
    assert "payload" not in data["outbox"]["recent"][0] if data["outbox"]["recent"] else True


def test_lab7_status_degrades_gracefully_when_rabbitmq_management_unavailable(client, staff, monkeypatch):
    from app.modules.lab7_dashboard import router as dashboard

    monkeypatch.setattr(dashboard, "_rabbitmq_request", lambda path: (_ for _ in ()).throw(ConnectionError("unavailable")))
    response = client.get("/lab7/api/status", headers=staff["admin"])
    assert response.status_code == 200
    data = response.json()
    assert data["broker"]["available"] is False
    assert data["broker"]["required_queues_ready"] is False
    assert data["broker"]["queues"] == []
