"""menu categories

Категории меню (лабораторная № 4: кеш menu:category:{id}).
У существующих блюд категория не задана (category_id = NULL).

Revision ID: 7f8b42b232d3
Revises: a217a887a7eb
Create Date: 2026-10-19 14:22:25.859544

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7f8b42b232d3'
down_revision: Union[str, Sequence[str], None] = 'a217a887a7eb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('categories',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.add_column('menu_items', sa.Column('category_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_menu_items_category_id'), 'menu_items', ['category_id'], unique=False)
    op.create_foreign_key("fk_menu_items_category", 'menu_items', 'categories', ['category_id'], ['id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("fk_menu_items_category", 'menu_items', type_='foreignkey')
    op.drop_index(op.f('ix_menu_items_category_id'), table_name='menu_items')
    op.drop_column('menu_items', 'category_id')
    op.drop_table('categories')
