"""add alerts.source_device

Revision ID: 20270102_0003
Revises: 20270102_0002
Create Date: 2027-01-02
"""

from alembic import op

from app.database import ensure_schema


revision = "20270102_0003"
down_revision = "20270102_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Earlier revisions use the current models, so the column may already exist.
    ensure_schema(op.get_bind())


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_alert_identity")
    op.drop_column("alerts", "source_device")
