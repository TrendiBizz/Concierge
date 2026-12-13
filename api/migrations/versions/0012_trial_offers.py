"""Numbered, single-use trial offers."""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE IF NOT EXISTS trial_counter (
    singleton boolean PRIMARY KEY CHECK(singleton), last_number bigint NOT NULL
);
INSERT INTO trial_counter VALUES (true,1226) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS trial_offers (
    email text PRIMARY KEY, code_hash text UNIQUE NOT NULL,
    number bigint UNIQUE, issued timestamptz NOT NULL DEFAULT now(),
    activated timestamptz, tenant_id uuid UNIQUE REFERENCES tenants(id) ON DELETE SET NULL,
    product text NOT NULL CHECK(product IN ('seo','concierge'))
);""")


def downgrade():
    raise RuntimeError("Keep issued trial numbers and activation history")
