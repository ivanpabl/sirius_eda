"""orders created_at, task_logs

Лабораторная № 5 (Celery). orders.created_at — по нему Celery Beat считает
статистику заказов за день; у существующих заказов — время миграции.
task_logs — журнал фоновых задач, старые записи чистит Celery Beat.

Revision ID: 16ce69e75758
Revises: 7f8b42b232d3
Create Date: 2026-10-23 13:26:54.998793

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '16ce69e75758'
down_revision: Union[str, Sequence[str], None] = '7f8b42b232d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('task_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('task_id', sa.String(length=64), nullable=False),
    sa.Column('task_name', sa.String(length=100), nullable=False),
    sa.Column('order_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('detail', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_task_logs_created_at'), 'task_logs', ['created_at'], unique=False)
    op.create_index(op.f('ix_task_logs_order_id'), 'task_logs', ['order_id'], unique=False)
    op.create_index(op.f('ix_task_logs_task_id'), 'task_logs', ['task_id'], unique=False)
    op.add_column('orders', sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.create_index(op.f('ix_orders_created_at'), 'orders', ['created_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_orders_created_at'), table_name='orders')
    op.drop_column('orders', 'created_at')
    op.drop_index(op.f('ix_task_logs_task_id'), table_name='task_logs')
    op.drop_index(op.f('ix_task_logs_order_id'), table_name='task_logs')
    op.drop_index(op.f('ix_task_logs_created_at'), table_name='task_logs')
    op.drop_table('task_logs')
