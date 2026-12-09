"""photo_analysis: which photos show people

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "photo_analysis",
        sa.Column("guid", sa.String(), nullable=False),
        sa.Column("token", sa.String(), nullable=False),
        sa.Column("face_count", sa.Integer(), nullable=False),
        sa.Column("face_area", sa.Float(), nullable=False),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("guid"),
    )
    op.create_index("ix_photo_analysis_token", "photo_analysis", ["token"])


def downgrade() -> None:
    op.drop_index("ix_photo_analysis_token", table_name="photo_analysis")
    op.drop_table("photo_analysis")
