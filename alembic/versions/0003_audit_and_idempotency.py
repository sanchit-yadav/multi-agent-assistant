"""Add request_id and client_ip audit columns and idempotency_keys table.

Revision ID: 0003_audit_and_idempotency
Revises: 0002_sessions_and_telemetry
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_audit_and_idempotency"
down_revision: str | Sequence[str] | None = "0002_sessions_and_telemetry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("action_logs") as batch_op:
        batch_op.add_column(sa.Column("request_id", sa.String(length=64), nullable=False, server_default="-"))
        batch_op.add_column(sa.Column("client_ip", sa.String(length=64), nullable=False, server_default=""))
        batch_op.create_index("ix_action_logs_request_id", ["request_id"], unique=False)

    with op.batch_alter_table("pending_actions") as batch_op:
        batch_op.add_column(sa.Column("request_id", sa.String(length=64), nullable=False, server_default="-"))
        batch_op.add_column(sa.Column("client_ip", sa.String(length=64), nullable=False, server_default=""))
        batch_op.create_index("ix_pending_actions_request_id", ["request_id"], unique=False)

    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("endpoint", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="in_progress"),
        sa.Column("status_code", sa.Integer(), nullable=False, server_default="200"),
        sa.Column("response_json", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "endpoint", "idempotency_key", name="uq_idempotency_user_ep_key"),
    )
    op.create_index("ix_idempotency_keys_user_id", "idempotency_keys", ["user_id"], unique=False)
    op.create_index("ix_idempotency_keys_expires_at", "idempotency_keys", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_idempotency_keys_expires_at", table_name="idempotency_keys")
    op.drop_index("ix_idempotency_keys_user_id", table_name="idempotency_keys")
    op.drop_table("idempotency_keys")

    with op.batch_alter_table("pending_actions") as batch_op:
        batch_op.drop_index("ix_pending_actions_request_id")
        batch_op.drop_column("client_ip")
        batch_op.drop_column("request_id")

    with op.batch_alter_table("action_logs") as batch_op:
        batch_op.drop_index("ix_action_logs_request_id")
        batch_op.drop_column("client_ip")
        batch_op.drop_column("request_id")
