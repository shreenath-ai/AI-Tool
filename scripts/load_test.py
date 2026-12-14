"""Many students at once, measured locally on a separate synthetic QA instance.

Starts its own QA web app (port 8766), worker and model server (port 8769) with a disposable database in
runtime/qa-load. It never uses the owner's app (8765) or model (8081). Every account and every text is
synthetic. The QA services are pinned to two CPUs and the model uses two threads, to imitate a 2-CPU server.

Each simulated student, all starting at the same moment:
  upload a draft and a reference -> wait for both extractions -> confirm both ->
  run detector + similarity against the reference -> request one Humanizer revision.

Usage (from the project folder):
  .\\.venv\\Scripts\\python.exe scripts\\load_test.py --students 1 5 10 20
Results go to runtime/verification/load-test-<time>.json and a table is printed.
The script stops the services it started, unless --keep is given (then use .\\stop.ps1 -QA).
"""
import argparse
import json
import math
import os
from pathlib import Path
import random
import secrets
import statistics
import subprocess
import sys
import threading
import time
import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / 'runtime' / 'qa-load'
PORT, MODEL_PORT = 8766, 8769
BASE = f'http://127.0.0.1:{PORT}'
FORBIDDEN_PORTS = (8765, 8081)  # the owner's app and model: never used or stopped
POLL = 1.0  # seconds between job checks for each student (the real page checks every 2.5 s)
JOB_LIMIT = 1800  # client gives up waiting for one job after this many seconds

TOPICS = [('online tutoring', 'attendance'), ('school gardens', 'nutrition knowledge'), ('peer mentoring', 'first-year retention'),
          ('flexible deadlines', 'assignment quality'), ('bilingual glossaries', 'reading speed'), ('library workshops', 'citation accuracy'),
          ('study groups', 'exam scores'), ('short quizzes', 'long-term recall'), ('campus jobs', 'weekly study time'),
          ('writing centres', 'essay grades'), ('sleep education', 'morning attendance'), ('video lectures', 'note quality')]
NAMES = ['Smith', 'Okafor', 'Chen', 'Garcia', 'Novak', 'Haddad', 'Silva', 'Kim', 'Patel', 'Larsen', 'Mensah', 'Tanaka']
OPENERS = ['This report examines whether {a} changes {b} among university students.',
           'The question in this essay is whether {a} has a measurable effect on {b}.',
           'Many universities now offer {a}, and this paper asks how it relates to {b}.']
MIDDLE = ['A review of {n} studies published between {y1} and {y2} found a small positive association, although most samples were modest.',
          '{who} ({y2}) reported that {p} percent of participants noticed a difference, but the study did not include a control group.',
          'The evidence suggests that {a} may help some students, yet it does not establish a causal relationship.',
          'Several authors note that students who choose {a} may already be more motivated, which makes comparison difficult.',
          'In one survey of {m} students, the effect on {b} was larger for those in their first year of study.',
          'Costs were rarely reported, so it is not clear whether {a} would be affordable for smaller institutions.',
          'Two of the studies were stopped early, and their partial results should be read with caution.']
CLOSERS = ['Further trials with clear outcome measures are needed before wider adoption is recommended.',
           'Until stronger evidence is available, institutions should treat {a} as a promising but unproven option.']
REFERENCE = ['Independent evaluations of campus programmes often reach mixed conclusions about their benefits.',
             'Researchers have argued that small samples and short follow-up periods limit what can be concluded.',
             'Institutions that introduced new support services reported higher satisfaction but similar grades.',
             'Funding decisions are frequently made before the results of controlled trials are known.']


def synthetic_draft(rng):
    """A different, made-up ~250-word essay for every student, so the model cannot reuse a cached prompt."""
    a, b = rng.choice(TOPICS)
    fill = dict(a=a, b=b, n=rng.randint(8, 40), y1=rng.randint(2012, 2018), y2=rng.randint(2019, 2025),
                who=rng.choice(NAMES) + ' and ' + rng.choice(NAMES), p=rng.randint(30, 80), m=rng.randint(120, 900))
    first = [rng.choice(OPENERS)] + rng.sample(MIDDLE, 6)
    second = rng.sample(MIDDLE, 3) + [rng.choice(CLOSERS)]
    return ' '.join(s.format(**fill) for s in first) + '\n\n' + ' '.join(s.format(**fill) for s in second) + '\n'


def synthetic_reference(rng, draft):
    """A reference that shares one sentence with the draft, so similarity has something to find."""
    shared = draft.split('. ')[2].strip()
    lines = rng.sample(REFERENCE, 3)
    return ' '.join(lines[:2]) + ' ' + shared + '. ' + lines[2] + '\n'


# ---------- services ----------

def tree(pid):
    try:
        root = psutil.Process(pid)
        return [root] + root.children(recursive=True)
    except psutil.NoSuchProcess:
        return []


def rss_mb(pid):
    total = 0
    for p in tree(pid):
        try:
            total += p.memory_info().rss
        except psutil.Error:
            pass
    return total / 2**20


def port_open(port):
    return any(c.laddr.port == port and c.status == psutil.CONN_LISTEN for c in psutil.net_connections('tcp'))


def start_services(args):
    for port in (PORT, MODEL_PORT):
        if port_open(port):
            raise SystemExit(f'Port {port} is already in use. Stop the QA services first with .\\stop.ps1 -QA.')
    if QA.exists():
        import shutil
        shutil.rmtree(QA)  # disposable synthetic data from an earlier load test only
    QA.mkdir(parents=True)
    key = secrets.token_urlsafe(32)
    (QA / 'model.key').write_text(key)
    env = os.environ.copy()
    env.update(WRITINGLAB_DATA=str(QA), WRITINGLAB_MODELS=str(args.models), WRITINGLAB_LLAMA_URL=f'http://127.0.0.1:{MODEL_PORT}',
               WRITINGLAB_MAX_ACCOUNTS=str(sum(args.students) + args.late * len(args.students) + 5))  # every run adds new accounts
    commands = [('model', [str(args.llama_server), '-m', str(args.models / 'qwen2.5-1.5b-instruct-q4_k_m.gguf'), '--host', '127.0.0.1',
                           '--port', str(MODEL_PORT), '-t', str(len(args.cpus)), '-c', '4096', '-ngl', '0', '--parallel', '1',
                           '--api-key-file', str(QA / 'model.key'), '--log-disable']),
                ('web', [sys.executable, '-m', 'uvicorn', 'writinglab.main:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log']),
                ('worker', [sys.executable, '-m', 'writinglab.worker'])]
    services = []
    for label, command in commands:
        with (QA / (label + '-out.log')).open('wb') as out, (QA / (label + '-error.log')).open('wb') as err:
            p = subprocess.Popen(command, cwd=ROOT, env=env, stdout=out, stderr=err,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        services.append({'kind': label, 'pid': p.pid})
    # stop.ps1 -QA reads runtime/qa/services.json; keep a copy there so it can stop these too.
    (ROOT / 'runtime' / 'qa').mkdir(parents=True, exist_ok=True)
    for path in (QA / 'services.json', ROOT / 'runtime' / 'qa' / 'services.json'):
        path.write_text(json.dumps(services))
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            httpx.get(BASE + '/health', timeout=2, trust_env=False).raise_for_status()
            if httpx.get(f'http://127.0.0.1:{MODEL_PORT}/health', timeout=2, trust_env=False).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)
    else:
        stop_services(services)
        raise SystemExit('QA services did not start; see logs in ' + str(QA))
    pin(services, args.cpus)
    return services


def pin(services, cpus):
    """Child processes (job runners, parsers) inherit the worker's CPU affinity on Windows and Linux."""
    for service in services:
        for p in tree(service['pid']):
            try:
                p.cpu_affinity(cpus)
            except psutil.Error:
                pass


def stop_services(services):
    for service in services:
        for p in reversed(tree(service['pid'])):
            try:
                p.kill()
            except psutil.Error:
                pass
    print('QA load-test services stopped.', flush=True)


# ---------- background load and memory ----------

def other_load(services, cpus, seconds=5):
    """CPU used by everything except our QA services, measured before a run."""
    ours = {p.pid for s in services for p in tree(s['pid'])} | {os.getpid()}
    procs = [p for p in psutil.process_iter(['name']) if p.pid not in ours]
    for p in procs:
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    per_cpu = psutil.cpu_percent(interval=seconds, percpu=True)
    top = []
    for p in procs:
        try:
            use = p.cpu_percent(None)
        except psutil.Error:
            continue
        if use >= 20 and p.info['name'] != 'System Idle Process':
            top.append({'name': p.info['name'], 'cpu_percent_of_one_cpu': round(use)})
    top.sort(key=lambda x: -x['cpu_percent_of_one_cpu'])
    memory = psutil.virtual_memory()
    return {'machine_cpu_percent': round(sum(per_cpu) / len(per_cpu), 1),
            'pinned_cpus_percent': round(sum(per_cpu[c] for c in cpus) / len(cpus), 1),
            'busy_processes': top[:6], 'ram_available_mb': round(memory.available / 2**20)}


class MemoryWatch(threading.Thread):
    def __init__(self, services):
        super().__init__(daemon=True)
        self.services, self.peak, self.stopping = services, {}, threading.Event()

    def sample(self):
        return {s['kind']: round(rss_mb(s['pid'])) for s in self.services}

    def run(self):
        while not self.stopping.is_set():
            for kind, value in self.sample().items():
                self.peak[kind] = max(self.peak.get(kind, 0), value)
            self.stopping.wait(1)


# ---------- one student ----------

class Student(threading.Thread):
    def __init__(self, index, run_id, invite, start_gate, release=None):
        super().__init__(daemon=True)
        self.index, self.gate, self.release = index, start_gate, release
        self.prefix = 'late_' if release else ''
        self.rng = random.Random(f'{run_id}-{index}')
        # Register before the clock starts: accounts are set up one by one, not measured.
        self.client = httpx.Client(base_url=BASE, headers={'Origin': BASE}, timeout=300, trust_env=False)
        session = self.client.post('/api/register', json={'name': f'qa_load_{run_id}_{index}', 'password': 'synthetic-load-test-only', 'invite': invite})
        session.raise_for_status()
        self.client.headers['X-CSRF-Token'] = session.json()['csrf']
        self.steps, self.problem = [], None

    def record(self, step, started, **extra):
        self.steps.append({'step': self.prefix + step, 'seconds': round(time.monotonic() - started, 2), **extra})

    def call(self, client, method, url, step, **kwargs):
        started = time.monotonic()
        response = client.request(method, url, **kwargs)
        if response.status_code >= 400:
            detail = response.json().get('detail') if 'json' in response.headers.get('content-type', '') else response.text[:200]
            self.record(step, started, ok=False, error=f'HTTP {response.status_code}: {detail}')
            raise RuntimeError(f'{step}: HTTP {response.status_code}: {detail}')
        self.record(step, started, ok=True)
        return response.json()

    def wait_job(self, client, job, step):
        started, waited = time.monotonic(), None
        ahead_first = estimate = None
        while time.monotonic() - started < JOB_LIMIT:
            info = client.get('/api/jobs/' + job).raise_for_status().json()
            if ahead_first is None and 'jobs_ahead' in info:
                ahead_first, estimate = info['jobs_ahead'], info.get('expected_wait_minutes')
            if info['state'] != 'queued' and waited is None:
                waited = time.monotonic() - started
            if info['state'] not in ('queued', 'running'):
                ok = info['state'] in ('succeeded', 'partial')
                extra = {'queue_wait': round(waited, 2), 'run': round(time.monotonic() - started - waited, 2),
                         'state': info['state'], 'ok': ok, 'jobs_ahead_at_start': ahead_first,
                         'estimated_wait_minutes': estimate}
                if not ok:
                    extra['error'] = info.get('error')
                if step == 'revision' and ok and 'result' in info:
                    extra['model_seconds'] = info['result']['seconds']
                self.record(step, started, **extra)
                if not ok:
                    raise RuntimeError(f'{step}: {info["state"]}: {info.get("error")}')
                return info
            time.sleep(POLL)
        self.record(step, started, ok=False, error='CLIENT_GAVE_UP', queue_wait=round(waited, 2) if waited else None)
        raise RuntimeError(f'{step}: still not finished after {JOB_LIMIT} s')

    def run(self):
        draft = synthetic_draft(self.rng)
        reference = synthetic_reference(self.rng, draft)
        self.gate.wait()
        if self.release:
            self.release.wait()  # a late student arrives while revisions are already waiting
        client = self.client
        try:
            begun = time.monotonic()
            versions = []
            for title, text in (('Synthetic draft', draft), ('Synthetic reference', reference)):
                info = self.call(client, 'POST', '/api/documents', 'upload', files={'file': ('draft.txt', text.encode(), 'text/plain')}, data={'title': title})
                versions.append(info)
            for info in versions:
                self.wait_job(client, info['job_id'], 'extraction')
            for info in versions:
                self.call(client, 'POST', f'/api/versions/{info["version_id"]}/confirm', 'confirm', json={'reviewed': True, 'english': True})
            job = self.call(client, 'POST', '/api/analyses', 'analysis_request',
                            json={'version_id': versions[0]['version_id'], 'reference_ids': [versions[1]['version_id']]})['job_id']
            self.wait_job(client, job, 'analysis')
            passage = self.call(client, 'GET', f'/api/versions/{versions[0]["version_id"]}/passages', 'passages')[0]
            job = self.call(client, 'POST', '/api/revisions', 'revision_request',
                            json={'version_id': versions[0]['version_id'], 'start': passage['start'], 'end': passage['end']})['job_id']
            self.wait_job(client, job, 'revision')
            self.steps.append({'step': self.prefix + 'student_total', 'seconds': round(time.monotonic() - begun, 2), 'ok': True, 'revision_words': passage['words']})
        except Exception as exc:
            self.problem = str(exc)[:300]
        finally:
            client.close()


# ---------- one run ----------

def summary(values):
    if not values:
        return None
    values = sorted(values)
    p95 = values[math.ceil(0.95 * len(values)) - 1]  # nearest-rank
    return {'median': round(statistics.median(values), 2), 'p95': round(p95, 2), 'max': round(values[-1], 2)}


def run_once(n, services, cpus, owner, late=0):
    run_id = secrets.token_hex(3)
    load = other_load(services, cpus)
    invites = [owner.post('/api/invites').raise_for_status().json()['invite'] for _ in range(n + late)]
    gate = threading.Barrier(n + late + 1)
    release = threading.Event()
    students = [Student(i, run_id, invites[i], gate) for i in range(n)]
    latecomers = [Student(n + i, run_id, invites[n + i], gate, release) for i in range(late)]

    def release_when_half_revisions_wait():
        # Late students start once half of the main group has asked for its revision.
        while not release.is_set():
            if sum(any(x['step'] == 'revision_request' for x in s.steps) for s in students) >= max(1, n // 2):
                release.set()
            time.sleep(0.5)
    for s in students + latecomers:
        s.start()
    if late:
        threading.Thread(target=release_when_half_revisions_wait, daemon=True).start()
    watch = MemoryWatch(services)
    before = watch.sample()
    watch.start()
    gate.wait()
    started = time.monotonic()
    for s in students + latecomers:
        s.join()
    release.set()
    wall = time.monotonic() - started
    watch.stopping.set()
    watch.join()
    after = watch.sample()
    steps = {}
    for s in students + latecomers:
        for item in s.steps:
            steps.setdefault(item['step'], []).append(item)
    table = {}
    for name, items in steps.items():
        good = [i for i in items if i.get('ok')]
        row = {'count': len(items), 'failed': len(items) - len(good), 'seconds': summary([i['seconds'] for i in good])}
        if any('queue_wait' in i for i in good):
            row['queue_wait'] = summary([i['queue_wait'] for i in good])
            row['run'] = summary([i['run'] for i in good])
        if name.endswith('revision') and any('model_seconds' in i for i in good):
            row['model_seconds'] = summary([i['model_seconds'] for i in good])
        estimated = [i for i in good if i.get('estimated_wait_minutes')]
        if estimated:
            # How often the "about N minutes" shown to the student was long enough.
            row['estimate_long_enough'] = f"{sum(i['queue_wait'] <= 60 * i['estimated_wait_minutes'] for i in estimated)}/{len(estimated)}"
        errors = sorted({i['error'] for i in items if i.get('error')})
        if errors:
            row['errors'] = errors
        table[name] = row
    return {'students': n, 'other_load_before': load, 'wall_seconds': round(wall, 1), 'steps': table,
            'late_students': late, 'problems': [s.problem for s in students + latecomers if s.problem],
            'memory_mb': {'before': before, 'peak': watch.peak, 'after': after}}


def print_run(result):
    load = result['other_load_before']
    print(f"\nN={result['students']} (+{result['late_students']} late)  wall {result['wall_seconds']} s  | other load before: machine {load['machine_cpu_percent']}%, "
          f"pinned CPUs {load['pinned_cpus_percent']}%, free RAM {load['ram_available_mb']} MB")
    for name, row in result['steps'].items():
        s = row['seconds'] or {}
        line = f"  {name:17} n={row['count']:<3} failed={row['failed']:<2} time med {s.get('median')} p95 {s.get('p95')} max {s.get('max')}"
        if 'queue_wait' in row and row['queue_wait']:
            q = row['queue_wait']
            line += f" | wait med {q['median']} p95 {q['p95']} max {q['max']}"
        if 'estimate_long_enough' in row:
            line += f" | estimate long enough {row['estimate_long_enough']}"
        print(line)
    print('  memory MB', result['memory_mb'])
    for p in result['problems']:
        print('  problem:', p)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--students', type=int, nargs='+', default=[1, 5, 10, 20])
    parser.add_argument('--cpus', type=int, nargs='+', default=[4, 6], help='logical CPUs for the QA services (default: two)')
    parser.add_argument('--models', type=Path, default=ROOT / 'models')
    parser.add_argument('--llama-server', type=Path, default=ROOT / 'tools' / ('llama-server.exe' if os.name == 'nt' else 'llama-server'))
    parser.add_argument('--late', type=int, default=0, help='extra students who arrive once half the group has asked for a revision')
    parser.add_argument('--max-failure-share', type=float, default=0.5, help='stop larger runs when this share of students fails')
    parser.add_argument('--keep', action='store_true', help='leave the QA services running (stop them with .\\stop.ps1 -QA)')
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # show each run as it finishes, also when output goes to a file
    assert PORT not in FORBIDDEN_PORTS and MODEL_PORT not in FORBIDDEN_PORTS
    services = start_services(args)
    results = []
    try:
        with httpx.Client(base_url=BASE, headers={'Origin': BASE}, timeout=60, trust_env=False) as owner:
            response = owner.post('/api/setup', json={'name': 'qa_load_owner', 'password': 'synthetic-load-test-only'})
            response.raise_for_status()
            owner.headers['X-CSRF-Token'] = response.json()['csrf']
            idle = {s['kind']: round(rss_mb(s['pid'])) for s in services}
            print('QA services ready; idle memory MB', idle, flush=True)
            for n in args.students:
                result = run_once(n, services, args.cpus, owner, args.late)
                results.append(result)
                print_run(result)
                if len(result['problems']) > args.max_failure_share * n:
                    print('Too many students failed; larger runs skipped.')
                    break
    finally:
        folder = ROOT / 'runtime' / 'verification'
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S')
        report = {'scope': 'synthetic local load test; QA instance only', 'cpus': args.cpus, 'model_threads': len(args.cpus),
                  'poll_seconds': POLL, 'started': stamp, 'runs': results}
        (folder / f'load-test-{stamp}.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print('\nSaved runtime/verification/load-test-' + stamp + '.json')
        if not args.keep:
            stop_services(services)


if __name__ == '__main__':
    main()
