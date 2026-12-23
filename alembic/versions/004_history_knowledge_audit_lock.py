"""conversation_messages and knowledge_items tables; audit_logs becomes append-only

Revision ID: 004
Revises: 003
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_conversation_messages_user_id", "conversation_messages", ["user_id", "id"])
    op.create_table(
        "knowledge_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("space", sa.String(20), nullable=False),
        sa.Column("doc_id", sa.String(32), nullable=False),
        sa.Column("part", sa.Integer(), nullable=False),
        sa.Column("data", sa.Text(), nullable=False),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("embedding", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "doc_id", "part", name="uq_knowledge_items_part"),
    )
    op.create_index("ix_knowledge_items_user_space", "knowledge_items", ["user_id", "space", "created_at"])

    # Append-only audit log: no edits, and no deletes before the one-year retention ends
    op.execute("""
        CREATE FUNCTION audit_logs_protect() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND OLD.created_at < (now() AT TIME ZONE 'utc') - interval '365 days' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'audit_logs is append-only';
        END $$ LANGUAGE plpgsql""")
    op.execute("CREATE TRIGGER audit_logs_no_change BEFORE UPDATE OR DELETE ON audit_logs "
               "FOR EACH ROW EXECUTE FUNCTION audit_logs_protect()")
    op.execute("CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs "
               "FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_protect()")


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_logs_no_truncate ON audit_logs")
    op.execute("DROP TRIGGER audit_logs_no_change ON audit_logs")
    op.execute("DROP FUNCTION audit_logs_protect()")
    op.drop_table("knowledge_items")
    op.drop_table("conversation_messages")
