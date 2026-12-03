#!/usr/bin/env bash
# Act as if a buyer paid for Concierge, without Stripe: the website-at-checkout form is saved and
# the paid-checkout provisioning runs, but no TRB invoice number is used, nothing is emailed and no
# operator alert is sent. The business slug starts with test-. Prints the owner's sign-in link.
#
# Usage:  KEY=./Concierge ./scripts/vps/test-purchase.sh "Business name" website owner-email
#   e.g.  KEY=./Concierge ./scripts/vps/test-purchase.sh "ACME Construction" acme.example acme-test@trendibizz.com
# Remove afterwards with: KEY=./Concierge ./scripts/vps/make-tester-logins.sh --delete <slug>
# The link secret is printed on purpose: it is the way in for whoever runs the test.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOST="${VPS_HOST:-root@152.42.239.240}"
KEY="${KEY:-$REPO_ROOT/Concierge}"
[ $# -eq 3 ] || { echo "usage: $0 \"Business name\" website owner-email" >&2; exit 2; }
body=$(python3 -c 'import json,sys; print(json.dumps({"business": sys.argv[1], "website": sys.argv[2], "email": sys.argv[3]}))' "$1" "$2" "$3")
# Token stays on the box; the JSON goes over stdin so no quoting of the business name can break it.
out=$(printf '%s' "$body" | ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$KEY" "$HOST" \
  "ADMIN=\$(grep -m1 '^ADMIN_TOKEN=' /opt/trendi/shared/api.env | cut -d= -f2-); \
   curl -sS -m 90 -X POST -H \"X-Admin-Token: \$ADMIN\" -H 'content-type: application/json' \
   --data-binary @- -w '\n%{http_code}' http://127.0.0.1:8000/admin/billing/test-purchase")
code=${out##*$'\n'}; resp=${out%$'\n'*}
[ "$code" = 200 ] || { echo "test purchase failed ($code): $resp" >&2; exit 1; }
printf '%s' "$resp" | python3 -c 'import sys,json; d=json.load(sys.stdin); print("business:", d["slug"]); print("website:", d["site_url"]); print("link:", d["invitation_url"])'
