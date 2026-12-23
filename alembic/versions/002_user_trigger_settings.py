"""user_trigger_settings table for Composio trigger settings and plan tier

Revision ID: 002
Revises: 1a194a2ddc26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "1a194a2ddc26"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_trigger_settings",
        sa.Column("user_id", sa.String(255), primary_key=True),
        sa.Column("tier", sa.String(20), nullable=False, server_default="free"),
        sa.Column("settings", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("user_trigger_settings")
