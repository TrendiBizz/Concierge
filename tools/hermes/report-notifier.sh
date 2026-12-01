#!/bin/bash
# report-notifier.sh — push completed Hermes lane reports to Jo's phone.
#
# Completion contract (this is the fix for the 2026-12-02 duplicate/iMessage spam):
#   * only a dated final report (`YYYY-MM-DD-*.md`) whose body has a `Status:` line
#     counts as a finished job; `latest.md` is a copy and is never a trigger
#   * the lane's `latest.md` must exist and be at least as new as the dated report;
#     the job's publish step writes it last, so this is the completion marker. A
#     tick that lands between the two writes waits for the next tick instead of
#     sending twice.
#   * `find -mmin +0` avoids a report that is still being written
#   * the body is sent through `hermes-notify`, which suppresses an identical
#     title+body inside its dedupe window; the state stamp advances only on success
#
# Push policy (Jo, 2026-12-01):
#   - loud statuses (attention / needs Jo / blocked / anything unrecognised) -> one line each
#   - quiet statuses (quiet / ok) -> a single count line, not one message per lane
#   - nothing finished -> completely silent
set -uo pipefail

ROOT="${HERMES_REPORTS_ROOT:-$HOME/.workwatch/reports/hermes}"
STATE="${HERMES_NOTIFIER_STATE:-$HOME/.hermes/state/report-notifier.last}"
NOTIFY="${HERMES_NOTIFY:-$HOME/.local/bin/hermes-notify}"
MAX_LISTED=6
DRY_ARGS=()
[ "${HERMES_NOTIFY_DRY_RUN:-0}" = "1" ] && DRY_ARGS=(--dry-run)
mkdir -p "$(dirname "$STATE")"

# First run: set the baseline without spamming every historical report.
if [ ! -f "$STATE" ]; then
  touch "$STATE"
  echo "baseline set"
  exit 0
fi

# Dated final reports only. Skip latest.md and anything being written right now.
TMP="$(mktemp)"
find "$ROOT" -type f -name '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-*.md' \
  -mmin +0 -newer "$STATE" 2>/dev/null | sort > "$TMP"
TOTAL=$(wc -l < "$TMP" | tr -d ' ')
if [ "$TOTAL" -eq 0 ]; then
  rm -f "$TMP"; exit 0
fi

LOUD=""
LOUD_N=0
QUIET_LANES=""
QUIET_N=0
SKIPPED=0
KEY_MATERIAL=""

while IFS= read -r f; do
  [ -z "$f" ] && continue
  status="$(grep -m1 -i '^Status:' "$f" 2>/dev/null | sed 's/[Ss]tatus: *//' | tr -d '\r' | sed 's/ *$//')"
  if [ -z "$status" ]; then
    # No terminal status = not a finished report; never notify mid-run.
    SKIPPED=$((SKIPPED + 1))
    continue
  fi
  lane="$(basename "$(dirname "$f")")"
  # `latest.md` is written by the job's publish step after the dated report.
  # No copy, or a copy older than the dated report, means the job has not finished.
  latest="$(dirname "$f")/latest.md"
  if [ ! -f "$latest" ] || [ "$latest" -ot "$f" ]; then
    SKIPPED=$((SKIPPED + 1))
    continue
  fi
  KEY_MATERIAL="${KEY_MATERIAL}${lane}/$(basename "$f")
"
  title="$(grep -m1 '^#' "$f" 2>/dev/null | sed 's/^# *//')"
  low="$(printf '%s' "$status" | tr '[:upper:]' '[:lower:]')"

  case "$low" in
    quiet|ok)
      QUIET_N=$((QUIET_N + 1))
      case ",$QUIET_LANES," in
        *",$lane,"*) : ;;
        *) QUIET_LANES="${QUIET_LANES:+$QUIET_LANES, }$lane" ;;
      esac
      ;;
    *)
      if [ "$LOUD_N" -lt "$MAX_LISTED" ]; then
        LOUD="${LOUD}
${lane}: ${status} — ${title:-$(basename "$f")}"
      fi
      LOUD_N=$((LOUD_N + 1))
      ;;
  esac
done < "$TMP"
rm -f "$TMP"

BODY=""
[ -n "$LOUD" ] && BODY="$LOUD"
if [ "$LOUD_N" -gt "$MAX_LISTED" ]; then
  BODY="${BODY}
…and $((LOUD_N - MAX_LISTED)) more needing eyes"
fi
if [ "$QUIET_N" -gt 0 ]; then
  BODY="${BODY}
${QUIET_N} quiet run(s): ${QUIET_LANES}"
fi

if [ -z "$BODY" ]; then
  [ "$SKIPPED" -gt 0 ] && echo "skipped ${SKIPPED} unfinished report(s)"
  exit 0
fi

HEADER="Hermes · job finished"
[ -z "$LOUD" ] && HEADER="Hermes · quiet runs"
MSG="New report(s) under hermes/:${BODY}"

KEY="report:$(printf '%s' "$KEY_MATERIAL" | shasum -a 256 | awk '{print $1}')"
if "$NOTIFY" ${DRY_ARGS[@]+"${DRY_ARGS[@]}"} --key "$KEY" -t "$HEADER" "$MSG"; then
  [ "${HERMES_NOTIFY_DRY_RUN:-0}" = "1" ] || touch "$STATE"
  echo "notified: ${TOTAL} report(s) — ${LOUD_N} loud, ${QUIET_N} quiet, ${SKIPPED} skipped"
else
  echo "notify failed; will retry" >&2
  exit 1
fi
