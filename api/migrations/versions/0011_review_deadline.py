"""Bound legacy review access without resetting existing deadlines."""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE checkout_intents ADD COLUMN IF NOT EXISTS claimed_session text;
ALTER TABLE checkout_intents ADD COLUMN IF NOT EXISTS upgrade_tenant uuid REFERENCES tenants(id) ON DELETE SET NULL;
UPDATE tenants SET licence_until=now()+interval '168 hours'
 WHERE licence_mode='review' AND licence_until IS NULL;
CREATE OR REPLACE FUNCTION licence_allowed(t tenants, feature text DEFAULT '') RETURNS boolean
LANGUAGE sql STABLE AS $$
 SELECT coalesce(t.licence_lock='' AND (
    t.licence_mode IN ('complimentary','internal') OR
    (t.licence_mode IN ('trial','manual','stripe','review') AND t.licence_until>statement_timestamp())
 ) AND (feature='' OR feature=ANY(t.licence_features)),false)
$$;
""")


def downgrade():
    raise RuntimeError("Restore the previous entitlement policy explicitly after reviewing active licences")
