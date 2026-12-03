#!/usr/bin/env bash
# Live check: every Studio Quick Setup call must reach the API (401 JSON without a login),
# never the marketing site (HTML) or a 404/405. Catches a misrouted proxy right after a deploy.
set -u
BASE="${SITE_URL:-https://trendibizz.com}"
fail=0
check() {  # method path
  local out code body
  out=$(curl -s -m 20 -X "$1" -H 'Content-Type: application/json' ${3:+-d "$3"} -w '\n%{http_code}' "$BASE$2") || { echo "FAIL $1 $2 (no response)"; fail=1; return; }
  code=${out##*$'\n'}; body=${out%$'\n'*}
  if [ "$code" = 401 ] && [[ "$body" == *'"detail"'* ]]; then echo "ok   $1 $2 -> 401"
  else echo "FAIL $1 $2 -> $code ${body:0:60}"; fail=1; fi
}
check GET  "/owner/me"
check GET  "/owner/onboarding/brand-suggestion?website=example.com"
check PATCH "/owner/onboarding/profile" '{}'
check PUT  "/owner/media/brand" '{}'
check POST "/owner/knowledge/import-website" '{}'
check PUT  "/owner/onboarding/progress" '{}'
exit $fail
