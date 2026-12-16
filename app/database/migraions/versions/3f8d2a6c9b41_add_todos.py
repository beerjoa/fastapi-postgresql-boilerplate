"""add todos

Additive revision (TODO-02): creates ``todos`` and its ``(owner_id, id)`` index.
``users`` DDL and rows are not touched. ``created_at`` has no server default; the
application supplies it from the injected UTC clock.

Revision ID: 3f8d2a6c9b41
Revises: b2437a6523e3
Create Date: 2026-12-10 02:30:00.000000

"""

import sqlalchemy as sa
from alembic import context, op

# revision identifiers, used by Alembic.
revision = "3f8d2a6c9b41"
down_revision = "b2437a6523e3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "todos",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("owner_id", sa.Integer, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name="fk_todos_owner_id_users", ondelete="RESTRICT"),
    )
    op.create_index("ix_todos_owner_id_id", "todos", ["owner_id", "id"])


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("refusing to drop todos: online check required")
    bind = op.get_bind()
    if bind.exec_driver_sql("SHOW transaction_isolation").scalar_one() != "read committed":
        raise RuntimeError("refusing to drop todos: READ COMMITTED required")
    bind.exec_driver_sql("LOCK TABLE todos IN ACCESS EXCLUSIVE MODE")
    if bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM todos)")).scalar_one():
        raise RuntimeError("refusing to drop todos: the table contains rows")
    op.drop_index("ix_todos_owner_id_id", table_name="todos")
    op.drop_table("todos")
