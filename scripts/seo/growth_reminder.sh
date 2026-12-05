#!/bin/bash
# Twice-daily (08:20, 20:20 NZ) push to Jo: what to do by hand now, with live numbers. Run by Hermes job growth-reminder.
set -uo pipefail
R=/Users/jo/work-staging/concierge-integration
LAST=$(ls -t "$R"/outputs/fresh-questions/20??-??-??-????.md 2>/dev/null | head -1)
N=$(grep -c '^### Draft reply' "$LAST" 2>/dev/null || echo 0)
HEALTH=$(python3 "$R/scripts/seo/fresh_questions_check.py" 2>&1 | head -1)
SC=$(tail -1 "$R/outputs/growth/scorecard.csv" 2>/dev/null | awk -F, '{print $1": "$2" impr, "$3" clicks, avg pos "$4", top50 queries "$7}')
HOUR=$(date +%H)
MSG="DO NOW (about 15 min):
1. Open $LAST ($N drafted replies). Skim each thread, confirm still open, then paste the reply by hand. Never post one that reads as a pitch.
2. Add posted URLs to $R/outputs/fresh-questions/posted.csv (date,url).
3. Reply in any thread that answered you.
Routine health: $HEALTH
Rankings: $SC"
[ "$HOUR" -lt 12 ] && MSG="$MSG
MORNING extra: check Chief's chat for Monday briefs; deploy approvals wait for your yes."
exec "$HOME/.local/bin/hermes-notify" "$@" -t "Trendi growth: post replies" "$MSG"
