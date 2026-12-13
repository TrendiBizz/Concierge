#!/usr/bin/env bash
# Run privately. The response contains a one-time code. Do not put it in logs.
set -euo pipefail
: "${KEY:?set KEY}"
: "${TRIAL_EMAIL:?set TRIAL_EMAIL}"
case "${TRIAL_PRODUCT:-}" in seo|concierge) ;; *) echo 'Choose seo or concierge' >&2; exit 2;; esac
python3 -c 'import json,os;print(json.dumps(dict(email=os.environ["TRIAL_EMAIL"],product=os.environ["TRIAL_PRODUCT"])))' |
ssh -i "$KEY" -o BatchMode=yes -o IdentitiesOnly=yes root@152.42.239.240 'podman exec -i trendi-api-1 python -c "
import sys,urllib.request as req
from app.config import get_settings
r=req.Request(\"http://127.0.0.1:8000/admin/trial-offers\",data=sys.stdin.buffer.read(),headers={\"Content-Type\":\"application/json\",\"X-Admin-Token\":get_settings().admin_token})
print(req.urlopen(r,timeout=15).read().decode())
"'
