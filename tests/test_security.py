import socket
import pytest
from writinglab.sources import validate_url, SourceError

@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/file", "http://user:pass@example.com/", "http://example.com:8080/"])
def test_url_contract(url):
    with pytest.raises(SourceError):
        validate_url(url)

@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "192.168.1.1", "0.0.0.0", "100.64.0.1", "224.0.0.1", "ff02::1"])
def test_private_resolutions_blocked(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 80))])
    with pytest.raises(SourceError, match="SOURCE_BLOCKED"):
        validate_url("http://example.com")

def test_mixed_dns_private_public_blocked(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 80)) for ip in ["1.1.1.1", "127.0.0.1"]])
    with pytest.raises(SourceError):
        validate_url("http://example.com")

def test_public_dns_is_pinned(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443))])
    assert validate_url("https://example.com/path")[1] == "1.1.1.1"

def test_origin_and_csrf(owner):
    assert owner.post("/api/logout", headers={"Origin": "https://evil.example"}).status_code == 403
    assert owner.post("/api/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert owner.post("/api/register", json={"name": "cross", "password": "a-long-test-password"}, headers={"Origin": "https://evil.example"}).status_code == 403

def test_setup_cannot_repeat(owner):
    assert owner.post("/api/setup", json={"name": "another", "password": "a-long-test-password"}).status_code == 409

def test_unknown_login_does_not_crash(client):
    response = client.post("/api/login", json={"name": "unknown", "password": "a-long-test-password"})
    assert response.status_code == 401
