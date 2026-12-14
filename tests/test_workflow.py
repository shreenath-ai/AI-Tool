import json
import time
from fastapi.testclient import TestClient
from writinglab.main import app
from writinglab import db
from writinglab.task import run

TEXT = "The review included twenty four independent studies from several countries and assessed attendance outcomes over three years. " * 5

def add(client, text=TEXT):
    response = client.post("/api/documents", files={"file": ("sample.txt", text.encode(), "text/plain")})
    assert response.status_code == 202, response.text
    info = response.json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running',heartbeat=? WHERE id=?", (time.time(), info["job_id"]))
    run(info["job_id"])
    return info

def test_extraction_review_required(owner):
    info = add(owner)
    response = owner.post("/api/analyses", json={"version_id": info["version_id"]})
    assert response.status_code == 409
    assert owner.post('/api/versions/'+info["version_id"]+'/confirm', json={'reviewed': True, 'english': True}).status_code == 200
    assert owner.get('/api/versions/'+info["version_id"]).json()["reviewed"] == 1

def test_owned_isolation(owner):
    info = add(owner)
    invite = owner.post("/api/invites").json()["invite"]
    with TestClient(app, headers={"Origin": "http://testserver"}) as second:
        response = second.post('/api/register', json={"name": "second", "password": "another-long-password", "invite": invite})
        assert response.status_code == 200
        second.headers["X-CSRF-Token"] = response.json()["csrf"]
        assert second.get('/api/versions/'+info["version_id"]).status_code == 404
        assert second.get('/api/jobs/'+info["job_id"]).status_code == 404
        assert second.get('/api/versions/'+info["version_id"]+'/export').status_code == 404
        assert second.delete('/api/documents/'+info["document_id"]).status_code == 404
        assert second.get('/api/documents').json() == []
        assert second.post('/api/invites').status_code == 403

def test_real_similarity_job(owner):
    original, ref = add(owner), add(owner)
    for item in (original, ref):
        owner.post('/api/versions/'+item["version_id"]+'/confirm', json={'reviewed': True, 'english': True})
    result = owner.post('/api/analyses', json={"version_id": original["version_id"], "detector": False, "reference_ids": [ref["version_id"]]}).json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (result["job_id"],))
    run(result["job_id"])
    job = owner.get('/api/jobs/'+result["job_id"]).json()
    assert job['state'] == 'succeeded'
    assert job['result']['similarity']['coverage'] == 100
    assert owner.get('/api/jobs/'+result['job_id']+'/export').status_code == 200

def test_no_sources_is_not_assessable(owner):
    info = add(owner)
    owner.post('/api/versions/'+info['version_id']+'/confirm', json={'reviewed': True, 'english': True})
    job = owner.post('/api/analyses', json={"version_id": info['version_id'], "detector": False}).json()['job_id']
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
    run(job)
    result = owner.get('/api/jobs/'+job).json()
    assert result['state'] == 'partial'
    assert result['result']['similarity']['coverage'] is None

def test_search_consent_and_self_reference(owner):
    info = add(owner)
    owner.post('/api/versions/'+info['version_id']+'/confirm', json={'reviewed': True, 'english': True})
    assert owner.post('/api/analyses', json={"version_id": info['version_id'], "search_queries": ["private excerpt"]}).status_code == 422
    assert owner.post('/api/analyses', json={"version_id": info['version_id'], "reference_ids": [info['version_id']]}).status_code == 422

def test_idempotent_analysis_and_payload_conflict(owner):
    info = add(owner)
    owner.post('/api/versions/'+info['version_id']+'/confirm',json={'reviewed':True,'english':True})
    headers = {'Idempotency-Key':'test-request-1'}
    payload = {'version_id': info['version_id']}
    first = owner.post('/api/analyses',json=payload,headers=headers)
    second = owner.post('/api/analyses',json=payload,headers=headers)
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert owner.post('/api/analyses',json=payload|{'detector':False},headers=headers).status_code == 422

def test_cancel_before_execution(owner):
    response = owner.post('/api/documents', files={'file': ('sample.txt', TEXT.encode())}).json()
    assert owner.post('/api/jobs/'+response['job_id']+'/cancel').status_code == 200
    assert owner.get('/api/jobs/'+response['job_id']).json()['state'] == 'cancelled'

def test_delete_cascades_and_cannot_reappear(owner):
    info = add(owner)
    path = db.version_path(info['version_id'])
    assert path.exists()
    assert owner.delete('/api/documents/'+info['document_id']).status_code == 200
    assert not path.exists()
    assert owner.get('/api/jobs/'+info['job_id']).status_code == 404
    assert owner.get('/api/versions/'+info['version_id']).status_code == 404
    with db.connection() as con:
        assert con.execute('SELECT count(*) FROM jobs').fetchone()[0] == 0

def test_revision_review_and_idempotent_acceptance(owner, monkeypatch):
    info = add(owner)
    owner.post('/api/versions/'+info['version_id']+'/confirm', json={'reviewed': True, 'english': True})
    from writinglab import rewriter
    from writinglab.preservation import check
    # Explicit test double for workflow validation; real-model smoke is separate.
    monkeypatch.setattr(rewriter, 'rewrite', lambda text, protected: {'original': text, 'revised': text.replace('twenty four','twenty five'), 'preservation': check(text,text.replace('twenty four','twenty five')), 'diff': []})
    job = owner.post('/api/revisions', json={'version_id': info['version_id'], 'start': 0, 'end': len(TEXT.strip())}).json()['job_id']
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
    run(job)
    assert owner.post('/api/revisions/'+job+'/accept', json={'reviewed': False}).status_code == 422
    assert owner.post('/api/revisions/'+job+'/accept', json={'reviewed': True}).status_code == 422
    response = owner.post('/api/revisions/'+job+'/accept', json={'reviewed': True, 'acknowledge_changes': True})
    assert response.status_code == 201
    assert response.json() == owner.post('/api/revisions/'+job+'/accept', json={'reviewed': True, 'acknowledge_changes': True}).json()
    assert db.extraction(info['version_id'])['text'] == TEXT.strip()

def test_protected_phrase_cannot_be_overridden(owner, monkeypatch):
    from writinglab import rewriter
    from writinglab.preservation import check
    info = add(owner)
    owner.post('/api/versions/'+info['version_id']+'/confirm', json={'reviewed': True, 'english': True})
    payload = dict(version_id=info['version_id'], start=0, end=len(TEXT.strip()))
    assert owner.post('/api/revisions', json=dict(payload, protected=['missing'])).status_code == 422
    monkeypatch.setattr(rewriter, 'rewrite', lambda text, protected: {
        'original': text, 'revised': 'changed', 'preservation': check(text,'changed',protected)})
    job = owner.post('/api/revisions', json=dict(payload, protected=['twenty four'])).json()['job_id']
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
    run(job)
    response = owner.post('/api/revisions/'+job+'/accept', json={'reviewed': True, 'acknowledge_changes': True})
    assert response.status_code == 422 and 'PROTECTED_TEXT' in response.text


def test_account_limit_is_configurable(owner, monkeypatch):
    from writinglab import config
    monkeypatch.setattr(config, "MAX_ACCOUNTS", 2)
    invite = owner.post("/api/invites").json()["invite"]
    with TestClient(app, headers={"Origin": "http://testserver"}) as second:
        assert second.post('/api/register', json={"name": "second", "password": "another-long-password", "invite": invite}).status_code == 200
    response = owner.post("/api/invites")
    assert response.status_code == 409 and "2 accounts" in response.json()["detail"]
    monkeypatch.setattr(config, "MAX_ACCOUNTS", 5)
    assert owner.post("/api/invites").status_code == 200


def test_account_limit_setting_is_checked():
    import pytest
    from writinglab import config
    assert config.max_accounts("40") == 40
    for bad in ("0", "501", "many"):
        with pytest.raises(RuntimeError):
            config.max_accounts(bad)
