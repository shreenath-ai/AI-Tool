#!/usr/bin/env bash
# Print the newest complete snapshot plus the deletion list as a .tar.gz on stdout.
# Run on the server as root; used by deploy/windows/pull-backup.ps1 over SSH.
set -euo pipefail
DATA=/var/lib/writinglab
latest="$(find "$DATA/backups" -mindepth 1 -maxdepth 1 -type d -exec test -f '{}/snapshot.json' ';' ! -exec test -e '{}/INCOMPLETE' ';' -print 2>/dev/null | sort | tail -1)"
[ -n "$latest" ] || { echo "No complete snapshot yet. The worker makes one each day." >&2; exit 1; }
items=("backups/$(basename "$latest")")
[ -f "$DATA/deletions.json" ] && items+=(deletions.json)
tar -C "$DATA" -czf - "${items[@]}"
