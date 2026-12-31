import sqlite3
import subprocess
import sys
import time
from . import db

def recover():
    with db.connection() as con:
        # A cancelled job must not go back in the line: nothing would ever claim it, and it would block its owner.
        con.execute("UPDATE jobs SET state='cancelled',stage='cancelled' WHERE cancel=1 AND (state='queued' OR (state='running' AND heartbeat<?))", (time.time() - 300,))
        con.execute("UPDATE jobs SET state=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,stage='Recovered after worker interruption',error=CASE WHEN attempts>=3 THEN 'RETRY_LIMIT: Worker repeatedly interrupted.' ELSE NULL END WHERE state='running' AND heartbeat<?", (time.time() - 300,))

def once():
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(f"SELECT * FROM jobs WHERE state='queued' AND cancel=0 ORDER BY {db.QUEUE_PRIORITY},created LIMIT 1").fetchone()
        if not row:
            return False
        job = dict(row)
        con.execute("UPDATE jobs SET state='running',stage='Processing',heartbeat=?,attempts=attempts+1 WHERE id=?", (time.time(), job["id"]))
    process = subprocess.Popen([sys.executable, "-m", "writinglab.task", job["id"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + (240 if job["kind"] != "extract" else 45)
    while process.poll() is None:
        with db.connection() as con:
            current = con.execute("SELECT cancel FROM jobs WHERE id=?", (job["id"],)).fetchone()
            stop = not current or current["cancel"] or time.monotonic() > deadline
            if stop:
                process.kill()
                process.wait(timeout=10)
                state = "cancelled" if not current or current["cancel"] else "failed"
                con.execute("UPDATE jobs SET state=?,stage=?,error=? WHERE id=?", (state, state, None if state == "cancelled" else "JOB_TIMEOUT: Processing exceeded its deadline.", job["id"]))
                return True
            con.execute("UPDATE jobs SET heartbeat=? WHERE id=?", (time.time(), job["id"]))
        time.sleep(.5)
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='failed',stage='Failed',error='WORKER_EXIT: Job process ended before saving a result.' WHERE id=? AND state='running'", (job["id"],))
    return True

def maintain():
    """Hourly clean-up and the daily backup. A failure is reported and retried next hour; it must not stop students' jobs."""
    from . import maintenance
    for name, step in (("purge", maintenance.purge), ("backup", lambda: maintenance.backup_due() and maintenance.backup())):
        try:
            step()
        except Exception as exc:
            # The type only: messages can contain file names.
            print(f"Maintenance step failed: {name}: {type(exc).__name__}", file=sys.stderr, flush=True)

def main():
    from .grammar import check_url
    check_url()  # refuse a grammar checker that is not on this machine
    db.init()
    # One worker by default; atomic job claims remain safe if another is started.
    print("Writing Lab worker ready", flush=True)
    last_maintenance = None
    while True:
        if last_maintenance is None or time.monotonic() - last_maintenance > 3600:
            maintain()
            last_maintenance = time.monotonic()
        try:
            recover()
            worked = once()
        except (sqlite3.Error, OSError) as exc:
            print(f"Worker retrying after {type(exc).__name__}", file=sys.stderr, flush=True)
            time.sleep(5)
            continue
        if not worked:
            time.sleep(1)

if __name__ == "__main__":
    main()
