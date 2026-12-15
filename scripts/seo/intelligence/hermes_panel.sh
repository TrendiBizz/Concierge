#!/bin/bash
# Installed in the seo-engine profile. Fixed jobs only. A changed program requires review.
set -eu
umask 077
export TZ=Pacific/Auckland
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin"
APP="$HOME/trendi-wt/seo-review-main/scripts/seo/intelligence"
P="$HOME/OpenBot/Shared/trendi-seo/.venv/bin/python"
R="$HOME/OpenBot/Shared/trendi-seo/review"
HASH="$(cd "$(dirname "$0")" && pwd)/panel.sha256"
cd "$APP"
if ! shasum -a 256 -c "$HASH" >/dev/null; then
  echo 'Trendi research code changed. Check the provider limits and review checksums before resuming.'
  exit 1
fi
rc=0
"$P" refresh.py scheduled-panel >"$R/refresh.log" 2>&1 || rc=1
"$P" competitors.py >"$R/competitors.log" 2>&1 || rc=1
"$P" recovery.py >"$R/recovery.log" 2>&1 || rc=1
"$P" ../backlink_engine.py verify --dry-run >"$R/verified-links.log" 2>&1 || rc=1
"$P" analyse.py >"$R/analyse.log" 2>&1 || rc=1
if [ "$rc" -ne 0 ]; then echo 'Trendi research incomplete. Check wallet and private research logs. Do not replay reserved requests.'; fi
exit "$rc"
