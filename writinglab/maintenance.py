"""Local retention and coherent online backups. Restore requires stopped services."""
import argparse
import json
import shutil
import sqlite3
import time
from pathlib import Path
from . import db
from .config import DATA, RETENTION_DAYS

def purge():
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        expired = [r[0] for r in con.execute("SELECT id FROM documents WHERE created<?", (time.time() - RETENTION_DAYS * 86400,))]
        for doc in expired:
            db.delete_document(con, doc)
        con.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
        con.execute("DELETE FROM invites WHERE expires<? OR used=1", (time.time(),))
        con.execute("DELETE FROM login_attempts WHERE created<?", (time.time() - 900,))
        con.execute('DELETE FROM requests WHERE expires<?', (time.time(),))
    return len(expired)

def backup():
    # SQLite backup API + an IMMEDIATE transaction prevent file changes during snapshot.
    folder = DATA / "backups" / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=False)
    try:
        with db.connection() as lock:
            lock.execute("BEGIN IMMEDIATE")
            with sqlite3.connect(DATA / "writinglab.sqlite3", timeout=10) as source, sqlite3.connect(folder / "writinglab.sqlite3") as target:
                source.backup(target)
            shutil.copytree(DATA / "files", folder / "files")
        (folder / "snapshot.json").write_text(json.dumps({"created": time.time(), "retention_days": 2}), encoding="utf-8")
    except Exception:
        (folder / "INCOMPLETE").write_text("Do not restore this snapshot.")
        raise
    # Enforce an independently short backup retention window.
    for old in (DATA / "backups").iterdir():
        if old.is_dir() and old.stat().st_mtime < time.time() - 2 * 86400:
            shutil.rmtree(old)
    return folder

def restore(folder):
    folder = Path(folder).resolve()
    if not folder.is_relative_to((DATA / "backups").resolve()) or not (folder / "snapshot.json").exists() or (folder / "INCOMPLETE").exists():
        raise ValueError("Choose a complete snapshot under this project's backup directory.")
    if not (folder / "writinglab.sqlite3").exists() or not (folder / "files").is_dir():
        raise ValueError("Incomplete snapshot")
    ledger = db.read_json(DATA / "deletions.json") if (DATA / "deletions.json").exists() else {}
    # The caller must stop app and worker before restore. Never restore auth sessions.
    with sqlite3.connect(folder / "writinglab.sqlite3") as source, sqlite3.connect(DATA / "writinglab.sqlite3") as target:
        source.backup(target)
    for path in (DATA / "files").iterdir():
        if path.is_dir():
            shutil.rmtree(path)
    shutil.copytree(folder / "files", DATA / "files", dirs_exist_ok=True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM sessions")
        con.execute("DELETE FROM invites")
        for doc in ledger:
            db.delete_document(con, doc)
        con.execute("UPDATE jobs SET state='failed',stage='Restored snapshot',error='RESTORE_INTERRUPTED: Re-run this operation.' WHERE state IN ('queued','running')")
    purge()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["purge", "backup", "restore"])
    parser.add_argument("--snapshot")
    args = parser.parse_args()
    db.init()
    if args.action == "purge":
        print("Purged documents:", purge())
    elif args.action == "backup":
        print(backup())
    elif not args.snapshot:
        parser.error("--snapshot is required")
    else:
        restore(args.snapshot)
        print("Snapshot restored; deletion ledger reapplied, sessions invalidated.")
