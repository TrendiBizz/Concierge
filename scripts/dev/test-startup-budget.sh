#!/usr/bin/env bash
# Regression test for scripts/dev/startup-budget.sh and the session-start docs.
#
# Defect it covers: HANDOFF.md went missing at the repo root, and startup-budget.sh
# silently skipped absent files, so every session-start check reported "ok" against a
# handoff that did not exist. The same run also failed to notice a handoff that pointed
# at a path which does not exist.
#
# Usage: scripts/dev/test-startup-budget.sh   (exit 0 = pass, 1 = fail)
set -u
cd "$(dirname "$0")/../.." || exit 2
root=$PWD
fail=0
pass() { echo "PASS  $*"; }
flunk() { echo "FAIL  $*"; fail=1; }

tmp=$(mktemp -d "${TMPDIR:-/tmp}/startup-budget.XXXXXX") || exit 2
trap 'rm -rf "$tmp"' EXIT

# A throwaway mirror of the repo shape the script expects.
mkdir -p "$tmp/scripts/dev" "$tmp/docs"
cp scripts/dev/startup-budget.sh "$tmp/scripts/dev/"
printf '# Agents\n' > "$tmp/AGENTS.md"
printf '# Handoff\n' > "$tmp/HANDOFF.md"
printf '# Working order\n' > "$tmp/docs/AGENT_WORKING_ORDER.md"

run() { ( cd "$tmp" && bash scripts/dev/startup-budget.sh ); }

# 1. Healthy tree: must pass.
if out=$(run); then pass "healthy tree exits 0"
else flunk "healthy tree exited non-zero: $out"; fi

# 2. Missing HANDOFF.md: the defect. Must fail loudly, not skip.
rm "$tmp/HANDOFF.md"
if out=$(run); then flunk "missing HANDOFF.md still exits 0 (regression: file is optional)"
else
  case "$out" in
    *"MISSING HANDOFF.md"*) pass "missing HANDOFF.md is reported by name" ;;
    *) flunk "missing HANDOFF.md failed without naming it: $out" ;;
  esac
fi

# 3. An over-budget file must still fail.
printf '# Handoff\n' > "$tmp/HANDOFF.md"
head -c 9000 /dev/zero | tr '\0' 'x' >> "$tmp/HANDOFF.md"
if out=$(run); then flunk "over-budget HANDOFF.md exits 0"
else
  case "$out" in
    *"OVER  HANDOFF.md"*) pass "over-budget HANDOFF.md is over" ;;
    *) flunk "over-budget HANDOFF.md failed without the OVER line: $out" ;;
  esac
fi

# 4. The real repo must satisfy its own check.
if out=$(bash scripts/dev/startup-budget.sh); then pass "real repo startup-budget passes"
else flunk "real repo startup-budget fails: $out"; fi

# 5. Absolute repo paths named in the handoffs must resolve, so a handoff cannot point
#    an agent at a file that is not there (the nested pentest handoff did exactly that).
for doc in HANDOFF.md outputs/pentest-research-engine/HANDOFF.md; do
  [ -f "$doc" ] || { flunk "handoff missing: $doc"; continue; }
  refs=$(grep -oE '/Users/jo/work-staging/concierge-integration/[A-Za-z0-9_./-]+' "$doc" | sort -u)
  bad=0
  for ref in $refs; do
    if [ ! -e "$ref" ]; then echo "      dangling in $doc: $ref"; bad=1; fi
  done
  if [ "$bad" -eq 0 ]; then pass "$doc: every repo path resolves"
  else flunk "$doc: dangling repo path(s)"; fi
done

if [ "$fail" -ne 0 ]; then echo "RESULT: FAIL"; exit 1; fi
echo "RESULT: PASS"
