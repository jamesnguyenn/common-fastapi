"""hero: unique name + optimistic-lock version column

NOTE: fails if the table already contains duplicate names; de-duplicate first.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hero",
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.drop_index("ix_hero_name", table_name="hero")
    op.create_index("ix_hero_name", "hero", ["name"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_hero_name", table_name="hero")
    op.create_index("ix_hero_name", "hero", ["name"])
    op.drop_column("hero", "version")
