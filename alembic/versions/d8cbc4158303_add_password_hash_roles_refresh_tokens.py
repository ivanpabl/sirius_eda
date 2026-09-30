"""add password_hash, roles, refresh_tokens

RBAC и хранение паролей/refresh-токенов. Существующим пользователям
назначается роль student, а пароль — «заблокирован» (маркер "!" не является
bcrypt-хешем, поэтому ни один пароль с ним не совпадёт). Пароль им задаёт
администратор: python -m app.cli set-password <email>.

Revision ID: d8cbc4158303
Revises: f5b7eccea9f7
Create Date: 2026-09-30 16:09:06.907304

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8cbc4158303'
down_revision: Union[str, Sequence[str], None] = 'f5b7eccea9f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Маркер «пароль не задан»: вход с ним невозможен.
LOCKED_PASSWORD = "!"


def upgrade() -> None:
    """Upgrade schema."""
    # Создаём таблицу ролей.
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), unique=True, nullable=False),
    )

    # Добавляем колонки в users. Пока nullable=True — заполним ниже.
    op.add_column("users", sa.Column("password_hash", sa.String(), nullable=True))
    op.add_column("users", sa.Column("role_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_users_role", "users", "roles", ["role_id"], ["id"])

    # Создаём таблицу refresh-токенов (храним только SHA-256 токена).
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(), unique=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_revoked", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])

    # Заполняем роли.
    op.execute(
        "INSERT INTO roles (name) VALUES ('student'), ('cook'), ('courier'), ('admin')"
    )
    # Назначаем всем существующим пользователям роль student.
    op.execute(
        "UPDATE users SET role_id = (SELECT id FROM roles WHERE name = 'student')"
    )
    # У существующих пользователей пароля не было: без этого шага
    # NOT NULL ниже упал бы на уже имеющихся строках.
    op.execute(
        sa.text("UPDATE users SET password_hash = :locked WHERE password_hash IS NULL")
        .bindparams(locked=LOCKED_PASSWORD)
    )

    # Теперь можно сделать колонки обязательными.
    op.alter_column("users", "role_id", nullable=False)
    op.alter_column("users", "password_hash", nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_constraint("fk_users_role", "users", type_="foreignkey")
    op.drop_column("users", "role_id")
    op.drop_column("users", "password_hash")
    op.drop_table("roles")
