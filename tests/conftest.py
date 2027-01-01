import pytest
from fastapi.testclient import TestClient
from writinglab import config, db, main
from writinglab.main import app

@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(config, "HUMANIZER", True)  # switched off in this version, but its rules stay tested
    monkeypatch.setenv("WRITINGLAB_DATA", str(tmp_path))
    monkeypatch.setattr(main, "SIGNUPS_PER_DAY", 1000)  # every test client shares one address; the limit has its own test
    monkeypatch.setattr(config, "DAILY_WORDS", 0)  # off unless a test switches it on
    config.prepare()
    db.init()
    return tmp_path

@pytest.fixture
def client(isolated):
    with TestClient(app, headers={"Origin": "http://testserver"}) as client:
        yield client

@pytest.fixture
def owner(client):
    response = client.post("/api/setup", json={"name": "owner", "password": "correct-test-password"})
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = response.json()["csrf"]
    return client
