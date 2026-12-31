#!/usr/bin/env bash
# Install TinyASR (libtinyasr.so + unpacked English/ES/IT/PT model + Silero VAD) on the VPS at /opt/trendi/tinyasr.
set -euo pipefail

KEY="${KEY:-./Concierge}"
HOST="${HOST:-root@152.42.239.240}"
LOCAL_TINYASR="${LOCAL_TINYASR:-/Users/jo/work-staging/tinyasr}"
REMOTE_DIR="/opt/trendi/tinyasr"

SSH_OPTS=(-i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=accept-new)

echo "==> syncing tinyasr source and unpacked models to $HOST:$REMOTE_DIR"
ssh "${SSH_OPTS[@]}" "$HOST" "mkdir -p $REMOTE_DIR/src $REMOTE_DIR/include $REMOTE_DIR/models-unpacked $REMOTE_DIR/target/release"
rsync -az -e "ssh ${SSH_OPTS[*]}" \
  "$LOCAL_TINYASR/Cargo.toml" \
  "$LOCAL_TINYASR/LICENSE" \
  "$HOST:$REMOTE_DIR/"
rsync -az -e "ssh ${SSH_OPTS[*]}" "$LOCAL_TINYASR/src/" "$HOST:$REMOTE_DIR/src/"
rsync -az -e "ssh ${SSH_OPTS[*]}" "$LOCAL_TINYASR/include/" "$HOST:$REMOTE_DIR/include/"
rsync -az -e "ssh ${SSH_OPTS[*]}" \
  "$LOCAL_TINYASR/models-unpacked/en-es-it-pt.tzf" \
  "$LOCAL_TINYASR/models-unpacked/silero_vad.onnx" \
  "$HOST:$REMOTE_DIR/models-unpacked/"

echo "==> building libtinyasr.so on $HOST (x86_64 Linux)"
ssh "${SSH_OPTS[@]}" "$HOST" 'bash -se' <<'REMOTE'
set -euo pipefail
export PATH="$HOME/.cargo/bin:$PATH"
if ! command -v cargo >/dev/null 2>&1; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
  export PATH="$HOME/.cargo/bin:$PATH"
fi
if ! command -v cc >/dev/null 2>&1; then
  apt-get update -qq && apt-get install -y -qq gcc
fi
cd /opt/trendi/tinyasr
cargo build --release --lib --features c-api
cc -shared -o /opt/trendi/tinyasr/target/release/libtinyasr.so \
  -Wl,--whole-archive /opt/trendi/tinyasr/target/release/libtinyasr.a -Wl,--no-whole-archive \
  -lpthread -ldl -lm
chmod -R a+rX /opt/trendi/tinyasr
ls -lh /opt/trendi/tinyasr/target/release/libtinyasr.so /opt/trendi/tinyasr/models-unpacked/
REMOTE
echo "==> TinyASR installed on $HOST:$REMOTE_DIR"
