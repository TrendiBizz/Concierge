#!/usr/bin/env bash
# Fail if a file every agent reads at session start is missing or grows past its byte
# budget. A missing startup file is a failure, not a skip: when HANDOFF.md vanished the
# old "skip if absent" behaviour reported a clean run and no session noticed.
# Usage: scripts/dev/startup-budget.sh   (exit 0 ok, 1 missing or over budget)
# Move history to docs/archive/ instead of raising a budget.
set -u
cd "$(dirname "$0")/../.." || exit 2
rc=0
require() { # file
  if [ ! -f "$1" ]; then echo "MISSING $1 (every session reads this)"; rc=1; fi
}
check() { # file budget
  [ -e "$1" ] || return 0
  n=$(wc -c < "$1" | tr -d ' ')
  if [ "$n" -gt "$2" ]; then echo "OVER  $1: $n > $2 bytes"; rc=1; else echo "ok    $1: $n/$2"; fi
}
require AGENTS.md
require HANDOFF.md
require docs/AGENT_WORKING_ORDER.md
# Human-written startup docs: archive history to docs/archive/ rather than raising these.
check AGENTS.md 4500
check HANDOFF.md 8000
check docs/AGENT_WORKING_ORDER.md 6000
# Machine-written state. The budget catches runaway growth; it is not an archiving prompt,
# and setting it below what the writer actually produces makes the whole gate red and
# therefore ignored (see QA/verification/2026-11-30-startup-handoff.md).
check outputs/SESSION_HANDOFF_LATEST.md 6000
check outputs/.session_notes.md 1500
exit $rc
