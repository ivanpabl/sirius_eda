"""
Преобразование ORM-моделей SQLAlchemy в доменные сущности.
Используется только реализациями репозиториев для PostgreSQL.
"""
from datetime import timezone

from app import models
from app.core import entities


def user_to_entity(row: models.User) -> entities.User:
    return entities.User(
        id=row.id,
        email=row.email,
        phone=row.phone,
        balance=row.balance,
        is_blocked=row.is_blocked,
        role=row.role.name,
        password_hash=row.password_hash,
    )


def menu_item_to_entity(row: models.MenuItem) -> entities.MenuItem:
    return entities.MenuItem(
        id=row.id,
        name=row.name,
        price=row.price,
        is_available=row.is_available,
        category_id=row.category_id,
    )


def category_to_entity(row: models.Category) -> entities.Category:
    return entities.Category(id=row.id, name=row.name)


def order_to_entity(row: models.Order) -> entities.Order:
    return entities.Order(
        id=row.id,
        user_id=row.user_id,
        item_id=row.item_id,
        quantity=row.quantity,
        status=row.status,
        total_cost=row.total_cost,
        created_at=row.created_at,
    )


def delivery_to_entity(row: models.Delivery) -> entities.Delivery:
    return entities.Delivery(
        id=row.id,
        order_id=row.order_id,
        courier_id=row.courier_id,
        status=row.status,
    )


def refresh_token_to_entity(row: models.RefreshToken) -> entities.RefreshToken:
    expires_at = row.expires_at
    # SQLite не хранит часовой пояс — считаем сохранённое время UTC.
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return entities.RefreshToken(
        id=row.id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        expires_at=expires_at,
        is_revoked=row.is_revoked,
    )
