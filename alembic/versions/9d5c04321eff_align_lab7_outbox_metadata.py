from typing import Sequence, Union

from alembic import op
revision: str = "9d5c04321eff"
down_revision: Union[str, Sequence[str], None] = "2b41c9d20f7a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("outbox_events_event_id_key", "outbox_events", type_="unique")
    op.drop_index("ix_outbox_events_event_id", table_name="outbox_events")
    op.create_index("ix_outbox_events_event_id", "outbox_events", ["event_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_outbox_events_event_id", table_name="outbox_events")
    op.create_index("ix_outbox_events_event_id", "outbox_events", ["event_id"])
    op.create_unique_constraint("outbox_events_event_id_key", "outbox_events", ["event_id"])
