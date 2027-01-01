"""Run untrusted-input work (file parsing, web fetching) in a separate, limited process.

The child gets only its input on stdin: no database, no data directory, no inherited environment (so no
search key), an empty working directory, and no child processes on Windows. Before it reads any input it
limits its own memory and CPU time (rlimits on Linux, a job object on Windows). The parent enforces a
wall-clock deadline and kills the child when it is exceeded.

This narrows what a parser bug or a hostile file can reach. It is not a kernel sandbox: on the hosted
server it should be combined with a separate low-privilege service account (see README).
"""
import base64
import json
import os
import subprocess
import sys
import tempfile

from .config import ROOT

LIMITS = {
    # memory in MB, CPU seconds, wall-clock seconds
    "extract": dict(memory=768, cpu=35, wall=40, network=False),  # The worker stops extract jobs at 45 s.
    "fetch": dict(memory=256, cpu=20, wall=25, network=True),
}
MAX_OUTPUT = 32 * 1024 * 1024


class IsolationError(ValueError):
    """A limit was hit or the child failed; the message is safe to show."""


def run(task, payload, limits=None):
    limits = dict(LIMITS[task] if task in LIMITS else LIMITS["extract"], **(limits or {}))
    request = json.dumps({"task": task, "payload": payload, "limits": limits}).encode()
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from writinglab.isolation import child; child()")
    with tempfile.TemporaryDirectory(prefix="wl-isolated-") as empty:
        try:
            done = subprocess.run([sys.executable, "-E", "-s", "-B", "-c", code, str(ROOT)], input=request,
                                  capture_output=True, timeout=limits["wall"], cwd=empty, env=env)
        except subprocess.TimeoutExpired:
            raise IsolationError(f"{prefix(task)}_TIMEOUT: Processing took longer than {limits['wall']} seconds.")
    if len(done.stdout) > MAX_OUTPUT:
        raise IsolationError(f"{prefix(task)}_LIMIT: Result is too large.")
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        # Killed by the OS (memory or CPU limit) before it could answer.
        raise IsolationError(f"{prefix(task)}_LIMIT: Processing exceeded its memory or time limit.") from None
    if not reply.get("ok"):
        raise IsolationError(reply.get("error") or f"{prefix(task)}_FAILED: Processing failed.")
    return reply["result"]


def prefix(task):
    return {"extract": "PARSER", "edit": "WORD_EDIT", "fetch": "SOURCE"}.get(task, "ISOLATED")


def extract(data, filename):
    return run("extract", {"data": base64.b64encode(data).decode(), "filename": filename})


def fetch(url):
    return run("fetch", {"url": url})


def edit_word(data, changes, inserts):
    """Change a Word file and read it again, both in the limited process. Returns (file, extraction)."""
    done = run("edit", {"data": base64.b64encode(data).decode(), "changes": changes, "inserts": inserts})
    return base64.b64decode(done["data"]), done["extraction"]


# --- child side -----------------------------------------------------------------------------------

def limit_self(memory_mb, cpu_seconds):
    if sys.platform == "win32":
        windows_job(memory_mb, cpu_seconds)
    else:
        import resource
        memory = memory_mb * 1024 * 1024
        for name, value in (("RLIMIT_AS", memory), ("RLIMIT_CPU", cpu_seconds), ("RLIMIT_CORE", 0),
                            ("RLIMIT_FSIZE", 0), ("RLIMIT_NOFILE", 64), ("RLIMIT_NPROC", 1)):
            if hasattr(resource, name):
                kind = getattr(resource, name)
                soft, hard = resource.getrlimit(kind)
                value = value if hard == resource.RLIM_INFINITY else min(value, hard)
                resource.setrlimit(kind, (value, value if name != "RLIMIT_CPU" else value + 1))


def windows_job(memory_mb, cpu_seconds):
    import ctypes
    from ctypes import wintypes

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    info = EXTENDED()
    # Process memory, process CPU time, one active process (no children), kill on close.
    info.BasicLimitInformation.LimitFlags = 0x100 | 0x2 | 0x8 | 0x2000
    info.BasicLimitInformation.PerProcessUserTimeLimit = cpu_seconds * 10_000_000
    info.BasicLimitInformation.ActiveProcessLimit = 1
    info.ProcessMemoryLimit = memory_mb * 1024 * 1024
    if not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) \
            or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        raise OSError(ctypes.get_last_error(), "Could not apply process limits")
    windows_job.handle = job  # Keep the job open for the life of the process.


def block_network():
    import socket

    def refuse(*args, **kwargs):
        raise OSError("Network access is disabled in this process.")

    socket.socket = refuse
    socket.create_connection = refuse
    socket.getaddrinfo = refuse


def child():
    out = sys.stdout.buffer
    request = {}
    try:
        request = json.loads(sys.stdin.buffer.read(64 * 1024 * 1024))
        limits = request["limits"]
        limit_self(limits["memory"], limits["cpu"])
        if not limits["network"]:
            block_network()
        result = TASKS[request["task"]](request["payload"])
        reply = {"ok": True, "result": result}
    except MemoryError:
        reply = {"ok": False, "error": f"{prefix(request.get('task'))}_LIMIT: Processing exceeded its memory limit."}
    except ValueError as exc:  # ContentError and SourceError carry user-safe messages.
        reply = {"ok": False, "error": str(exc)[:500]}
    except Exception:
        reply = {"ok": False, "error": None}
    out.write(json.dumps(reply).encode())
    out.flush()


def _extract(payload):
    from .extract import extract as parse
    return parse(base64.b64decode(payload["data"]), payload["filename"])


def _edit(payload):
    from .extract import extract as parse
    from .word import edit
    data = edit(base64.b64decode(payload["data"]), payload["changes"], payload["inserts"])
    return {"data": base64.b64encode(data).decode(), "extraction": parse(data, "edited.docx")}


def _fetch(payload):
    from .sources import fetch as download
    return download(payload["url"])


def _probe(payload):
    """Harmless self-checks used by the tests: allocate, spin, read the environment, open a socket."""
    action = payload["action"]
    if action == "allocate":
        return len(bytearray(payload["mb"] * 1024 * 1024))
    if action == "spin":
        while True:
            pass
    if action == "sleep":
        import time
        time.sleep(payload["seconds"])
    if action == "environment":
        return {"keys": sorted(os.environ), "cwd_entries": os.listdir("."), "path0": sys.path[0]}
    if action == "connect":
        import socket
        try:
            socket.socket().close()
            socket.getaddrinfo("localhost", 80)
        except OSError:
            return "blocked"
        return "allowed"
    if action == "spawn":
        try:
            return subprocess.run([sys.executable, "-c", "print(1)"], capture_output=True).returncode
        except OSError:
            return "blocked"
    return None


TASKS = {"extract": _extract, "edit": _edit, "fetch": _fetch, "probe": _probe}
