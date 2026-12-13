"""Download one official CPU runtime and one official quantised model into the project.
No credentials, paid services or global installations. Network hashes are recorded.

On Windows this also downloads the llama.cpp CPU release. Elsewhere only the model is
downloaded; deploy/linux/install.sh builds llama.cpp from a pinned tag and sets
WRITINGLAB_RUNTIME_VERSION.
"""
import hashlib
import json
import os
import sys
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "WritingLab-research-beta/0.1"})
    return urllib.request.urlopen(req, timeout=90)

def download(url, path, expected=None):
    if path.exists():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    partial = path.with_suffix(path.suffix + ".part")
    digest = hashlib.sha256()
    with get(url) as response, partial.open("wb") as handle:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            handle.write(chunk)
    actual = digest.hexdigest()
    if expected and actual != expected:
        partial.unlink()
        raise RuntimeError("Download SHA-256 does not match publisher metadata")
    partial.replace(path)
    return actual

def windows_runtime(tools):
    tools.mkdir(exist_ok=True)
    releases = json.load(get("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=5"))
    release = next(r for r in releases if any(a["name"].endswith("bin-win-cpu-x64.zip") for a in r["assets"]))
    asset = next(a for a in release["assets"] if a["name"].endswith("bin-win-cpu-x64.zip"))
    expected = (asset.get("digest") or "").removeprefix("sha256:") or None
    archive_path = tools / asset["name"]
    print("Downloading official llama.cpp CPU release", release["tag_name"], flush=True)
    runtime_sha = download(asset["browser_download_url"], archive_path, expected)
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            dest = (tools / info.filename).resolve()
            if not dest.is_relative_to(tools.resolve()):
                raise RuntimeError("Unsafe archive path")
        archive.extractall(tools)
    return release["tag_name"], runtime_sha, bool(expected)

def main():
    models = Path(os.environ.get("WRITINGLAB_MODELS", str(ROOT / "models")))
    models.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        runtime_version, runtime_sha, verified = windows_runtime(ROOT / "tools")
    else:
        runtime_version, runtime_sha, verified = os.environ.get("WRITINGLAB_RUNTIME_VERSION", "built locally"), None, False
    repo = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"
    metadata = json.load(get(f"https://huggingface.co/api/models/{repo}?blobs=true"))
    revision = metadata["sha"]
    filename = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    blob = next(b for b in metadata["siblings"] if b["rfilename"] == filename)
    model_path = models / filename
    print("Downloading official quantised rewriting model", filename, flush=True)
    model_sha = download(f"https://huggingface.co/{repo}/resolve/{revision}/{filename}", model_path, blob.get("lfs", {}).get("sha256"))
    for name in ("LICENSE", "README.md"):
        download(f"https://huggingface.co/{repo}/resolve/{revision}/{name}", models / ("Qwen-" + name))
    manifest = {"repository": repo, "revision": revision, "file": filename, "sha256": model_sha,
                "licence": "Apache-2.0", "runtime_version": runtime_version, "runtime_sha256": runtime_sha,
                "runtime_publisher_digest_verified": verified, "status": "downloaded_not_validated"}
    (models / "rewriter.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Model downloaded; quality and latency still need measurement.", flush=True)

if __name__ == "__main__":
    main()
