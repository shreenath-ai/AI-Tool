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

def prepare():
    for path in (DATA, DATA / "files", MODELS):
        path.mkdir(parents=True, exist_ok=True)
