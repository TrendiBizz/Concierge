#!/bin/bash
# Tests for the Hermes completion notifier. Never sends a real iMessage:
# `osascript` is a stub on PATH and every state dir is a temp dir.
#
# Run: tools/hermes/test-notify.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

STUB="$TMP/bin"; mkdir -p "$STUB"
cat > "$STUB/osascript" <<'EOF'
#!/bin/bash
cat >/dev/null
{ printf '%s' "${BODY:-}" | tr '\n' ' '; echo; } >> "$OSA_LOG"
exit "${OSA_EXIT:-0}"
EOF
chmod +x "$STUB/osascript"

export PATH="$STUB:/usr/bin:/bin"
export HOME="$TMP/home"; mkdir -p "$HOME"
export OSA_LOG="$TMP/osa.log"; : > "$OSA_LOG"
export HERMES_NOTIFY_STATE="$TMP/notify-state"
export HERMES_IMESSAGE_TO="test@example.invalid"
NOTIFY="$HERE/hermes-notify"

pass=0; fail=0
ok()   { pass=$((pass+1)); echo "ok - $1"; }
bad()  { fail=$((fail+1)); echo "FAIL - $1"; }
count_sends() { wc -l < "$OSA_LOG" | tr -d ' '; }

# 1. identical push twice -> one send
"$NOTIFY" -t "Hermes · job finished" "same body" >/dev/null 2>&1
"$NOTIFY" -t "Hermes · job finished" "same body" >/dev/null 2>&1
[ "$(count_sends)" -eq 1 ] && ok "identical push deduped" || bad "identical push sent $(count_sends) times"

# 2. changed body -> new send
"$NOTIFY" -t "Hermes · job finished" "different body" >/dev/null 2>&1
[ "$(count_sends)" -eq 2 ] && ok "changed body is not deduped" || bad "changed body was suppressed"

# 3. dry-run sends nothing and records nothing
before="$(count_sends)"
"$NOTIFY" --dry-run -t "Hermes · job finished" "dry body" >/dev/null 2>&1 || bad "dry-run exited non-zero"
[ "$(count_sends)" -eq "$before" ] && ok "dry-run sent nothing" || bad "dry-run sent a message"

# 4. explicit key dedupes even when the text changes
"$NOTIFY" --key "run:42" "first text" >/dev/null 2>&1
"$NOTIFY" --key "run:42" "second text" >/dev/null 2>&1
[ "$(count_sends)" -eq $((before+1)) ] && ok "explicit key deduped retry" || bad "explicit key retry sent again"

# 5. report-notifier: dated+latest, one status-less file -> one push, skipped=1
ROOT="$TMP/reports/hermes"; mkdir -p "$ROOT/lane"
printf 'Status: needs Jo\n# A title\n' > "$ROOT/lane/2026-12-02-a.md"
printf 'Status: needs Jo\n# A title\n' > "$ROOT/lane/latest.md"
printf '# no status yet\n' > "$ROOT/lane/2026-12-02-b.md"
mkdir -p "$ROOT/lane2" "$ROOT/lane3"
printf 'Status: needs Jo\n# stale copy\n' > "$ROOT/lane2/2026-12-02-c.md"
printf 'Status: needs Jo\n# stale copy\n' > "$ROOT/lane2/latest.md"
printf 'Status: needs Jo\n# no publish yet\n' > "$ROOT/lane3/2026-12-02-d.md"
# make files older than one minute (find -mmin +0)
touch -t 202612020000 "$ROOT/lane/"*.md "$ROOT/lane2/latest.md" "$ROOT/lane3/2026-12-02-d.md"
touch -t 202612020100 "$ROOT/lane2/2026-12-02-c.md"
STATE="$TMP/report.last"; touch -t 202612011900 "$STATE"
: > "$OSA_LOG"
out="$(HERMES_NOTIFY="$NOTIFY" HERMES_REPORTS_ROOT="$TMP/reports/hermes" HERMES_NOTIFIER_STATE="$STATE" \
       "$HERE/report-notifier.sh" 2>&1)"
sends="$(count_sends)"
[ "$sends" -eq 1 ] && ok "one push for a completed lane" || bad "expected 1 push, got $sends ($out)"
case "$out" in *"3 skipped"*) ok "unfinished reports skipped (no status / no publish / stale publish)" ;; *) bad "did not skip unfinished reports ($out)" ;; esac
grep -q "latest.md" "$OSA_LOG" && bad "latest.md was treated as a trigger" || ok "latest.md ignored"
# only one line for the lane, not one per file
n="$(grep -o "lane: needs Jo" "$OSA_LOG" | wc -l | tr -d ' ')"
[ "$n" -eq 1 ] && ok "lane listed once" || bad "lane listed $n times"

# 6. identical run cannot push again (fresh notify state isolates this case)
HERMES_NOTIFY_STATE="$TMP/notify-state2"
export HERMES_NOTIFY_STATE
HERMES_NOTIFY="$NOTIFY" HERMES_REPORTS_ROOT="$TMP/reports/hermes" HERMES_NOTIFIER_STATE="$TMP/report2.last" \
  "$HERE/report-notifier.sh" >/dev/null 2>&1  # baseline
touch -t 202612011900 "$TMP/report2.last"
before="$(count_sends)"
HERMES_NOTIFY="$NOTIFY" HERMES_REPORTS_ROOT="$TMP/reports/hermes" HERMES_NOTIFIER_STATE="$TMP/report2.last" \
  "$HERE/report-notifier.sh" >/dev/null 2>&1
after="$(count_sends)"
[ "$after" -eq $((before+1)) ] && ok "completed batch sent once" || bad "completed batch sent $((after-before)) times"
# force the stamp back: the same batch must be deduped by hermes-notify's key
touch -t 202612011900 "$TMP/report2.last"
HERMES_NOTIFY="$NOTIFY" HERMES_REPORTS_ROOT="$TMP/reports/hermes" HERMES_NOTIFIER_STATE="$TMP/report2.last" \
  "$HERE/report-notifier.sh" >/dev/null 2>&1
[ "$(count_sends)" -eq "$after" ] && ok "repeat batch deduped after lost stamp" || bad "repeat batch sent again"

# 7. a stale lock from a crashed sender is taken over, not left blocking forever
before="$(count_sends)"
"$NOTIFY" --key "lock:before" "before stale lock" >/dev/null 2>&1
mkdir -p "$HERMES_NOTIFY_STATE/.lock"
touch -t 202612011900 "$HERMES_NOTIFY_STATE/.lock"
"$NOTIFY" --key "lock:after" "after stale lock" >/dev/null 2>&1
[ "$(count_sends)" -eq $((before+2)) ] && ok "stale lock recovered" || bad "stale lock blocked sends"

echo "---"
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
