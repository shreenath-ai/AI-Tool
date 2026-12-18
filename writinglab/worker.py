import subprocess
import sys
import time
from . import db

def recover():
    with db.connection() as con:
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

def main():
    from .grammar import check_url
    check_url()  # refuse a grammar checker that is not on this machine
    db.init()
    # One worker by default; atomic job claims remain safe if another is started.
    print("Writing Lab worker ready", flush=True)
    last_maintenance = 0
    last_backup = time.monotonic()
    while True:
        if time.monotonic() - last_maintenance > 3600:
            from .maintenance import purge
            purge()
            last_maintenance = time.monotonic()
        if time.monotonic() - last_backup > 86400:
            from .maintenance import backup
            backup()
            last_backup = time.monotonic()
        recover()
        if not once():
            time.sleep(1)

if __name__ == "__main__":
    main()
