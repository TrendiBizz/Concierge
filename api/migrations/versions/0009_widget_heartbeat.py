"""Track live widget browser heartbeats on onboarding_progress.

Revision ID: 0009
Revises: 0008
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE onboarding_progress ADD COLUMN IF NOT EXISTS widget_last_seen_at timestamptz")
    op.execute("ALTER TABLE onboarding_progress ADD COLUMN IF NOT EXISTS widget_seen_origin text")


def downgrade() -> None:
    op.execute("ALTER TABLE onboarding_progress DROP COLUMN IF EXISTS widget_seen_origin")
    op.execute("ALTER TABLE onboarding_progress DROP COLUMN IF EXISTS widget_last_seen_at")
