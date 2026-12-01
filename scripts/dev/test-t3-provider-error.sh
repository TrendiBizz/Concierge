#!/bin/bash
# Test for scripts/dev/t3-last-provider-error.py against a recorded failure span.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
FIXTURE="$ROOT/QA/verification/fixtures/t3-startturn-failure.ndjson"
DIR="$(mktemp -d)"; trap 'rm -rf "$DIR"' EXIT
cp "$FIXTURE" "$DIR/server.trace.ndjson"

out="$(python3 "$ROOT/scripts/dev/t3-last-provider-error.py" --log-dir "$DIR" 2>&1)"
rc=$?
[ "$rc" -eq 0 ] || { echo "FAIL: exit $rc"; echo "$out"; exit 1; }
grep -q "ACP driver did not negotiate image prompt support" <<<"$out" \
  || { echo "FAIL: real cause not printed"; echo "$out"; exit 1; }
grep -q "when: 2026-12-01T19:11:59Z" <<<"$out" \
  || { echo "FAIL: timestamp not printed"; echo "$out"; exit 1; }

# No failure -> non-zero and a clear message.
mkdir "$DIR/empty"
python3 "$ROOT/scripts/dev/t3-last-provider-error.py" --log-dir "$DIR/empty" >/dev/null 2>&1 \
  && { echo "FAIL: empty log should exit 1"; exit 1; }

echo "ok - provider-start cause and timestamp extracted; empty log exits 1"
