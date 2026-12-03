"""Store business and website asked before Stripe checkout, keyed by client_reference_id.

Revision ID: 0008
Revises: 0007
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS checkout_intents (
            ref         text PRIMARY KEY,
            business    text NOT NULL DEFAULT '',
            website     text NOT NULL DEFAULT '',
            email       text NOT NULL DEFAULT '',
            plan        text NOT NULL DEFAULT '',
            created_at  timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS checkout_intents")
