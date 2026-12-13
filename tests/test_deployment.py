"""Deployment settings that would expose the app unsafely must stop it from starting."""
import pytest
from writinglab.config import check_deployment


def test_local_hosts_need_no_https():
    check_deployment(["127.0.0.1", "localhost", "testserver"], False)


def test_public_host_requires_secure_cookie():
    with pytest.raises(RuntimeError, match="WRITINGLAB_SECURE_COOKIE=1"):
        check_deployment(["lab.example.org"], False)
    check_deployment(["lab.example.org"], True)


@pytest.mark.parametrize("hosts", [[], ["*"], ["*.example.org"]])
def test_wildcard_or_empty_hosts_rejected(hosts):
    with pytest.raises(RuntimeError):
        check_deployment(hosts, True)


def test_secure_cookie_flag_set(monkeypatch, client):
    from writinglab import main
    monkeypatch.setattr(main, "SECURE_COOKIE", True)
    response = client.post("/api/setup", json={"name": "owner", "password": "correct-test-password"})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie
