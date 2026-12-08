#!/bin/zsh
# Install the news-desk scripts into the live Hermes job directory.
# The repo is the source of truth; this copies, backs up, and prints what changed.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${DEST:-$HOME/jo-jobs/youtube-security-digest}"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$DEST/backups/$STAMP"
mkdir -p "$DEST" "$BACKUP"
for f in prompt.md channels.txt fetch.py poster.py blog.py card.py feeds.py draftmeta.py; do
  [[ -f "$SRC/$f" ]] || { echo "missing $SRC/$f"; exit 1; }
  [[ -f "$DEST/$f" ]] && cp -p "$DEST/$f" "$BACKUP/$f"
  cp "$SRC/$f" "$DEST/$f"
done
chmod 755 "$DEST/fetch.py" "$DEST/poster.py" "$DEST/blog.py" "$DEST/card.py" "$DEST/feeds.py"
echo "installed to $DEST"
echo "backup: $BACKUP"
