"""orders total_cost

Сумма, списанная за заказ. Нужна для корректного возврата при отмене:
возврат не должен зависеть от последующего изменения цены в меню.

Revision ID: a217a887a7eb
Revises: d8cbc4158303
Create Date: 2026-09-30 16:09:25.891882

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a217a887a7eb'
down_revision: Union[str, Sequence[str], None] = 'd8cbc4158303'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "orders",
        sa.Column("total_cost", sa.Float(), nullable=False, server_default="0"),
    )
    # Для уже существующих заказов — по текущей цене блюда.
    op.execute(
        "UPDATE orders SET total_cost = orders.quantity * menu_items.price "
        "FROM menu_items WHERE menu_items.id = orders.item_id"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("orders", "total_cost")
