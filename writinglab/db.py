import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from .config import DATA, prepare

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, password TEXT NOT NULL, created REAL NOT NULL, admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, csrf TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS invites(token TEXT PRIMARY KEY, expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id), title TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, document TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, parent TEXT, filename TEXT NOT NULL, sha TEXT NOT NULL, created REAL NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id), version TEXT NOT NULL REFERENCES versions(id) ON DELETE CASCADE, kind TEXT NOT NULL, config TEXT NOT NULL, state TEXT NOT NULL, stage TEXT NOT NULL, created REAL NOT NULL, heartbeat REAL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT, cancel INTEGER NOT NULL DEFAULT 0, result TEXT);
CREATE INDEX IF NOT EXISTS jobs_queue ON jobs(state,created);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, owner TEXT, action TEXT, resource TEXT, created REAL);
CREATE TABLE IF NOT EXISTS login_attempts(ip TEXT, created REAL);
CREATE TABLE IF NOT EXISTS quota(month TEXT PRIMARY KEY, reserved INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tombstones(id TEXT PRIMARY KEY, deleted REAL NOT NULL);
CREATE TABLE IF NOT EXISTS requests(owner TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, payload TEXT NOT NULL, job TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE, expires REAL NOT NULL, PRIMARY KEY(owner,kind,key));
"""

def identifier():
    return secrets.token_hex(16)

@contextmanager
def connection():
    prepare()
    con = sqlite3.connect(DATA / "writinglab.sqlite3", timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=10000")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init():
    with connection() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        con.execute("PRAGMA user_version=1")

def audit(con, owner, action, resource):
    con.execute("INSERT INTO audit(owner,action,resource,created) VALUES(?,?,?,?)", (owner, action, resource, time.time()))

def version_path(version):
    if len(version) != 32 or any(c not in "0123456789abcdef" for c in version):
        raise ValueError("Invalid version ID")
    return DATA / "files" / version

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)

def extraction(version):
    return read_json(version_path(version) / "extraction.json")

def new_job(con, owner, version, kind, config, key=None):
    from .text import sha
    payload = sha(json.dumps({'version': version, 'config': config}, sort_keys=True))
    con.execute('DELETE FROM requests WHERE expires<?', (time.time(),))
    if key:
        if len(key) > 100:
            raise ValueError('IDEMPOTENCY_KEY_LIMIT: Maximum key length is 100 characters.')
        existing = con.execute('SELECT payload,job FROM requests WHERE owner=? AND kind=? AND key=?', (owner,kind,key)).fetchone()
        if existing:
            if existing['payload'] != payload:
                raise ValueError('IDEMPOTENCY_CONFLICT: This key was used with different inputs.')
            return existing['job']
    if con.execute("SELECT count(*) FROM jobs WHERE owner=? AND state IN ('queued','running')", (owner,)).fetchone()[0] >= 3:
        raise ValueError("QUEUE_LIMIT: At most three active jobs per user.")
    job = identifier()
    con.execute("INSERT INTO jobs(id,owner,version,kind,config,state,stage,created) VALUES(?,?,?,?,?,'queued','Waiting for worker',?)",
                (job, owner, version, kind, json.dumps(config), time.time()))
    if key:
        con.execute('INSERT INTO requests VALUES(?,?,?,?,?,?)', (owner,kind,key,payload,job,time.time()+86400))
    return job

def delete_document(con, document):
    import shutil
    # Keep a non-content deletion ledger outside snapshots; restores must reapply it.
    ledger_path = DATA / "deletions.json"
    ledger = read_json(ledger_path) if ledger_path.exists() else {}
    ledger[document] = time.time()
    write_json(ledger_path, ledger)
    versions = [r[0] for r in con.execute("SELECT id FROM versions WHERE document=?", (document,))]
    con.execute("INSERT OR REPLACE INTO tombstones VALUES(?,?)", (document, time.time()))
    for version in versions:
        path = version_path(version)
        if path.exists():
            shutil.rmtree(path)
        con.execute("DELETE FROM audit WHERE resource=?", (version,))
    con.execute("DELETE FROM audit WHERE resource=?", (document,))
    con.execute("DELETE FROM documents WHERE id=?", (document,))
