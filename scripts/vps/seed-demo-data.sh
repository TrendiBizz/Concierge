#!/usr/bin/env bash
# Load sample CRM data (contacts, companies, enquiries, inbox, pipeline, calendar, quotes, invoices)
# into a TEST business so a new install shows what Concierge looks like when busy.
# Usage: KEY=./Concierge ./scripts/vps/seed-demo-data.sh test-slug
# Only test-* slugs are accepted (script and API both refuse others). Re-running rebuilds the demo rows only.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOST="${VPS_HOST:-root@152.42.239.240}"
KEY="${KEY:-$REPO_ROOT/Concierge}"
SLUG="${1:-}"
[[ "$SLUG" =~ ^test-[a-z0-9-]+$ ]] || { echo "usage: $0 test-slug (test-* only)" >&2; exit 2; }
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$KEY" "$HOST" \
  "ADMIN=\$(grep -m1 '^ADMIN_TOKEN=' /opt/trendi/shared/api.env | cut -d= -f2-); \
   curl -sS -m 60 -X POST -H \"X-Admin-Token: \$ADMIN\" -w '\n%{http_code}\n' http://127.0.0.1:8000/admin/tenants/$SLUG/demo-data"
