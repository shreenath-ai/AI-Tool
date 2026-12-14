"""Behaviour that matters when many students use the app at once (see docs/CAPACITY.md)."""
import os
import subprocess
import sys
import time
import pytest
from fastapi.testclient import TestClient
from writinglab import config, db, main, worker
from writinglab.main import app

TEXT = "The review included twenty four independent studies from several countries and assessed attendance outcomes over three years. " * 3


def register(owner, name):
    invite = owner.post("/api/invites")
    if invite.status_code != 200:
        return invite
    student = TestClient(app, headers={"Origin": "http://testserver"})
    response = student.post("/api/register", json={"name": name, "password": "student-test-password", "invite": invite.json()["invite"]})
    assert response.status_code == 200, response.text
    student.headers["X-CSRF-Token"] = response.json()["csrf"]
    return student


def upload(client, name="a.txt"):
    info = client.post("/api/documents", files={"file": (name, TEXT.encode(), "text/plain")}).json()
    time.sleep(0.01)  # distinct creation times keep the queue order exact
    return info


def ready_version(client):
    """An uploaded, extracted and confirmed version, with its extraction job finished."""
    from writinglab.task import run
    info = upload(client)
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (info["job_id"],))
    run(info["job_id"])
    assert client.post(f"/api/versions/{info['version_id']}/confirm", json={"reviewed": True, "english": True}).status_code == 200
    return info["version_id"]


def ask_revision(client, version):
    response = client.post("/api/revisions", json={"version_id": version, "start": 0, "end": len(TEXT.strip())})
    time.sleep(0.01)
    return response


def test_account_limit_is_configurable(owner, monkeypatch):
    monkeypatch.setattr(main, "MAX_ACCOUNTS", 4)
    students = [register(owner, f"student{i}") for i in range(3)]
    assert all(isinstance(s, TestClient) for s in students)
    refused = register(owner, "student3")
    assert refused.status_code == 409
    assert "limited to 4 accounts" in refused.json()["detail"]


@pytest.mark.parametrize("value", ["abc", "0", "501", "-5", "3.5", "1e3"])
def test_bad_account_limit_stops_start_up(value):
    env = dict(os.environ, WRITINGLAB_MAX_ACCOUNTS=value)
    result = subprocess.run([sys.executable, "-c", "import writinglab.config"], cwd=config.ROOT, env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "WRITINGLAB_MAX_ACCOUNTS must be a whole number from 1 to 500" in result.stderr


def test_whole_number_settings(monkeypatch):
    monkeypatch.setenv("WRITINGLAB_MAX_ACCOUNTS", " 31 ")
    assert config.whole_number("WRITINGLAB_MAX_ACCOUNTS", 3, 1, 500) == 31
    monkeypatch.delenv("WRITINGLAB_MAX_ACCOUNTS")
    assert config.whole_number("WRITINGLAB_MAX_ACCOUNTS", 3, 1, 500) == 3
    monkeypatch.setenv("WRITINGLAB_DAILY_REVISIONS", "-1")
    with pytest.raises(RuntimeError, match="WRITINGLAB_DAILY_REVISIONS must be a whole number from 0 to 1000"):
        config.whole_number("WRITINGLAB_DAILY_REVISIONS", 0, 0, 1000)


def test_queued_job_shows_its_place_and_wait(owner, monkeypatch):
    monkeypatch.setattr(main, "MAX_ACCOUNTS", 10)
    other = register(owner, "other")
    first, second = upload(other, "a.txt"), upload(other, "b.txt")
    mine = upload(owner, "c.txt")
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (first["job_id"],))
    job = owner.get("/api/jobs/" + mine["job_id"]).json()
    # One running and one older queued extraction, both another student's: only counts are shown.
    assert job["state"] == "queued"
    assert job["jobs_ahead"] == 2 and job["expected_wait_minutes"] == 1
    assert job["stage"] == "Waiting: the server is busy, 2 jobs ahead of yours (about 1 minute)"
    listed = owner.get("/api/jobs").json()
    assert listed[0]["jobs_ahead"] == 2 and listed[0]["stage"] == job["stage"]
    assert other.get("/api/jobs/" + second["job_id"]).json()["stage"] == "Waiting: the server is busy, 1 job ahead of yours (about 1 minute)"
    # A cancelled job no longer counts, and a running job has no place.
    other.post("/api/jobs/" + second["job_id"] + "/cancel")
    assert owner.get("/api/jobs/" + mine["job_id"]).json()["jobs_ahead"] == 1
    assert "jobs_ahead" not in other.get("/api/jobs/" + first["job_id"]).json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='succeeded' WHERE id=?", (first["job_id"],))
    assert owner.get("/api/jobs/" + mine["job_id"]).json()["stage"] == "Starting soon"


def test_short_jobs_run_before_revisions(owner, monkeypatch):
    monkeypatch.setattr(main, "MAX_ACCOUNTS", 10)
    students = [register(owner, f"s{i}") for i in range(3)]
    versions = [ready_version(s) for s in students]
    revisions = [ask_revision(s, v).json()["job_id"] for s, v in zip(students, versions)]
    late_upload = upload(owner, "late.txt")
    # The newest job is an extraction: it waits only for running work, not for the three revisions.
    late = owner.get("/api/jobs/" + late_upload["job_id"]).json()
    assert late["jobs_ahead"] == 0 and late["stage"] == "Starting soon"
    last = students[2].get("/api/jobs/" + revisions[2]).json()
    assert last["jobs_ahead"] == 3  # two older revisions and the extraction
    assert last["expected_wait_minutes"] == 2  # 30 + 30 + 5 seconds, rounded up
    assert last["stage"].endswith("3 jobs ahead of yours (about 2 minutes)")
    # The worker really takes them in that order.
    order = []
    monkeypatch.setattr(worker.subprocess, "Popen", lambda args, **kw: order.append(args[-1]) or Finished())
    while worker.once():
        with db.connection() as con:
            con.execute("UPDATE jobs SET state='succeeded' WHERE id=?", (order[-1],))
    assert order == [late_upload["job_id"], *revisions]


class Finished:
    def poll(self):
        return 0


def test_one_revision_at_a_time(owner):
    version = ready_version(owner)
    first = ask_revision(owner, version)
    assert first.status_code == 202
    second = ask_revision(owner, version)
    assert second.status_code == 422
    assert second.json()["detail"].startswith("REVISION_BUSY: Your last revision is still waiting or running.")
    # Retrying the same request with its idempotency key returns the same job instead of a refusal.
    keyed = {"version_id": version, "start": 0, "end": len(TEXT.strip())}
    owner.post("/api/jobs/" + first.json()["job_id"] + "/cancel")
    one = owner.post("/api/revisions", json=keyed, headers={"Idempotency-Key": "k1"})
    again = owner.post("/api/revisions", json=keyed, headers={"Idempotency-Key": "k1"})
    assert one.status_code == again.status_code == 202 and one.json() == again.json()
    # Once it has finished, the student can ask again.
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='succeeded' WHERE id=?", (one.json()["job_id"],))
    assert ask_revision(owner, version).status_code == 202


def test_daily_revision_limit_is_off_by_default_and_configurable(owner, monkeypatch):
    version = ready_version(owner)
    assert config.DAILY_REVISIONS == 0 or os.environ.get("WRITINGLAB_DAILY_REVISIONS")

    def finish_all():
        with db.connection() as con:
            con.execute("UPDATE jobs SET state='succeeded' WHERE kind='rewrite' AND state IN ('queued','running')")

    monkeypatch.setattr(config, "DAILY_REVISIONS", 0)
    for _ in range(3):
        assert ask_revision(owner, version).status_code == 202
        finish_all()
    monkeypatch.setattr(config, "DAILY_REVISIONS", 4)
    assert ask_revision(owner, version).status_code == 202
    finish_all()
    refused = ask_revision(owner, version)
    assert refused.status_code == 422 and "REVISION_DAILY_LIMIT: You have used your 4 revisions" in refused.json()["detail"]
    # A failed revision does not count.
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='failed' WHERE rowid=(SELECT min(rowid) FROM jobs WHERE kind='rewrite')")
    again = ask_revision(owner, version)
    assert again.status_code == 202, again.text
    finish_all()
    assert "REVISION_DAILY_LIMIT" in ask_revision(owner, version).json()["detail"]
    # Revisions older than 24 hours no longer count.
    with db.connection() as con:
        con.execute("UPDATE jobs SET created=created-90000 WHERE rowid=(SELECT max(rowid) FROM jobs WHERE kind='rewrite')")
    assert ask_revision(owner, version).status_code == 202
