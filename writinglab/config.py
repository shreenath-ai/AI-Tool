import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("WRITINGLAB_DATA", str(ROOT / "runtime"))).resolve()
MODELS = Path(os.environ.get("WRITINGLAB_MODELS", str(ROOT / "models"))).resolve()
MAX_BYTES = 10 * 1024 * 1024
MAX_WORDS = 5000
RETENTION_DAYS = 7
LLAMA_URL = os.environ.get("WRITINGLAB_LLAMA_URL", "http://127.0.0.1:8081")
SECURE_COOKIE = os.environ.get("WRITINGLAB_SECURE_COOKIE", "0") == "1"


def max_accounts(value=None):
    """Most accounts allowed in the pilot, owner included. Default 3; set WRITINGLAB_MAX_ACCOUNTS to raise it."""
    raw = os.environ.get("WRITINGLAB_MAX_ACCOUNTS", "3") if value is None else value
    try:
        number = int(raw)
    except (TypeError, ValueError):
        raise RuntimeError("WRITINGLAB_MAX_ACCOUNTS must be a whole number.") from None
    if not 1 <= number <= 500:
        raise RuntimeError("WRITINGLAB_MAX_ACCOUNTS must be between 1 and 500.")
    return number


MAX_ACCOUNTS = max_accounts()
LOCAL_HOSTS = ("127.0.0.1", "localhost", "testserver", "::1")
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("WRITINGLAB_ALLOWED_HOSTS", ",".join(LOCAL_HOSTS[:3])).split(",") if h.strip()]

def check_deployment(hosts=None, secure=None):
    """Refuse settings that would serve real users over plain HTTP or from any host name."""
    hosts = ALLOWED_HOSTS if hosts is None else hosts
    secure = SECURE_COOKIE if secure is None else secure
    if not hosts:
        raise RuntimeError("WRITINGLAB_ALLOWED_HOSTS is empty.")
    if any("*" in h for h in hosts):
        raise RuntimeError("WRITINGLAB_ALLOWED_HOSTS must list exact host names, without wildcards.")
    public = [h for h in hosts if h not in LOCAL_HOSTS]
    if public and not secure:
        raise RuntimeError("Set WRITINGLAB_SECURE_COOKIE=1 and serve over HTTPS before allowing " + ", ".join(public) + ".")

def prepare():
    for path in (DATA, DATA / "files", MODELS):
        path.mkdir(parents=True, exist_ok=True)
