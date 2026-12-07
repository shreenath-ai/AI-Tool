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
        con.execute('INSERT INTO documents VALUES(?,?,?,?)', (document, owner, 'Test', time.time()))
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
