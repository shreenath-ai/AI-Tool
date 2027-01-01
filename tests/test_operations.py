import json
import time
import pytest
from writinglab import db
from writinglab.worker import recover
from writinglab.detector import Detector

def insert_document():
    with db.connection() as con:
        owner = con.execute('SELECT id FROM users LIMIT 1').fetchone()[0]
        document, version = db.identifier(), db.identifier()
        con.execute('INSERT INTO documents(id,owner,title,created) VALUES(?,?,?,?)', (document, owner, 'Test', time.time()))
        con.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,0)', (version, document, None, 'test.txt', 'hash', time.time()))
        path = db.version_path(version)
        path.mkdir()
        (path/'source').write_text('Disposable test content')
        job = db.new_job(con, owner, version, 'extract', {})
    return document, version, job

def test_stale_job_recovery_and_retry_limit(owner):
    document, version, job = insert_document()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running',attempts=1,heartbeat=? WHERE id=?", (time.time()-400, job))
    recover()
    with db.connection() as con:
        assert con.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()[0]=='queued'
        con.execute("UPDATE jobs SET state='running',attempts=3,heartbeat=? WHERE id=?", (time.time()-400, job))
    recover()
    with db.connection() as con:
        assert con.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()[0]=='failed'

def test_backup_restore_reapplies_deletions(owner, isolated, monkeypatch):
    from writinglab import maintenance
    monkeypatch.setattr(maintenance, 'DATA', isolated)
    document, version, job = insert_document()
    folder = maintenance.backup()
    with db.connection() as con:
        db.delete_document(con, document)
    maintenance.restore(folder)
    with db.connection() as con:
        assert con.execute('SELECT count(*) FROM documents WHERE id=?',(document,)).fetchone()[0]==0
        assert con.execute('SELECT count(*) FROM sessions').fetchone()[0]==0
    assert not db.version_path(version).exists()

def test_retention_purge(owner, isolated, monkeypatch):
    from writinglab import maintenance
    monkeypatch.setattr(maintenance, 'DATA', isolated)
    document, version, job = insert_document()
    with db.connection() as con:
        con.execute('UPDATE documents SET created=? WHERE id=?',(time.time()-8*86400,document))
    assert maintenance.purge()==1
    assert not db.version_path(version).exists()

def test_deletion_during_job_prevents_resurrection(owner):
    document, version, job = insert_document()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?",(job,))
        db.delete_document(con,document)
    from writinglab.task import run
    run(job)
    assert not db.version_path(version).exists()

def test_fake_model_artifact_rejected(tmp_path):
    (tmp_path/'manifest.json').write_text(json.dumps({'weights_sha256':'invalid'}))
    (tmp_path/'weights.npz').write_bytes(b'not-weights')
    with pytest.raises(ValueError,match='MODEL_INTEGRITY'):
        Detector(tmp_path)

def test_dangerous_host_rejected(client):
    assert client.get('/health',headers={'Host':'attacker.example'}).status_code==400

def test_request_size_checked_before_parsing(client):
    assert client.post('/api/login',content=b'',headers={'Content-Length':str(20*1024*1024)}).status_code==413

def add_student(owner, name='student'):
    from fastapi.testclient import TestClient
    from writinglab.main import app
    student = TestClient(app, headers={'Origin': 'http://testserver'})
    student.headers['X-CSRF-Token'] = student.post('/api/register', json={'name': name, 'password': 'synthetic-student-pass'}).json()['csrf']
    return student

def test_deleted_account_is_gone_and_stays_gone_after_a_restore(owner, isolated, monkeypatch):
    from writinglab import maintenance
    monkeypatch.setattr(maintenance, 'DATA', isolated)
    student = add_student(owner)
    version = student.post('/api/documents', files={'file': ('a.txt', b'Made up text')}).json()['version_id']
    folder = maintenance.backup()
    with pytest.raises(ValueError, match='owner'):
        maintenance.delete_account('owner')
    maintenance.delete_account('student')
    assert student.get('/api/documents').status_code == 401
    maintenance.restore(folder)
    with db.connection() as con:
        assert [r[0] for r in con.execute('SELECT name FROM users')] == ['owner']
        for table in ('documents', 'jobs', 'sessions'):
            assert con.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0
    assert not db.version_path(version).exists()

def test_end_of_beta_keeps_only_the_owner(owner, isolated, monkeypatch):
    from writinglab import maintenance
    monkeypatch.setattr(maintenance, 'DATA', isolated)
    add_student(owner, 'one'), add_student(owner, 'two')
    assert maintenance.delete_students() == 2
    assert owner.get('/api/documents').status_code == 200

def test_password_reset_signs_the_student_out(owner):
    from writinglab import maintenance
    student = add_student(owner)
    with pytest.raises(ValueError):
        maintenance.reset_password('student', 'short')
    maintenance.reset_password('student', 'another-synthetic-pass')
    assert student.get('/api/documents').status_code == 401
    assert student.post('/api/login', json={'name': 'student', 'password': 'synthetic-student-pass'}).status_code == 401
    assert student.post('/api/login', json={'name': 'student', 'password': 'another-synthetic-pass'}).status_code == 200

def test_backup_is_due_by_age_on_disk_and_failures_leave_no_copy(owner, isolated, monkeypatch):
    import os
    from writinglab import maintenance
    monkeypatch.setattr(maintenance, 'DATA', isolated)
    assert maintenance.backup_due()
    folder = maintenance.backup()
    assert not maintenance.backup_due()
    os.utime(folder, (time.time()-90000, time.time()-90000))
    assert maintenance.backup_due()
    monkeypatch.setattr(maintenance.shutil, 'copytree', lambda *a, **k: (_ for _ in ()).throw(OSError('disk full')))
    monkeypatch.setattr(maintenance.time, 'strftime', lambda *a: 'failed-one')
    with pytest.raises(OSError):
        maintenance.backup()
    assert not (isolated/'backups'/'failed-one').exists() and folder.exists()

def test_maintenance_failure_does_not_stop_the_worker(owner, monkeypatch, capsys):
    from writinglab import maintenance, worker
    def broken():
        raise PermissionError('student-file-name.docx')
    ran = []
    monkeypatch.setattr(maintenance, 'purge', broken)
    monkeypatch.setattr(maintenance, 'backup_due', lambda: ran.append(1))
    worker.maintain()
    assert ran and 'student-file-name' not in capsys.readouterr().err

def test_cancelled_job_does_not_return_to_the_line(owner):
    document, version, job = insert_document()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running',cancel=1,attempts=1,heartbeat=? WHERE id=?", (time.time()-400, job))
    recover()
    with db.connection() as con:
        assert con.execute('SELECT state FROM jobs WHERE id=?', (job,)).fetchone()[0] == 'cancelled'

def test_api_description_is_not_public(client):
    assert {client.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json')} == {404}


def test_accounts_unused_for_a_year_are_deleted_but_never_the_owner(owner, isolated, monkeypatch):
    from writinglab import maintenance
    monkeypatch.setattr(maintenance, 'DATA', isolated)
    monkeypatch.setattr(maintenance, 'INACTIVE_DAYS', 365)
    active, idle = add_student(owner, 'active'), add_student(owner, 'idle')
    idle.post('/api/documents', files={'file': ('a.txt', b'Some text from a student who left.', 'text/plain')})
    with db.connection() as con:
        con.execute("UPDATE users SET seen=?, created=? WHERE name IN ('idle','owner')", (time.time() - 366 * 86400,) * 2)
        con.execute("UPDATE users SET seen=? WHERE name='active'", (time.time() - 300 * 86400,))
    maintenance.purge()
    with db.connection() as con:
        assert sorted(r[0] for r in con.execute('SELECT name FROM users')) == ['active', 'owner']
        assert con.execute('SELECT count(*) FROM documents').fetchone()[0] == 0
    # Signing in records the time, which restarts the year.
    assert active.post('/api/login', json={'name': 'active', 'password': 'synthetic-student-pass'}).status_code == 200
    with db.connection() as con:
        assert con.execute("SELECT seen FROM users WHERE name='active'").fetchone()[0] > time.time() - 60
