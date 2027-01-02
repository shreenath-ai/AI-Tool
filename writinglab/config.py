import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("WRITINGLAB_DATA", str(ROOT / "runtime"))).resolve()
MODELS = Path(os.environ.get("WRITINGLAB_MODELS", str(ROOT / "models"))).resolve()
MAX_BYTES = 10 * 1024 * 1024
MAX_WORDS = 5000
RETENTION_DAYS = 7

def whole_number(name, default, low, high):
    """Read a whole-number setting; refuse to start with a clear message when it is wrong."""
    value = os.environ.get(name, "").strip() or str(default)
    if not value.isdigit() or not low <= int(value) <= high:
        raise RuntimeError(f"{name} must be a whole number from {low} to {high} (got {value!r}).")
    return int(value)

# Accounts including the owner. Default keeps the early three-person pilot; raise it for the student beta.
MAX_ACCOUNTS = whole_number("WRITINGLAB_MAX_ACCOUNTS", 3, 1, 500)
# Words each person may send to the checks (all four tools together) in any 24 hours. 0 means no limit.
DAILY_WORDS = whole_number("WRITINGLAB_DAILY_WORDS", 0, 0, 1000000)
# Checks of one document in any 24 hours. A document's words count only once, so this stops endless free repeats.
CHECKS_PER_DOCUMENT = 20
# New accounts from one network address in any 24 hours, so one visitor cannot fill every place.
SIGNUPS_PER_DAY = whole_number("WRITINGLAB_SIGNUPS_PER_DAY", 3, 1, 1000)
# Student accounts not signed in to for this many days are deleted with their documents. 0 keeps them.
INACTIVE_DAYS = whole_number("WRITINGLAB_INACTIVE_DAYS", 365, 0, 3650)
# Look for papers for sentences without a source: key words go to OpenAlex, Europe PMC and Crossref. 0 switches it off.
FIND_SOURCES = whole_number("WRITINGLAB_FIND_SOURCES", 1, 0, 1) == 1
# A free OpenAlex key allows about ten times as many searches a day. Never commit it.
OPENALEX_KEY = os.environ.get("WRITINGLAB_OPENALEX_KEY", "").strip()
LLAMA_URL = os.environ.get("WRITINGLAB_LLAMA_URL", "http://127.0.0.1:8081")
SECURE_COOKIE = os.environ.get("WRITINGLAB_SECURE_COOKIE", "0") == "1"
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
