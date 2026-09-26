"""
Преобразование ORM-моделей SQLAlchemy в доменные сущности.
Используется только реализациями репозиториев для PostgreSQL.
"""
from app import models
from app.core import entities


def user_to_entity(row: models.User) -> entities.User:
    return entities.User(
        id=row.id,
        email=row.email,
        phone=row.phone,
        balance=row.balance,
        is_blocked=row.is_blocked,
    )


def menu_item_to_entity(row: models.MenuItem) -> entities.MenuItem:
    return entities.MenuItem(
        id=row.id,
        name=row.name,
        price=row.price,
        is_available=row.is_available,
    )


def order_to_entity(row: models.Order) -> entities.Order:
    return entities.Order(
        id=row.id,
        user_id=row.user_id,
        item_id=row.item_id,
        quantity=row.quantity,
        status=row.status,
    )


def delivery_to_entity(row: models.Delivery) -> entities.Delivery:
    return entities.Delivery(
        id=row.id,
        order_id=row.order_id,
        courier_id=row.courier_id,
        status=row.status,
    )
