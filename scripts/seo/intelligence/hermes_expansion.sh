#!/bin/bash
set -eu
umask 077
export TZ=Pacific/Auckland
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin"
R="$HOME/OpenBot/Shared/trendi-seo/review"
P="$HOME/OpenBot/Shared/trendi-seo/.venv/bin/python"
HASH="$HOME/trendi-wt/seo-review-main/scripts/seo/intelligence/expansion.sha256"
cd "$HOME/trendi-wt/seo-review-main/scripts/seo/intelligence"
shasum -a 256 -c "$HASH" >/dev/null || { echo 'Expansion changed. Verify routes and prices.'; exit 1; }
rc=0
"$P" expansion.py scheduled >"$R/expansion-job.log" 2>&1 || rc=1
"$P" expansion_report.py >"$R/expansion-report.log" 2>&1 || rc=1
if [ "$rc" -ne 0 ]; then echo 'Inspect expansion receipts and wallet. Never replay reservations.'; fi
exit "$rc"
