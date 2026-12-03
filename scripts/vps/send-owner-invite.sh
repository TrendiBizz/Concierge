#!/usr/bin/env bash
# Send a business owner their real invitation email through the product (admin API -> outbox),
# exactly as a new client receives it. Prints the queued result and the outbox row's delivery status.
#
# Usage:  KEY=./Concierge ./scripts/vps/send-owner-invite.sh [--fresh "Business name"] slug email
#   --fresh  test businesses only (slug starts with test-): delete the business and create it again
#            empty, so the invitation is a brand-new install every time (Jo, 2026-12-04).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOST="${VPS_HOST:-root@152.42.239.240}"
KEY="${KEY:-$REPO_ROOT/Concierge}"
FRESH=""
if [ "${1:-}" = --fresh ]; then FRESH=${2:-}; shift 2 || true; fi
[ $# -eq 2 ] || { echo "usage: $0 [--fresh \"Business name\"] slug email" >&2; exit 2; }
SLUG=$1; EMAIL=$2
[[ "$SLUG" =~ ^[a-z0-9-]+$ ]] || { echo "bad slug: $SLUG" >&2; exit 2; }
if [ -n "$FRESH" ]; then
  [[ "$SLUG" == test-* ]] || { echo "--fresh deletes the business: only allowed for test-* slugs" >&2; exit 2; }
  [[ "$FRESH" =~ ^[A-Za-z0-9\ \&.-]{2,80}$ ]] || { echo "bad business name: $FRESH" >&2; exit 2; }
fi
[[ "$EMAIL" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || { echo "bad email: $EMAIL" >&2; exit 2; }
ssh_() { ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$KEY" "$HOST" "$@"; }
admin() { # method path [json]
  ssh_ "ADMIN=\$(grep -m1 '^ADMIN_TOKEN=' /opt/trendi/shared/api.env | cut -d= -f2-); \
    curl -sS -m 30 -X $1 -H \"X-Admin-Token: \$ADMIN\" -H 'content-type: application/json' \
    ${3:+-d '$3'} -w '\n%{http_code}' http://127.0.0.1:8000$2"
}
if [ -n "$FRESH" ]; then
  out=$(admin DELETE "/admin/tenants/$SLUG"); echo "deleted old $SLUG (http ${out##*$'\n'})"
  out=$(admin POST /admin/tenants "{\"name\":\"$FRESH\",\"slug\":\"$SLUG\"}"); code=${out##*$'\n'}
  [ "$code" = 200 ] || { echo "create failed ($code): ${out%$'\n'*}" >&2; exit 1; }
  echo "created $SLUG as a new business: $FRESH"
fi
# Admin token stays on the box. The link secret is not printed: it goes only to the inbox.
out=$(ssh_ "ADMIN=\$(grep -m1 '^ADMIN_TOKEN=' /opt/trendi/shared/api.env | cut -d= -f2-); \
  curl -sS -m 30 -X POST -H \"X-Admin-Token: \$ADMIN\" -H 'content-type: application/json' \
  -d '{\"email\":\"$EMAIL\"}' -w '\n%{http_code}' http://127.0.0.1:8000/admin/tenants/$SLUG/owner-invite")
code=${out##*$'\n'}; body=${out%$'\n'*}
[ "$code" = 200 ] || { echo "invite failed ($code): $body" >&2; exit 1; }
echo "$body" | python3 -c 'import sys,json; d=json.load(sys.stdin); u=d["invitation_url"]; print("queued:", d["queued"], "to:", d["email"], "business:", d["business"]); print("link goes to:", u.split("#")[0])'
# Wait for the outbox worker to deliver it (up to ~2 minutes).
for _ in $(seq 1 24); do
  row=$(ssh_ "ADMIN=\$(grep -m1 '^ADMIN_TOKEN=' /opt/trendi/shared/api.env | cut -d= -f2-); \
    curl -sS -m 30 -H \"X-Admin-Token: \$ADMIN\" 'http://127.0.0.1:8000/admin/tenants/$SLUG/outbox?limit=20'" \
    | python3 -c 'import sys,json; e=sys.argv[1]; r=[x for x in json.load(sys.stdin) if x.get("to_addr")==e and x.get("channel")=="email"]; x=r[0] if r else {}; print(x.get("status","?"), x.get("last_error",""))' "$EMAIL")
  echo "outbox: $row"
  case "$row" in sent*) exit 0 ;; failed*|dead*) exit 1 ;; esac
  sleep 5
done
echo "still not sent after 2 minutes" >&2; exit 1
