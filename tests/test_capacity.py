"""Behaviour that matters when many students use the app at once (see docs/CAPACITY.md)."""
import time
from fastapi.testclient import TestClient
from writinglab import db, main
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


def test_account_limit_is_configurable(owner, monkeypatch):
    monkeypatch.setattr(main, "MAX_ACCOUNTS", 4)
    students = [register(owner, f"student{i}") for i in range(3)]
    assert all(isinstance(s, TestClient) for s in students)
    refused = register(owner, "student3")
    assert refused.status_code == 409
    assert "limited to 4 accounts" in refused.json()["detail"]


def test_queued_job_shows_its_place(owner, monkeypatch):
    monkeypatch.setattr(main, "MAX_ACCOUNTS", 10)
    other = register(owner, "other")
    first = other.post("/api/documents", files={"file": ("a.txt", TEXT.encode(), "text/plain")}).json()
    time.sleep(0.01)
    second = other.post("/api/documents", files={"file": ("b.txt", TEXT.encode(), "text/plain")}).json()
    time.sleep(0.01)
    mine = owner.post("/api/documents", files={"file": ("c.txt", TEXT.encode(), "text/plain")}).json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (first["job_id"],))
    job = owner.get("/api/jobs/" + mine["job_id"]).json()
    # One running and one older queued job, both another student's: only a count is shown, nothing about them.
    assert job["state"] == "queued"
    assert job["jobs_ahead"] == 2
    assert job["stage"] == "Waiting: the server is busy, 2 jobs ahead of yours"
    listed = owner.get("/api/jobs").json()
    assert listed[0]["jobs_ahead"] == 2 and listed[0]["stage"] == job["stage"]
    assert other.get("/api/jobs/" + second["job_id"]).json()["stage"] == "Waiting: the server is busy, 1 job ahead of yours"
    # A cancelled job no longer counts, and a running job has no place.
    other.post("/api/jobs/" + second["job_id"] + "/cancel")
    assert owner.get("/api/jobs/" + mine["job_id"]).json()["jobs_ahead"] == 1
    assert "jobs_ahead" not in other.get("/api/jobs/" + first["job_id"]).json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='succeeded' WHERE id=?", (first["job_id"],))
    assert owner.get("/api/jobs/" + mine["job_id"]).json()["stage"] == "Starting soon"
