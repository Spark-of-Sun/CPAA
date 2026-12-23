"""integrations schema: requested tools, who asked for them, and every decision

Revision ID: 005
Revises: 004
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

S = "integrations"
NOW = sa.text("now()")
TIME = sa.DateTime(timezone=True)


def one_of(column: str, *values: str) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


STATUSES = ("new", "reviewing", "planned", "added", "declined")


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {S}")

    op.create_table(
        "tools",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(100), nullable=False, comment="Name as first requested, or as listed by Composio"),
        sa.Column("name_key", sa.String(100), nullable=False, comment="Letters and digits of the name in lower case, so spellings match"),
        sa.Column("slug", sa.String(100), nullable=True, comment="Composio app; empty for tools Composio doesn't list"),
        sa.Column("category", sa.String(100), nullable=True),
        sa.Column("how", sa.String(20), nullable=True, comment="How it connects: sign_in, key, none, setup"),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("answer", sa.Text(), nullable=True, comment="Shown to everyone who asked"),
        sa.Column("internal_notes", sa.Text(), nullable=True, comment="Never shown to users"),
        sa.Column("decided_by", sa.String(255), nullable=True),
        sa.Column("decided_at", TIME, nullable=True, comment="Last status change; set by the database"),
        sa.Column("added_at", TIME, nullable=True, comment="First opened to everyone; set by the database"),
        sa.Column("created_at", TIME, nullable=False, server_default=NOW),
        sa.Column("updated_at", TIME, nullable=False, server_default=NOW),
        sa.UniqueConstraint("name_key", name="uq_tools_name_key"),
        sa.UniqueConstraint("slug", name="uq_tools_slug"),
        sa.CheckConstraint(one_of("status", *STATUSES), name="ck_tools_status"),
        sa.CheckConstraint(one_of("how", "sign_in", "key", "none", "setup"), name="ck_tools_how"),
        sa.CheckConstraint("name_key <> ''", name="ck_tools_name_key"),
        schema=S, comment="Every requested tool once. Status 'added' lets all users connect it.",
    )
    op.create_index("ix_tools_status", "tools", ["status"], schema=S)

    op.create_table(
        "requests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tool_id", sa.Integer(), sa.ForeignKey(f"{S}.tools.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(255), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True, comment="What Kai should do with it"),
        sa.Column("website", sa.String(310), nullable=True),
        sa.Column("docs_url", sa.String(310), nullable=True, comment="API documentation"),
        sa.Column("importance", sa.String(20), nullable=False, server_default="useful"),
        sa.Column("frequency", sa.String(20), nullable=True, comment="How often they use the tool"),
        sa.Column("people", sa.Integer(), nullable=False, server_default="1", comment="How many people would use it"),
        sa.Column("source", sa.String(20), nullable=False, server_default="dashboard"),
        sa.Column("created_at", TIME, nullable=False, server_default=NOW),
        sa.Column("updated_at", TIME, nullable=False, server_default=NOW),
        sa.UniqueConstraint("tool_id", "user_id", name="uq_requests_tool_user"),
        sa.CheckConstraint(one_of("importance", "useful", "important", "essential"), name="ck_requests_importance"),
        sa.CheckConstraint(one_of("frequency", "daily", "weekly", "monthly", "rarely"), name="ck_requests_frequency"),
        sa.CheckConstraint(one_of("source", "dashboard", "whatsapp"), name="ck_requests_source"),
        sa.CheckConstraint("people BETWEEN 1 AND 100000", name="ck_requests_people"),
        schema=S, comment="One row per user and tool, with what that user told us. Deleted with the user.",
    )
    op.create_index("ix_requests_user", "requests", ["user_id", "created_at"], schema=S)

    op.create_table(
        "status_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tool_id", sa.Integer(), sa.ForeignKey(f"{S}.tools.id", ondelete="CASCADE"), nullable=False),
        sa.Column("old_status", sa.String(20), nullable=True, comment="Empty for the first entry"),
        sa.Column("new_status", sa.String(20), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("changed_by", sa.String(255), nullable=False),
        sa.Column("created_at", TIME, nullable=False, server_default=NOW),
        schema=S, comment="Every status change, written by a trigger, so edits made in the Neon console are recorded too.",
    )
    op.create_index("ix_status_history_tool", "status_history", ["tool_id", "id"], schema=S)

    op.execute(f"""
        CREATE FUNCTION {S}.touch() RETURNS trigger AS $$
        BEGIN
            NEW.updated_at := now();
            IF TG_TABLE_NAME = 'tools' THEN
                IF NEW.status IS DISTINCT FROM OLD.status THEN
                    NEW.decided_at := now();
                    IF NEW.status = 'added' THEN NEW.added_at := COALESCE(OLD.added_at, now()); END IF;
                END IF;
            END IF;
            RETURN NEW;
        END $$ LANGUAGE plpgsql""")
    op.execute(f"""
        CREATE FUNCTION {S}.record_status() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                INSERT INTO {S}.status_history (tool_id, new_status, answer, changed_by)
                VALUES (NEW.id, NEW.status, NEW.answer, COALESCE(NEW.decided_by, 'request'));
            ELSIF NEW.status IS DISTINCT FROM OLD.status OR NEW.answer IS DISTINCT FROM OLD.answer THEN
                INSERT INTO {S}.status_history (tool_id, old_status, new_status, answer, changed_by)
                VALUES (NEW.id, OLD.status, NEW.status, NEW.answer, COALESCE(NEW.decided_by, current_user));
            END IF;
            RETURN NULL;
        END $$ LANGUAGE plpgsql""")
    for table in ("tools", "requests"):
        op.execute(f"CREATE TRIGGER {table}_touch BEFORE UPDATE ON {S}.{table} FOR EACH ROW EXECUTE FUNCTION {S}.touch()")
    op.execute(f"CREATE TRIGGER tools_record_status AFTER INSERT OR UPDATE ON {S}.tools "
               f"FOR EACH ROW EXECUTE FUNCTION {S}.record_status()")

    op.execute(f"""
        CREATE VIEW {S}.demand AS
        SELECT t.id, t.name, t.slug, t.category, t.how, t.status, t.answer,
               count(r.id) AS requests,
               COALESCE(sum(r.people), 0) AS people,
               count(r.id) FILTER (WHERE r.importance = 'essential') AS essential,
               count(r.id) FILTER (WHERE r.frequency = 'daily') AS daily_users,
               min(r.created_at) AS first_requested,
               max(r.created_at) AS last_requested
        FROM {S}.tools t LEFT JOIN {S}.requests r ON r.tool_id = t.id
        GROUP BY t.id
        ORDER BY requests DESC, people DESC, t.id""")


def downgrade() -> None:
    op.execute(f"DROP VIEW {S}.demand")
    for table in ("status_history", "requests", "tools"):
        op.drop_table(table, schema=S)
    op.execute(f"DROP FUNCTION {S}.record_status()")
    op.execute(f"DROP FUNCTION {S}.touch()")
    op.execute(f"DROP SCHEMA {S}")
