#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo 'Run sudo bash update.sh from the updated checkout'; exit 1; }
SRC=$(cd -- "$(dirname -- "$0")" && pwd)
DEST=/opt/mr-anuragonline
[[ -f /etc/mr-anuragonline.env && -x $DEST/.venv/bin/python && -d $DEST/data && -f "$SRC/app/main.py" ]] || { echo 'Existing installation or source not found'; exit 1; }
[[ "$SRC" != "$DEST" ]] || { echo 'Run from your Git checkout, not /opt'; exit 1; }
BACKUP_ROOT=/var/backups/mr-anuragonline
install -d -o root -g root -m 700 "$BACKUP_ROOT"
BACKUP=$(mktemp -d "$BACKUP_ROOT/backup.XXXXXX")
printf 'Backup location: %s\n' "$BACKUP"
# Snapshot application data through SQLite's online backup API.
"$DEST/.venv/bin/python" - "$DEST/data/app.db" "$BACKUP/app.db" <<'PY'
import sqlite3, sys
src=sqlite3.connect(sys.argv[1])
dst=sqlite3.connect(sys.argv[2])
with dst: src.backup(dst)
dst.close()
src.close()
PY
tar -C "$DEST" --exclude='__pycache__' --exclude='knowledge/private' --exclude='*.pdf' -czf "$BACKUP/code.tar.gz" app static config knowledge deploy requirements.txt
# No secrets, certificates, private PDFs, or runtime database are overwritten.
"$DEST/.venv/bin/python" -m pip install -r "$SRC/requirements.txt"
chmod -R a+rX,go-w "$DEST/.venv"
systemctl stop mr-anuragonline
trap 'echo "Update failed. Backup retained at $BACKUP. Inspect systemctl/journalctl before recovery."' ERR
for dir in app static config deploy; do
    rsync -a --chown=root:root --exclude=__pycache__ "$SRC/$dir/" "$DEST/$dir/"
done
rsync -a --chown=root:root --exclude=private/ --exclude='*.pdf' --exclude='*.PDF' "$SRC/knowledge/" "$DEST/knowledge/"
install -m 644 "$SRC/requirements.txt" "$DEST/requirements.txt"
chmod -R a+rX,go-w "$DEST/app" "$DEST/static" "$DEST/config" "$DEST/deploy"
find "$DEST/knowledge" -path "$DEST/knowledge/private" -prune -o -type d -exec chmod 755 {} +
find "$DEST/knowledge" -path "$DEST/knowledge/private" -prune -o -type f ! -iname '*.pdf' -exec chmod 644 {} +
systemctl start mr-anuragonline
for i in {1..30}; do
  if curl --max-time 3 -fsS http://127.0.0.1:8000/health >/dev/null; then
    echo 'Update successful. Refresh your browser.'
    exit 0
  fi
  sleep 2
done
echo "Application health check failed. Backup: $BACKUP"
exit 1
