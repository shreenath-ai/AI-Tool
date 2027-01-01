"""Local retention and coherent online backups. Restore requires stopped services."""
import argparse
import json
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from . import db
from .config import DATA, RETENTION_DAYS, INACTIVE_DAYS

BACKUP_EVERY = 86400

def purge():
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        expired = [r[0] for r in con.execute("SELECT id FROM documents WHERE created<?", (time.time() - RETENTION_DAYS * 86400,))]
        for doc in expired:
            db.delete_document(con, doc)
        con.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
        con.execute("DELETE FROM signups WHERE created<?", (time.time() - 86400,))
        con.execute("DELETE FROM usage WHERE created<?", (time.time() - 2 * 86400,))
        if INACTIVE_DAYS:
            # Student accounts nobody has signed in to for INACTIVE_DAYS (the privacy notice says 12 months). Never the owner.
            unused = [r[0] for r in con.execute("SELECT id FROM users WHERE admin=0 AND coalesce(seen,created)<?", (time.time() - INACTIVE_DAYS * 86400,))]
            for account in unused:
                remove_account(con, account)
        con.execute("DELETE FROM login_attempts WHERE created<?", (time.time() - 900,))
        con.execute('DELETE FROM requests WHERE expires<?', (time.time(),))
    return len(expired)

def backup_due():
    """True when the newest complete snapshot is a day old. Read from disk, so a PC that restarts still gets backups."""
    folder = DATA / "backups"
    done = [f.stat().st_mtime for f in folder.iterdir() if (f / "snapshot.json").exists()] if folder.exists() else []
    return not done or time.time() - max(done) > BACKUP_EVERY

def backup():
    # SQLite backup API + an IMMEDIATE transaction prevent file changes during snapshot.
    folder = DATA / "backups" / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=False)
    try:
        with db.connection() as lock:
            lock.execute("BEGIN IMMEDIATE")
            with closing(sqlite3.connect(DATA / "writinglab.sqlite3", timeout=10)) as source, closing(sqlite3.connect(folder / "writinglab.sqlite3")) as target:
                source.backup(target)
            shutil.copytree(DATA / "files", folder / "files")
        (folder / "snapshot.json").write_text(json.dumps({"created": time.time(), "retention_days": 2}), encoding="utf-8")
    except Exception:
        # Do not keep a second, unusable copy of students' documents.
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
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
    with closing(sqlite3.connect(folder / "writinglab.sqlite3")) as source, closing(sqlite3.connect(DATA / "writinglab.sqlite3")) as target:
        source.backup(target)
    db.init()  # an older snapshot gains the newer tables and columns
    for path in (DATA / "files").iterdir():
        if path.is_dir():
            shutil.rmtree(path)
    shutil.copytree(folder / "files", DATA / "files", dirs_exist_ok=True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM sessions")
        for item in ledger:
            if item.startswith("account:"):
                remove_account(con, item.removeprefix("account:"))
            else:
                db.delete_document(con, item)
        con.execute("UPDATE jobs SET state='failed',stage='Restored snapshot',error='RESTORE_INTERRUPTED: Re-run this operation.' WHERE state IN ('queued','running')")
    purge()

def remove_account(con, account):
    """Delete a student's documents, jobs, activity records, sessions and account."""
    for (doc,) in con.execute("SELECT id FROM documents WHERE owner=?", (account,)).fetchall():
        db.delete_document(con, doc)
    ledger_path = DATA / "deletions.json"
    ledger = db.read_json(ledger_path) if ledger_path.exists() else {}
    db.write_json(ledger_path, ledger | {"account:" + account: time.time()})
    for table in ("jobs", "requests", "audit", "usage"):
        con.execute(f"DELETE FROM {table} WHERE owner=?", (account,))
    con.execute("DELETE FROM users WHERE id=?", (account,))

def find_student(con, name):
    row = con.execute("SELECT id,admin FROM users WHERE name=?", (name,)).fetchone()
    if not row:
        raise ValueError("No account with that name.")
    return row

def delete_account(name):
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        row = find_student(con, name)
        if row["admin"]:
            raise ValueError("The owner account cannot be deleted here.")
        remove_account(con, row["id"])

def delete_students():
    """End of the beta: remove every account except the owner's."""
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        students = [r[0] for r in con.execute("SELECT id FROM users WHERE admin=0")]
        for account in students:
            remove_account(con, account)
    return len(students)

def reset_password(name, password):
    from .main import Login, passwords
    Login(name=name, password=password)  # same length rules as sign-up
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        account = find_student(con, name)["id"]
        con.execute("UPDATE users SET password=? WHERE id=?", (passwords.hash(password), account))
        con.execute("DELETE FROM sessions WHERE user_id=?", (account,))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["purge", "backup", "restore", "accounts", "delete-account", "delete-students", "reset-password"])
    parser.add_argument("--name", help="account name")
    parser.add_argument("--confirm", action="store_true", help="needed by delete-students")
    parser.add_argument("--snapshot")
    args = parser.parse_args()
    db.init()
    if args.action == "purge":
        print("Purged documents:", purge())
    elif args.action == "backup":
        print(backup())
    elif args.action == "accounts":
        with db.connection() as con:
            for row in con.execute("SELECT name,admin,created,seen FROM users ORDER BY created"):
                seen = time.strftime("%Y-%m-%d", time.localtime(row["seen"])) if row["seen"] else "never"
                print(time.strftime("%Y-%m-%d", time.localtime(row["created"])), row["name"], "last sign-in " + seen, "(owner)" if row["admin"] else "")
    elif args.action == "delete-students":
        if not args.confirm:
            parser.error("add --confirm: this deletes every student account and document and cannot be undone")
        print("Deleted student accounts:", delete_students(), "- backups made earlier still hold them for up to two days of running time")
    elif args.action in ("delete-account", "reset-password"):
        if not args.name:
            parser.error("--name is required")
        try:
            if args.action == "delete-account":
                delete_account(args.name)
                print("Account and documents deleted. Backups made earlier still hold them for up to two days of running time.")
            else:
                import getpass
                reset_password(args.name, getpass.getpass("New password (at least 12 characters, not shown): "))
                print("Password changed; the student is signed out everywhere.")
        except ValueError as exc:
            parser.error("Use 2-50 letters, digits, dots, dashes or underscores and a password of 12-128 characters."
                         if type(exc).__name__ == "ValidationError" else str(exc))
    elif not args.snapshot:
        parser.error("--snapshot is required")
    else:
        restore(args.snapshot)
        print("Snapshot restored; deletion ledger reapplied, sessions invalidated.")
