#!/usr/bin/env bash
# Restore Writing Lab from a backup made by export-backup.sh, for example on a new server.
#   sudo bash deploy/linux/restore.sh writinglab-backup.tar.gz
# Run install.sh first. Signed-in sessions and unused invitations are not restored.
set -euo pipefail
ARCHIVE="${1:?Give the backup .tar.gz}"
DATA=/var/lib/writinglab
[ "$(id -u)" = 0 ] || { echo "Run this as root (sudo)." >&2; exit 1; }
listing="$(tar -tzf "$ARCHIVE")"
snapshot="$(grep -Eo '^backups/[0-9-]+' <<<"$listing" | sort -u)"
[ "$(wc -l <<<"$snapshot")" = 1 ] && [ -n "$snapshot" ] || { echo "Not a Writing Lab backup." >&2; exit 1; }
if grep -Ev '^(backups/[0-9-]+(/.*)?|deletions\.json)$' <<<"$listing" | grep -q .; then
  echo "The backup contains unexpected paths; refusing to unpack it." >&2; exit 1
fi
systemctl stop writinglab-worker writinglab-web
# Keep the newer deletion list if this server already has one.
if [ -f "$DATA/deletions.json" ] && grep -qx deletions.json <<<"$listing"; then
  tar -C "$DATA" -xzf "$ARCHIVE" --no-same-owner --exclude deletions.json
  tar -xzOf "$ARCHIVE" deletions.json > /tmp/wl-deletions.json
  python3 - "$DATA/deletions.json" /tmp/wl-deletions.json <<'PY'
import json, sys
current, incoming = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:])
json.dump({**incoming, **current}, open(sys.argv[1], "w", encoding="utf-8"))
PY
  rm -f /tmp/wl-deletions.json
else
  tar -C "$DATA" -xzf "$ARCHIVE" --no-same-owner
fi
chown -R writinglab:writinglab "$DATA"
set -a; . /etc/writinglab/writinglab.env; set +a
cd /opt/writinglab
runuser -u writinglab --preserve-environment -- /opt/writinglab/.venv/bin/python -m writinglab.maintenance restore --snapshot "$DATA/$snapshot"
systemctl start writinglab-web writinglab-worker
echo "Restored $snapshot. Everyone must sign in again."
