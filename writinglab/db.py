import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from .config import DATA, prepare

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, password TEXT NOT NULL, created REAL NOT NULL, admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, csrf TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS signups(ip TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id), title TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, document TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, parent TEXT, filename TEXT NOT NULL, sha TEXT NOT NULL, created REAL NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id), version TEXT NOT NULL REFERENCES versions(id) ON DELETE CASCADE, kind TEXT NOT NULL, config TEXT NOT NULL, state TEXT NOT NULL, stage TEXT NOT NULL, created REAL NOT NULL, heartbeat REAL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT, cancel INTEGER NOT NULL DEFAULT 0, result TEXT);
CREATE INDEX IF NOT EXISTS jobs_queue ON jobs(state,created);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, owner TEXT, action TEXT, resource TEXT, created REAL);
CREATE TABLE IF NOT EXISTS login_attempts(ip TEXT, created REAL);
CREATE TABLE IF NOT EXISTS quota(month TEXT PRIMARY KEY, reserved INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tombstones(id TEXT PRIMARY KEY, deleted REAL NOT NULL);
CREATE TABLE IF NOT EXISTS usage(job TEXT PRIMARY KEY, owner TEXT NOT NULL, words INTEGER NOT NULL, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS usage_owner ON usage(owner,created);
CREATE TABLE IF NOT EXISTS flow(document TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profiles(owner TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, data TEXT NOT NULL);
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
        # Added for open sign-up: the last sign-in, so unused accounts can be deleted. Older databases gain it here.
        if "seen" not in [r[1] for r in con.execute("PRAGMA table_info(users)")]:
            con.execute("ALTER TABLE users ADD COLUMN seen REAL")
        # A file added only to compare with belongs to the document it was added for, and is deleted with it.
        if "source_for" not in [r[1] for r in con.execute("PRAGMA table_info(documents)")]:
            con.execute("ALTER TABLE documents ADD COLUMN source_for TEXT")
        con.execute("DROP TABLE IF EXISTS invites")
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

# The worker takes short jobs (extraction, analysis, grammar check) before Humanizer revisions, oldest first within each group.
# A revision ties up the model for 10-30 s; an extraction takes about 1 s and should not wait behind it.
# Looking for papers takes one to three minutes, so such a check waits with the revisions.
FINDS = "config LIKE '%\"find_sources\": true%'"
QUEUE_PRIORITY = f"CASE WHEN kind IN ('rewrite','humanize') OR {FINDS} THEN 1 ELSE 0 END"
# Cautious seconds per job, used only to tell a waiting student roughly how long the wait is.
JOB_ESTIMATE_SECONDS = {"extract": 5, "analyse": 10, "grammar": 15, "rewrite": 30, "humanize": 45, "recheck": 5, "find": 90}

def queue_position(con, job):
    """Jobs that will run before this queued job, and a cautious wait estimate in whole minutes."""
    priority = con.execute(f"SELECT {QUEUE_PRIORITY} FROM jobs WHERE id=?", (job["id"],)).fetchone()[0]
    rows = con.execute(f"SELECT CASE WHEN {FINDS} THEN 'find' ELSE kind END AS what,count(*) FROM jobs WHERE state='running' OR (state='queued' AND cancel=0 AND id<>? AND "
                       f"({QUEUE_PRIORITY}<? OR ({QUEUE_PRIORITY}=? AND created<?))) GROUP BY what",
                       (job["id"], priority, priority, job["created"])).fetchall()
    ahead = sum(count for _, count in rows)
    seconds = sum(JOB_ESTIMATE_SECONDS.get(kind, 30) * count for kind, count in rows)
    return ahead, -(-seconds // 60)

def words_used(con, owner):
    """Words this person sent to the checks in the last 24 hours. Failed and cancelled checks do not count;
    checks on a document that was deleted still do, so deleting cannot reset the limit."""
    return con.execute("SELECT coalesce(sum(u.words),0) FROM usage u LEFT JOIN jobs j ON j.id=u.job WHERE u.owner=? AND u.created>? "
                       "AND coalesce(j.state,'') NOT IN ('failed','cancelled')", (owner, time.time() - 86400)).fetchone()[0]

def words_left(con, owner):
    """Words left in the last 24 hours, or None when there is no limit (it is off, or this is the owner)."""
    from .config import DAILY_WORDS
    if not DAILY_WORDS or con.execute("SELECT 1 FROM users WHERE id=? AND admin=1", (owner,)).fetchone():
        return None
    return max(DAILY_WORDS - words_used(con, owner), 0)

def new_job(con, owner, version, kind, config, key=None, words=0):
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
    if kind == "grammar" and con.execute("SELECT 1 FROM jobs WHERE owner=? AND kind='grammar' AND state IN ('queued','running')", (owner,)).fetchone():
        raise ValueError("GRAMMAR_BUSY: Your last grammar check is still waiting or running. You can start another one when it has finished.")
    if kind in ("rewrite", "humanize") and con.execute("SELECT 1 FROM jobs WHERE owner=? AND kind IN ('rewrite','humanize') AND state IN ('queued','running')", (owner,)).fetchone():
        raise ValueError("REVISION_BUSY: Your last revision is still waiting or running. You can ask for another one when it has finished.")
    if words:
        from .config import DAILY_WORDS
        left = words_left(con, owner)
        if left is not None and words > left:
            raise ValueError(f"DAILY_WORD_LIMIT: You can check up to {DAILY_WORDS:,} words in any 24 hours. This check needs {words:,} words "
                             f"and you have {left:,} left. Please try again later, or check a shorter part.")
    job = identifier()
    con.execute("INSERT INTO jobs(id,owner,version,kind,config,state,stage,created) VALUES(?,?,?,?,?,'queued','Waiting for worker',?)",
                (job, owner, version, kind, json.dumps(config), time.time()))
    if words:
        con.execute("INSERT INTO usage VALUES(?,?,?,?)", (job, owner, words, time.time()))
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
    for (source,) in con.execute("SELECT id FROM documents WHERE source_for=?", (document,)).fetchall():
        delete_document(con, source)
    versions = [r[0] for r in con.execute("SELECT id FROM versions WHERE document=?", (document,))]
    con.execute("INSERT OR REPLACE INTO tombstones VALUES(?,?)", (document, time.time()))
    for version in versions:
        path = version_path(version)
        if path.exists():
            shutil.rmtree(path)
        con.execute("DELETE FROM audit WHERE resource=?", (version,))
    con.execute("DELETE FROM audit WHERE resource=?", (document,))
    con.execute("DELETE FROM documents WHERE id=?", (document,))
