#!/bin/bash
set -eu
umask 077
export TZ=Pacific/Auckland
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin"
R="$HOME/OpenBot/Shared/trendi-seo/review"
P="$HOME/OpenBot/Shared/trendi-seo/.venv/bin/python"
HASH="$HOME/trendi-wt/seo-review-main/scripts/seo/intelligence/business.sha256"
cd "$HOME/trendi-wt/seo-review-main/scripts/seo/intelligence"
if ! shasum -a 256 -c "$HASH" >/dev/null; then
  echo 'Business programme changed. Verify pricing and code before resuming.'
  exit 1
fi
rc=0
"$P" business.py scheduled >"$R/business-job.log" 2>&1 || rc=1
"$P" journey.py >"$R/journey.log" 2>&1 || rc=1
"$P" business_report.py >"$R/business_report.log" 2>&1 || rc=1
if [ "$rc" -ne 0 ]; then echo 'Trendi business research incomplete. Inspect the private report and reservations. Do not replay reserved requests.'; fi
exit "$rc"
