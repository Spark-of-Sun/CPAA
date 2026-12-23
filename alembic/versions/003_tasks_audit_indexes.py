"""action_items and audit_logs tables; restore user_id indexes dropped in 1a194a2ddc26

Revision ID: 003
Revises: 002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "action_items",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("assignee", sa.String(120), nullable=True),
        sa.Column("priority", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("due_has_time", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("remind_at", sa.DateTime(), nullable=True),
        sa.Column("reminded_at", sa.DateTime(), nullable=True),
        sa.Column("source", sa.String(50), nullable=False, server_default="chat"),
        sa.Column("source_ref", sa.String(100), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id", "source", "source_ref", name="uq_action_items_source"),
    )
    op.create_index("ix_action_items_user_status_due", "action_items", ["user_id", "status", "due_at"])
    op.create_index("ix_action_items_status_remind", "action_items", ["status", "remind_at"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("target", sa.String(255), nullable=True),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_audit_logs_user_created", "audit_logs", ["user_id", "created_at"])
    op.create_index("ix_audit_logs_created", "audit_logs", ["created_at"])

    # users.email, users.whatsapp_number and otps.code already have unique indexes
    op.create_index("ix_tool_connections_user_toolkit", "tool_connections", ["user_id", "toolkit"])
    op.create_index("ix_agent_sessions_user_id", "agent_sessions", ["user_id"])
    op.create_index("ix_mcp_configs_user_id", "mcp_configs", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_mcp_configs_user_id", table_name="mcp_configs")
    op.drop_index("ix_agent_sessions_user_id", table_name="agent_sessions")
    op.drop_index("ix_tool_connections_user_toolkit", table_name="tool_connections")
    op.drop_table("audit_logs")
    op.drop_table("action_items")
