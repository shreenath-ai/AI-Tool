"""Download one official CPU runtime and one official quantised model into the project.
No credentials, paid services or global installations. Network hashes are recorded.

On Windows this also downloads the llama.cpp CPU release. Elsewhere only the model is
downloaded; deploy/linux/install.sh builds llama.cpp from a pinned tag and sets
WRITINGLAB_RUNTIME_VERSION.

    python scripts/setup_models.py grammar

downloads the grammar checker instead: LanguageTool (LGPL-2.1) into models/languagetool, checked
against a pinned size and SHA-256, and on Windows a Java 21 runtime (Eclipse Temurin, GPL-2.0 with
Classpath Exception) checked against the publisher's SHA-256. On Linux, Java comes from the system
package (deploy/linux/install.sh installs openjdk-21-jre-headless).

    python scripts/setup_models.py sources

downloads the small model the similarity checker needs to look for papers, checked against pinned SHA-256 values.
"""
import hashlib
import json
import os
import shutil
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

# LanguageTool 6.6 (27 March 2025) is the last release published as a zip; later versions are daily snapshots.
# The publisher gives no checksum, so the SHA-256 was recorded at the first download (22 December 2026)
# and every later download must match it.
LANGUAGETOOL = {"version": "6.6", "url": "https://languagetool.org/download/LanguageTool-6.6.zip", "size": 251998221,
                "sha256": "53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631"}
JAVA_WINDOWS = {"version": "21.0.13.1+2", "size": 49108427,
                "url": "https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_x64_windows_hotspot_21.0.13.1_2.zip",
                "sha256": "e15ee1e54a5a3b38027a09cedfa87bc3348d7dd3ce50866dd3d9671d7fffc6c1"}

def unpack(archive_path, target):
    """Unzip into an empty folder, refusing any path that would land outside it."""
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            if not (target / info.filename).resolve().is_relative_to(target.resolve()):
                raise RuntimeError("Unsafe archive path")
        archive.extractall(target)
    entries = list(target.iterdir())
    return entries[0] if len(entries) == 1 and entries[0].is_dir() else target

def fetch_checked(item, path):
    actual = download(item["url"], path, item["sha256"])
    if path.stat().st_size != item["size"] or actual != item["sha256"]:
        path.unlink()
        raise RuntimeError(f"{path.name} does not match the pinned size and SHA-256; it was deleted.")
    return actual

def grammar(models):
    folder = models / "languagetool"
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "manifest.json").exists():
        installed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if installed.get("sha256") == LANGUAGETOOL["sha256"] and (models / installed["server_jar"]).exists() \
                and (sys.platform != "win32" or installed.get("java_sha256") == JAVA_WINDOWS["sha256"]):
            print("Grammar checker already installed:", folder, flush=True)
            return
    archive = folder / f"LanguageTool-{LANGUAGETOOL['version']}.zip"
    print("Downloading LanguageTool", LANGUAGETOOL["version"], "(252 MB) from languagetool.org", flush=True)
    fetch_checked(LANGUAGETOOL, archive)
    server = unpack(archive, folder / "server")
    if not (server / "languagetool-server.jar").exists():
        raise RuntimeError("languagetool-server.jar is missing from the archive")
    manifest = {"checker": "LanguageTool", "version": LANGUAGETOOL["version"], "licence": "LGPL-2.1-or-later",
                "source": LANGUAGETOOL["url"], "sha256": LANGUAGETOOL["sha256"],
                "server_jar": str((server / "languagetool-server.jar").relative_to(models)).replace("\\", "/")}
    if sys.platform == "win32":
        java_zip = folder / "OpenJDK21U-jre_x64_windows.zip"
        print("Downloading Java runtime (Eclipse Temurin", JAVA_WINDOWS["version"] + ", 49 MB) from GitHub", flush=True)
        fetch_checked(JAVA_WINDOWS, java_zip)
        java = unpack(java_zip, folder / "jre")
        manifest |= {"java": str((java / "bin" / "java.exe").relative_to(models)).replace("\\", "/"),
                     "java_version": JAVA_WINDOWS["version"], "java_licence": "GPL-2.0-with-classpath-exception",
                     "java_sha256": JAVA_WINDOWS["sha256"]}
        java_zip.unlink()
    archive.unlink()  # the unpacked copy is kept; the zip is 252 MB
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Grammar checker ready in", folder, flush=True)

# The small model that compares the meaning of sentences when the similarity checker looks for papers (writinglab/meaning.py).
MEANING = "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/c9745ed1d9f207416be6d2e6f8de32d1f16199bf/"
MEANING_FILES = {"model.safetensors": "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db",
                 "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"}

def sources(models):
    folder = models / "sentence-meaning"
    folder.mkdir(parents=True, exist_ok=True)
    print("Downloading all-MiniLM-L6-v2 (Apache-2.0, 91 MB) from huggingface.co", flush=True)
    for name, expected in MEANING_FILES.items():
        if download(MEANING + name, folder / name, expected) != expected:
            raise RuntimeError(f"{name} does not match the pinned SHA-256. Delete {folder} and try again.")
    print("Model for finding papers ready in", folder, flush=True)

def main():
    if sys.argv[1:] == ["sources"]:
        return sources(Path(os.environ.get("WRITINGLAB_MODELS", str(ROOT / "models"))))
    if sys.argv[1:] == ["grammar"]:
        return grammar(Path(os.environ.get("WRITINGLAB_MODELS", str(ROOT / "models"))))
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
