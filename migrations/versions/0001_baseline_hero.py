"""baseline: hero table as first created by create_all

Revision ID: 0001
Revises:
Create Date: 2026-12-21
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hero",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("age", sa.Integer(), nullable=True),
        sa.Column("secret_name", sa.String(), nullable=False),
    )
    op.create_index("ix_hero_name", "hero", ["name"])
    op.create_index("ix_hero_age", "hero", ["age"])


def downgrade() -> None:
    op.drop_index("ix_hero_age", table_name="hero")
    op.drop_index("ix_hero_name", table_name="hero")
    op.drop_table("hero")
