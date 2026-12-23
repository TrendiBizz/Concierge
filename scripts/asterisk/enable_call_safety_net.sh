#!/usr/bin/env bash
# Turn on the PBX call safety net. Run ON the VPS as root, after sync-tooling.sh and deploy-api.sh.
#
#   bash enable_call_safety_net.sh                    apply (refuses if a precondition fails)
#   bash enable_call_safety_net.sh --rollback <dir>   undo using the directory the apply printed
#
# With it on, the PBX notes every call on disk as it arrives, and a caller the assistant cannot take is
# asked for a voicemail instead of being cut off. The API turns both into saved calls and owner alerts.
#
# What it changes: generated/extensions.conf, and the PBX container is recreated once to add the shared
# directory. The line is down for a few seconds while it registers again. pjsip.conf is not touched.
set -euo pipefail

SHARED=${SHARED:-/opt/trendi/shared}
REL=${REL:-/opt/trendi/releases/20261108-vps/product/scripts/asterisk}
GEN=$REL/generated
PBX=${PBX:-asterisk-pbx-1}
SPOOL=/var/spool/concierge-voicemail
compose() { (cd "$REL" && podman compose -f compose.yml -f compose.public.yml --env-file "$SHARED/phone.env" "$@"); }
ast() { podman exec "$PBX" asterisk -rx "$1"; }
# Read all the output before matching: `ast ... | grep -q` under pipefail fails at random, because grep leaves
# early and podman dies on the closed pipe (10 of 25 tries on the live PBX, 2026-12-23).
shows() { local out; out=$(ast "$1" 2>/dev/null) || return 1; grep -q "$2" <<<"$out"; }
start_pbx() {                                 # podman can leave the new container named <oldid>_<name>
  local temp
  compose up -d --force-recreate --no-deps pbx || return 1
  temp=$(podman ps -a --format '{{.Names}}' | grep -E "^[0-9a-f]+_$PBX\$" || true)
  [ -z "$temp" ] || podman rename "$temp" "$PBX"
}

registered() {                                # up to a minute for the carrier registration
  for _ in $(seq 1 30); do
    if shows 'pjsip show registrations' Registered; then return 0; fi
    sleep 2
  done
  return 1
}

if [ "${1:-}" = "--rollback" ]; then
  BK=${2:?give the backup dir printed by the apply}
  [ -f "$BK/extensions.conf" ] || { echo "no extensions.conf in $BK"; exit 1; }
  # Write through the inode: the container bind-mounts this file.
  cat "$BK/extensions.conf" > "$GEN/extensions.conf"
  # If the PBX did not come up, a reload cannot help: start it again on the old dialplan.
  ast 'dialplan reload' || start_pbx
  registered || { echo "!! the line is not registered; check the PBX now"; exit 1; }
  echo "Rolled back to the dialplan in $BK."
  exit 0
fi

echo "== 1. preconditions"
podman exec trendi-api-1 sh -c "[ \"\$VOICEMAIL_SPOOL_DIR\" = $SPOOL ] && [ -w $SPOOL ]" \
  || { echo "REFUSED: the API does not have $SPOOL yet; run sync-tooling.sh and deploy-api.sh first"; exit 2; }
registered || { echo "REFUSED: the carrier registration is not Registered"; exit 2; }
ACTIVE=$(ast 'core show channels count' | sed -nE 's/^([0-9]+) active calls?.*/\1/p')
[ -n "$ACTIVE" ] || { echo "REFUSED: could not read the number of calls in progress"; exit 2; }
[ "$ACTIVE" = 0 ] || { echo "REFUSED: $ACTIVE call(s) in progress; try again when the line is quiet"; exit 2; }
echo "   API ready, line registered, no calls in progress"

echo "== 2. backup"
BK=${BACKUPS:-/opt/trendi/backups}/call-safety-net-$(date +%Y%m%d-%H%M%S)
mkdir -p "$BK" && chmod 700 "$BK"
cp -a "$GEN/extensions.conf" "$GEN/pjsip.conf" "$BK/"
echo "   $BK"

echo "== 3. render"
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
HOST=$(grep -oE 'AudioSocket\([^)]*\)' "$GEN/extensions.conf" | sed -E 's/.*,([^:,]+):[0-9]+\)/\1/' | sort -u)
[ -n "$HOST" ] && [ "$(echo "$HOST" | wc -l)" -eq 1 ] \
  || { echo "REFUSED: could not read one bridge host from the live dialplan"; exit 2; }
(cd "$REL" && python3 render_routes.py "$SHARED/asterisk-routes.json" "$TMP" "$HOST" "${PUBLIC_IP:-152.42.239.240}" \
  --voicemail-dir "$SPOOL")
cmp -s "$TMP/pjsip.conf" "$GEN/pjsip.conf" || { echo "ABORT: rendered pjsip.conf differs from live"; exit 1; }
mkdir -p "$SHARED/vmdrop"                      # compose.yml mounts it; a missing source stops the PBX starting
install -m 644 "$REL/sounds/concierge-voicemail-greeting.wav" "$SHARED/voicemail/concierge-voicemail-greeting.wav"

echo "== 4. install and recreate the PBX once"
cat "$TMP/extensions.conf" > "$GEN/extensions.conf"
if start_pbx && registered && shows 'dialplan show' CALL_FILE \
   && podman exec "$PBX" sh -c "touch $SPOOL/.probe && rm $SPOOL/.probe"; then
  echo
  echo "Applied. The line is registered and the PBX can write call notes."
  echo "Undo with:  bash $0 --rollback $BK"
else
  echo "!! check failed; rolling back"
  bash "$0" --rollback "$BK"
  exit 1
fi
