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
    student = TestClient(app, headers={"Origin": "http://testserver"})
    response = student.post("/api/register", json={"name": name, "password": "student-test-password"})
    if response.status_code != 200:
        return response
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
    assert refused.status_code == 403
    assert refused.json()["detail"].startswith("SIGNUP_FULL: Submitoo has no room for new accounts")


def test_open_sign_up_needs_no_invitation_but_limits_each_connection(owner, monkeypatch):
    monkeypatch.setattr(main, "MAX_ACCOUNTS", 10)
    monkeypatch.setattr(main, "SIGNUPS_PER_DAY", 2)
    assert isinstance(register(owner, "first"), TestClient) and isinstance(register(owner, "second"), TestClient)
    refused = register(owner, "third")
    assert refused.status_code == 429 and refused.json()["detail"].startswith("SIGNUP_LIMIT")
    assert owner.post("/api/invites").status_code in (404, 405)  # invitation codes are gone
    # A day later the same connection may make another account.
    with db.connection() as con:
        con.execute("UPDATE signups SET created=created-90000")
    assert isinstance(register(owner, "third"), TestClient)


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
    monkeypatch.setenv("WRITINGLAB_DAILY_WORDS", "-1")
    with pytest.raises(RuntimeError, match="WRITINGLAB_DAILY_WORDS must be a whole number from 0 to 1000000"):
        config.whole_number("WRITINGLAB_DAILY_WORDS", 0, 0, 1000000)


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


def test_daily_word_limit_covers_every_tool(owner, monkeypatch):
    monkeypatch.setattr(main, "MAX_ACCOUNTS", 10)
    student = register(owner, "student")
    version = ready_version(student)
    from writinglab.text import tokens
    words = len(tokens(TEXT.strip()))  # the document and the whole-text revision are the same size
    analyse = lambda: student.post("/api/analyses", json={"version_id": version, "detector": False})
    check = lambda: student.post("/api/grammar", json={"version_id": version})

    def finish_all():
        with db.connection() as con:
            con.execute("UPDATE jobs SET state='succeeded' WHERE state IN ('queued','running')")

    # Off: no limit, and the page is told so.
    assert student.get("/api/me").json()["daily_words"] is None
    assert analyse().status_code == 202
    finish_all()
    monkeypatch.setattr(config, "DAILY_WORDS", words * 4)
    me = student.get("/api/me").json()
    assert me["daily_words"] == words * 4 and me["words_left"] == words * 3  # checks made while it was off still count
    assert analyse().status_code == 202 and check().status_code == 202
    finish_all()
    assert ask_revision(student, version).status_code == 202
    finish_all()
    assert student.get("/api/me").json()["words_left"] == 0
    refused = check()
    assert refused.status_code == 422
    assert refused.json()["detail"] == (f"DAILY_WORD_LIMIT: You can check up to {words * 4:,} words in any 24 hours. "
                                        f"This check needs {words} words and you have 0 left. Please try again later, or check a shorter part.")
    assert "DAILY_WORD_LIMIT" in analyse().json()["detail"] and "DAILY_WORD_LIMIT" in ask_revision(student, version).json()["detail"]
    # A failed check gives its words back.
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='failed' WHERE kind='grammar'")
    assert check().status_code == 202
    finish_all()
    # Deleting the document does not give them back.
    document = student.get("/api/documents").json()[0]["id"]
    assert student.delete("/api/documents/" + document).status_code == 200
    again = ready_version(student)
    assert "DAILY_WORD_LIMIT" in student.post("/api/grammar", json={"version_id": again}).json()["detail"]
    # After 24 hours the words are available again.
    with db.connection() as con:
        con.execute("UPDATE usage SET created=created-90000")
    assert student.post("/api/grammar", json={"version_id": again}).status_code == 202
    # The owner has no limit.
    assert owner.get("/api/me").json()["words_left"] is None
    mine = ready_version(owner)
    for _ in range(5):
        assert owner.post("/api/analyses", json={"version_id": mine, "detector": False}).status_code == 202
        finish_all()