#!/usr/bin/env bash
# Point the API's Studio links at the main site: OWNER_PORTAL_URL=https://trendibizz.com/owner-ui.
#
# Studio moved from concierge.trendibizz.com to trendibizz.com/studio on 2026-12-04 (Jo). The box's
# api.env still named the old host, and that one value builds every link the API sends to a person:
# quotes, invoices, bookings, receipts, calendar feeds, invitations, alerts. Webhook and OAuth callback
# URLs are separate keys (SOCIAL_*_CALLBACK, PUBLIC_BASE_URL) and are not touched.
#
# Backs up api.env first. The API reads it at start, so run deploy-api.sh (or redeploy-api.sh
# --no-build) afterwards.
#
# usage: KEY=./Concierge ./scripts/vps/set-studio-origin.sh [url]
set -euo pipefail
cd "$(dirname "$0")/../.."
KEY="${KEY:?set KEY to the deploy key path}"
HOST="${HOST:-root@152.42.239.240}"
VALUE="${1:-https://trendibizz.com/owner-ui}"
SSH=(ssh -i "$KEY" -o BatchMode=yes -o ConnectTimeout=15 "$HOST")

"${SSH[@]}" "cp -p /opt/trendi/shared/api.env /opt/trendi/shared/api.env.bak-$(date +%Y%m%d-%H%M)-studio-origin"
printf '%s' "$VALUE" | "${SSH[@]}" 'umask 077; cat > /opt/trendi/shared/.studio-origin.new'
scp -q -i "$KEY" scripts/vps/set_env_key.py "$HOST:/opt/trendi/shared/.set_env_key.py"
"${SSH[@]}" "python3 /opt/trendi/shared/.set_env_key.py --file /opt/trendi/shared/api.env --key OWNER_PORTAL_URL --value-file /opt/trendi/shared/.studio-origin.new --allow-append; rm -f /opt/trendi/shared/.studio-origin.new /opt/trendi/shared/.set_env_key.py"
"${SSH[@]}" "grep -n '^OWNER_PORTAL_URL=' /opt/trendi/shared/api.env"
echo "==> OWNER_PORTAL_URL set; now run scripts/vps/deploy-api.sh so the API reads it."
