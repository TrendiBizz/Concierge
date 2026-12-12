#!/usr/bin/env bash
# Only aggregate counts, no customer identifiers or secret values.
set -euo pipefail
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "${KEY:?set KEY}" root@152.42.239.240 'bash -s' <<'REMOTE'
set -euo pipefail
podman exec -i trendi-postgres-1 psql -X -v ON_ERROR_STOP=1 -U postgres -d concierge <<'SQL'
BEGIN READ ONLY;
SELECT is_test,slug IN ('trendi','trendi-support','trendibizz') AS company,
   EXISTS(SELECT 1 FROM platform_invoices i WHERE i.tenant_id=t.id AND i.amount_cents>0 AND i.status='paid' AND i.paid_at IS NOT NULL) AS paid,
   EXISTS(SELECT 1 FROM tenant_users u WHERE u.tenant_id=t.id AND u.active) AS has_users,
   count(*) FROM tenants t GROUP BY 1,2,3,4;
SELECT billing_status, stripe_subscription_id IS NOT NULL AS linked, billing_period_end>now() AS future, count(*) FROM tenants GROUP BY 1,2,3;
SELECT count(*) AS active_calls_last_hour FROM phone_calls WHERE ended_at IS NULL AND started_at>now()-interval '1 hour';
SELECT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='licence_mode') AS installed \gset
\if :installed
SELECT licence_mode,licence_allowed(t),count(*) FROM tenants t GROUP BY 1,2;
\endif
COMMIT;
SQL
podman exec trendi-api-1 python -c "from app.config import get_settings; s=get_settings();print('Stripe API configured',bool(s.stripe_secret_key),'signed webhook configured',bool(s.stripe_webhook_secret))"
REMOTE
if [ "${1:-}" = "--installed" ]; then
  ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$KEY" root@152.42.239.240 'bash -s' <<'REMOTE'
set -euo pipefail
podman exec -i trendi-api-1 python - <<'PY'
import json
import urllib.request as req
import urllib.error
from app.config import get_settings
base = "http://127.0.0.1:8000"
def check(path, admin=False):
    headers = {"X-Admin-Token": get_settings().admin_token} if admin else {}
    try:
        with req.urlopen(req.Request(base+path,headers=headers),timeout=8) as resp:
            return resp.status,resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code,b""
assert check("/healthz")[0]==200
assert b"Start 7-day trial" in check("/admin-ui")[1]
assert check("/admin/licences")[0] in (401,403)
assert check("/owner/seo/workshop")[0] in (401,403)
status,raw = check("/admin/licences", True)
assert status==200
data=json.loads(raw)
assert len(data["products"])==11
print("PASS health, dashboard, anonymous denial, authorised licence inventory",len(data["rows"]))
PY
REMOTE
fi
