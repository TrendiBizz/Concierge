"""Server-enforced subscription periods, trial ledger and product rights."""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    sql = """ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_mode text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_until timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_lock text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_version bigint NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_features text[] NOT NULL DEFAULT ARRAY['concierge','voice','crm','seo','visibility','social','security','email','sms','reports','booking'];
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_limit integer;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_used integer NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_fallback text NOT NULL DEFAULT '';
UPDATE tenants SET licence_mode=CASE WHEN billing_status='none' AND stripe_subscription_id IS NULL
    THEN CASE WHEN is_test OR slug IN ('trendi','trendi-support','trendibizz') THEN 'internal'
         ELSE 'review' END ELSE 'stripe' END,
    licence_until=CASE WHEN billing_status IN ('active','trialing') THEN billing_period_end END
    WHERE licence_mode IS NULL;
ALTER TABLE tenants ALTER COLUMN licence_mode SET NOT NULL;
ALTER TABLE tenants ALTER COLUMN licence_mode SET DEFAULT 'trial';
ALTER TABLE tenants ALTER COLUMN licence_until SET DEFAULT (now()+interval '168 hours');
ALTER TABLE tenants ALTER COLUMN licence_limit SET DEFAULT 100;

CREATE TABLE IF NOT EXISTS licence_trials (
    business text PRIMARY KEY, issued_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS licence_receipts (
    receipt text PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    paid_until timestamptz NOT NULL
);
CREATE OR REPLACE FUNCTION licence_allowed(t tenants, feature text DEFAULT '') RETURNS boolean
LANGUAGE sql STABLE AS $$
 SELECT coalesce(t.licence_lock='' AND (
    t.licence_mode IN ('complimentary','review','internal') OR
    (t.licence_mode IN ('trial','manual','stripe') AND t.licence_until>statement_timestamp())
 ) AND (feature='' OR feature=ANY(t.licence_features)),false)
$$;
CREATE OR REPLACE FUNCTION licence_access(tid uuid, feature text DEFAULT '') RETURNS boolean
LANGUAGE sql STABLE AS $$
 SELECT coalesce((SELECT licence_allowed(t,feature) FROM tenants t WHERE t.id=tid),false)
$$;
"""
    for statement in sql.split(";\n"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    # Prior versions ignore these additive columns. Preserve payment evidence on rollback.
    pass
