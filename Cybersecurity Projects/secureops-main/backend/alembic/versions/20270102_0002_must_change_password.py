"""add users.must_change_password

Revision ID: 20270102_0002
Revises: 20260529_0001
Create Date: 2027-01-02
"""

from alembic import op

from app.database import ensure_schema


revision = "20270102_0002"
down_revision = "20260529_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The first revision creates tables from the current models, so the column may already exist.
    ensure_schema(op.get_bind())


def downgrade() -> None:
    op.drop_column("users", "must_change_password")
