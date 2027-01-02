import json
import secrets
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from . import __version__
from . import config
from . import db
from . import flow
from . import grammar
from .config import ROOT, DATA, MODELS, MAX_BYTES, MAX_ACCOUNTS, SECURE_COOKIE, ALLOWED_HOSTS, check_deployment
from .text import sha, tokens
from .sources import query_candidates

passwords = PasswordHasher()
SIGNUPS_PER_DAY = config.SIGNUPS_PER_DAY

@asynccontextmanager
async def lifespan(app):
    check_deployment()
    grammar.check_url()
    db.init()
    yield

app = FastAPI(title="Submitoo", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        length = request.headers.get('content-length')
        if (length is None and request.headers.get('content-type')) or 'transfer-encoding' in request.headers:
            return JSONResponse({'detail': 'LENGTH_REQUIRED: Chunked request uploads are unsupported.'}, status_code=411)
        try:
            if not 0 <= int(length or 0) <= MAX_BYTES + 65536:
                return JSONResponse({'detail': 'REQUEST_TOO_LARGE: Maximum request is 10 MB plus form headers.'}, status_code=413)
        except ValueError:
            return JSONResponse({'detail': 'INVALID_CONTENT_LENGTH'}, status_code=400)
        origin = request.headers.get("origin", "")
        # An explicit same-origin header also protects login/setup against cross-site requests.
        try:
            same = urlsplit(origin).netloc == request.headers.get("host") and urlsplit(origin).scheme == request.url.scheme
        except ValueError:
            same = False
        if not same:
            return JSONResponse({"detail": "ORIGIN_DENIED: Same-origin request required."}, status_code=403)
    try:
        response = await call_next(request)
    except Exception:
        # Never log document bodies or exception representations.
        return JSONResponse({"detail": "INTERNAL_ERROR: Request failed; existing documents are retained."}, status_code=500)
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response

@app.exception_handler(ValueError)
async def value_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)

def user(request, mutation=False):
    token = request.cookies.get("wl_session", "")
    with db.connection() as con:
        row = con.execute("SELECT u.*, s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?", (sha(token), time.time())).fetchone()
    if not row:
        raise HTTPException(401, "AUTH_REQUIRED: Sign in to continue.")
    if mutation and not secrets.compare_digest(request.headers.get("x-csrf-token", ""), row["csrf"]):
        raise HTTPException(403, "CSRF_DENIED: Refresh and retry.")
    return dict(row)

def owned_version(con, owner, identifier, reviewed=False):
    row = con.execute("SELECT v.*,d.owner,d.title FROM versions v JOIN documents d ON d.id=v.document WHERE v.id=? AND d.owner=?", (identifier, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Document version not found.")
    if reviewed and not row["reviewed"]:
        raise HTTPException(409, "EXTRACTION_REVIEW_REQUIRED: Confirm the extracted text first.")
    return dict(row)

class Login(BaseModel):
    name: str = Field(min_length=2, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=12, max_length=128)

def version_words(version):
    """Words a check on this version counts against the daily limit."""
    return len(tokens(db.extraction(version)["text"]))

class ExtractionConfirmation(BaseModel):
    reviewed: bool
    english: bool

def session_response(account):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with db.connection() as con:
        con.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
        con.execute("INSERT INTO sessions VALUES(?,?,?,?)", (sha(token), account, csrf, time.time() + 8 * 3600))
        con.execute("UPDATE users SET seen=? WHERE id=?", (time.time(), account))
    response = JSONResponse({"ok": True, "csrf": csrf})
    response.set_cookie("wl_session", token, httponly=True, secure=SECURE_COOKIE, samesite="strict", max_age=8 * 3600)
    return response

def signed_in(request):
    try:
        return user(request)
    except HTTPException:
        return None

@app.get("/")
def index(request: Request):
    """The app for someone signed in, the landing page for everyone else."""
    return FileResponse(ROOT / "static" / ("index.html" if signed_in(request) else "landing.html"))

@app.get("/sign-in")
def sign_in_page(request: Request):
    return RedirectResponse("/", 303) if signed_in(request) else FileResponse(ROOT / "static" / "sign-in.html")

@app.get("/health")
def health():
    return {"status": "ok", "version": __version__, "mode": "local_research_beta"}

@app.get("/api/me")
def me(request: Request):
    with db.connection() as con:
        count = con.execute("SELECT count(*) FROM users").fetchone()[0]
    try:
        account = user(request)
    except HTTPException:
        return {"authenticated": False, "setup_required": count == 0}
    with db.connection() as con:
        words_left = db.words_left(con, account["id"])
        profile = flow.profile(con, account["id"])
    detector = MODELS / "detector" / "manifest.json"
    return {"authenticated": True, "name": account["name"], "csrf": account["csrf"], "admin": bool(account["admin"]),
            "profile": profile, "daily_words": config.DAILY_WORDS or None, "words_left": words_left,
            "detector": db.read_json(detector) if detector.exists() else None,
            "rewriter": db.read_json(MODELS / "rewriter.json") if (MODELS / "rewriter.json").exists() else None,
            "grammar": {"checker": "LanguageTool (local)", "variants": grammar.VARIANTS, "version": grammar.GRAMMAR_VERSION,
                        "disabled_rules": grammar.DISABLED_RULES | grammar.DISABLED_RULE_FAMILIES, "disabled_categories": grammar.DISABLED_CATEGORIES},
            "web_search_configured": bool(__import__("os").environ.get("TAVILY_API_KEY"))}

@app.post("/api/setup")
def setup(body: Login, request: Request):
    if not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(403, "Initial setup is local only.")
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT count(*) FROM users").fetchone()[0]:
            raise HTTPException(409, "Setup already completed.")
        account = db.identifier()
        con.execute("INSERT INTO users(id,name,password,created,admin) VALUES(?,?,?,?,1)", (account, body.name, passwords.hash(body.password), time.time()))
    return session_response(account)

@app.post("/api/login")
def login(body: Login, request: Request):
    address = sha(request.client.host if request.client else "unknown")
    with db.connection() as con:
        con.execute("DELETE FROM login_attempts WHERE created<?", (time.time() - 900,))
        if con.execute("SELECT count(*) FROM login_attempts WHERE ip=?", (address,)).fetchone()[0] >= 10:
            raise HTTPException(429, "LOGIN_LIMIT: Retry in 15 minutes.")
        con.execute("INSERT INTO login_attempts VALUES(?,?)", (address, time.time()))
        row = con.execute("SELECT * FROM users WHERE name=?", (body.name,)).fetchone()
    try:
        if not row:
            passwords.verify("$argon2id$v=19$m=65536,t=3,p=4$ZG9ub3R1c2V0aGlzc2FsdA$M8M8HjxfnpfGpIp6jC+FOZLcBG1MDrBgyPtuPzNIGmY", body.password)
            raise VerificationError("Unknown account")
        passwords.verify(row["password"], body.password)
    except VerificationError:
        raise HTTPException(401, "Invalid name or password.")
    with db.connection() as con:
        con.execute("DELETE FROM login_attempts WHERE ip=?", (address,))
    return session_response(row["id"])

@app.post("/api/register")
def register(body: Login, request: Request):
    """Open sign-up: anyone can make an account while there is room. A few accounts per address per day stops one visitor filling it."""
    address = sha(request.client.host if request.client else "unknown")
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM signups WHERE created<?", (time.time() - 86400,))
        if con.execute("SELECT count(*) FROM users").fetchone()[0] >= MAX_ACCOUNTS:
            raise HTTPException(403, "SIGNUP_FULL: Submitoo has no room for new accounts right now. Please try again later.")
        if con.execute("SELECT count(*) FROM signups WHERE ip=?", (address,)).fetchone()[0] >= SIGNUPS_PER_DAY:
            raise HTTPException(429, "SIGNUP_LIMIT: Too many new accounts from this connection today. Please try again tomorrow.")
        if con.execute("SELECT 1 FROM users WHERE name=?", (body.name,)).fetchone():
            raise HTTPException(409, "Name already taken.")
        account = db.identifier()
        con.execute("INSERT INTO users(id,name,password,created,admin) VALUES(?,?,?,?,0)", (account, body.name, passwords.hash(body.password), time.time()))
        con.execute("INSERT INTO signups VALUES(?,?)", (address, time.time()))
    return session_response(account)

@app.post("/api/logout")
def logout(request: Request):
    user(request, True)
    with db.connection() as con:
        con.execute("DELETE FROM sessions WHERE token=?", (sha(request.cookies.get("wl_session", "")),))
    response = JSONResponse({"ok": True})
    response.delete_cookie("wl_session")
    return response

@app.get("/api/documents")
def documents(request: Request):
    account = user(request)
    with db.connection() as con:
        docs = [dict(r) for r in con.execute("SELECT * FROM documents WHERE owner=? AND source_for IS NULL ORDER BY created DESC", (account["id"],))]
        for doc in docs:
            doc["next"], doc["delete_on"] = flow.next_step(con, doc["id"]), doc["created"] + config.RETENTION_DAYS * 86400
            doc["versions"] = [dict(r) for r in con.execute("SELECT * FROM versions WHERE document=? ORDER BY created DESC", (doc["id"],))]
    return docs

@app.post("/api/documents", status_code=202)
async def upload(request: Request, file: UploadFile = File(...), title: str = Form(""), source_for: str = Form("")):
    account = user(request, True)
    data = await file.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, "FILE_LIMIT: Upload a non-empty file under 10 MB.")
    filename = Path((file.filename or "document.txt").replace("\\", "/")).name[:160]
    if Path(filename).suffix.lower() not in (".txt", ".docx", ".pdf"):
        raise HTTPException(415, "Use TXT, DOCX or text-based PDF.")
    doc, version = db.identifier(), db.identifier()
    folder = db.version_path(version)
    try:
        with db.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT count(*) FROM documents WHERE owner=?", (account["id"],)).fetchone()[0] >= 30:
                raise HTTPException(409, "STORAGE_LIMIT: Delete a document before uploading more.")
            if source_for:
                flow.owned(con, account["id"], source_for)
            con.execute("INSERT INTO documents(id,owner,title,created,source_for) VALUES(?,?,?,?,?)", (doc, account["id"], (title or filename)[:160], time.time(), source_for or None))
            con.execute("INSERT INTO versions VALUES(?,?,?,?,?,?,0)", (version, doc, None, filename, sha(data), time.time()))
            job = db.new_job(con, account["id"], version, "extract", {})
            if source_for:
                flow.add_source(con, source_for, {"id": version, "document": doc, "name": filename})
            folder.mkdir(parents=True)
            (folder / "source").write_bytes(data)
            db.audit(con, account["id"], "upload", doc)
    except Exception:
        if folder.exists():
            shutil.rmtree(folder)
        raise
    return {"document_id": doc, "version_id": version, "job_id": job}

@app.get("/api/versions/{version}")
def version_detail(version: str, request: Request):
    account = user(request)
    with db.connection() as con:
        row = owned_version(con, account["id"], version)
    path = db.version_path(version) / "extraction.json"
    return row | {"extraction": db.read_json(path) if path.exists() else None}

@app.post("/api/versions/{version}/confirm")
def confirm(version: str, body: ExtractionConfirmation, request: Request):
    account = user(request, True)
    if not body.reviewed or not body.english:
        raise HTTPException(422, 'Confirm extraction review and English-language content. Language is user-declared, not automatically verified.')
    with db.connection() as con:
        owned_version(con, account["id"], version)
        if not (db.version_path(version) / "extraction.json").exists():
            raise HTTPException(409, "Extraction is not ready.")
        con.execute("UPDATE versions SET reviewed=1 WHERE id=?", (version,))
        db.audit(con, account["id"], "confirm_extraction", version)
    return {"ok": True}

class Analysis(BaseModel):
    version_id: str
    detector: bool = True
    similarity: bool = True
    reference_ids: list[str] = Field(default_factory=list, max_length=10)
    urls: list[str] = Field(default_factory=list, max_length=5)
    search_queries: list[str] = Field(default_factory=list, max_length=8)
    search_consent: bool = False

@app.get("/api/versions/{version}/search-preview")
def preview(version: str, request: Request):
    account = user(request)
    with db.connection() as con:
        owned_version(con, account["id"], version, True)
    return {"queries": query_candidates(db.extraction(version)["text"]),
            "notice": "These exact excerpts leave this computer if you approve web discovery. Review for personal or confidential content."}

@app.get("/api/versions/{version}/passages")
def revision_passages(version: str, request: Request):
    account = user(request)
    from .text import passages
    with db.connection() as con:
        owned_version(con, account["id"], version, True)
    ex = db.extraction(version)
    result = []
    for block in ex["blocks"]:
        if block["kind"] != "prose":
            continue
        for span in passages(ex["text"][block["start"]:block["end"]], target=200, minimum=10):
            start, end = block["start"] + span["start"], block["start"] + span["end"]
            result.append({"start": start, "end": end, "words": span["words"], "location": block["location"], "text": ex["text"][start:end]})
    return result

@app.post("/api/analyses", status_code=202)
def analyse(body: Analysis, request: Request):
    account = user(request, True)
    if not body.detector and not body.similarity:
        raise HTTPException(422, "Choose at least one analysis.")
    if body.search_queries and not body.search_consent:
        raise HTTPException(422, "SEARCH_CONSENT_REQUIRED: Review and approve outgoing excerpts.")
    if any(len(q) > 500 for q in body.search_queries) or any(len(u) > 2000 for u in body.urls):
        raise HTTPException(422, "Query or URL exceeds the beta limit.")
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        owned_version(con, account["id"], body.version_id, True)
        for ref in body.reference_ids:
            if ref == body.version_id:
                raise HTTPException(422, "Choose a separate reference version.")
            owned_version(con, account["id"], ref, True)
        job = db.new_job(con, account["id"], body.version_id, "analyse", body.model_dump(exclude={"version_id"}), request.headers.get('idempotency-key'),
                         version_words(body.version_id))
    return {"job_id": job}

class Revision(BaseModel):
    version_id: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    protected: list[str] = Field(default_factory=list, max_length=30)

@app.post("/api/revisions", status_code=202)
def revise(body: Revision, request: Request):
    account = user(request, True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        owned_version(con, account["id"], body.version_id, True)
        ex = db.extraction(body.version_id)
        if not 0 <= body.start < body.end <= len(ex["text"]):
            raise HTTPException(422, "Invalid passage offsets.")
        if not any(b["kind"] == "prose" and b["start"] <= body.start < body.end <= b["end"] for b in ex["blocks"]):
            raise HTTPException(422, "Select prose within one extraction block.")
        count = len(tokens(ex["text"][body.start:body.end]))
        if not 10 <= count <= 500:
            raise HTTPException(422, "Select 10–500 words.")
        if any(not x.strip() or x not in ex["text"][body.start:body.end] for x in body.protected):
            raise HTTPException(422, "Each protected phrase must appear exactly in your selection.")
        if any(len(x) > 500 for x in body.protected):
            raise HTTPException(422, "Protected item exceeds the limit.")
        job = db.new_job(con, account["id"], body.version_id, "rewrite", body.model_dump(exclude={"version_id"}), request.headers.get('idempotency-key'), count)
    return {"job_id": job}

class Acceptance(BaseModel):
    reviewed: bool
    acknowledge_changes: bool = False

@app.post("/api/revisions/{job_id}/accept", status_code=201)
def accept(job_id: str, body: Acceptance, request: Request):
    account = user(request, True)
    if not body.reviewed:
        raise HTTPException(422, "Review the entire candidate before accepting.")
    from .extract import extract
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM jobs WHERE id=? AND owner=? AND kind='rewrite' AND state='succeeded'", (job_id, account["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Completed revision not found.")
        result = json.loads(row["result"])
        if result.get("accepted_version"):
            return {"version_id": result["accepted_version"]}
        if any(c["category"] == "protected_text" for c in result["preservation"]["changes"]):
            raise HTTPException(422, "PROTECTED_TEXT: Candidate changed a protected phrase. Original retained.")
        if result["preservation"]["changes"] and not body.acknowledge_changes:
            raise HTTPException(422, "PRESERVATION_REVIEW: Acknowledge every listed change before accepting.")
        parent = owned_version(con, account["id"], row["version"], True)
        config = json.loads(row["config"])
        original = db.extraction(row["version"])["text"]
        text = original[:config["start"]] + result["revised"] + original[config["end"]:]
        ex = extract(text.encode(), "revision.txt")
        version = db.identifier()
        folder = db.version_path(version)
        folder.mkdir(parents=True)
        (folder / "source").write_text(text, encoding="utf-8")
        db.write_json(folder / "extraction.json", ex)
        con.execute("INSERT INTO versions VALUES(?,?,?,?,?,?,0)", (version, parent["document"], row["version"], "revision.txt", sha(text), time.time()))
        result["accepted_version"] = version
        con.execute("UPDATE jobs SET result=? WHERE id=?", (json.dumps(result), job_id))
        db.audit(con, account["id"], "accept_revision", version)
    return {"version_id": version}

class GrammarCheck(BaseModel):
    version_id: str
    language: str = "en-GB"

@app.post("/api/grammar", status_code=202)
def grammar_check(body: GrammarCheck, request: Request):
    account = user(request, True)
    if body.language not in grammar.VARIANTS:
        raise HTTPException(422, "GRAMMAR_LANGUAGE: Choose British, American, Canadian or Australian English.")
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        owned_version(con, account["id"], body.version_id, True)
        job = db.new_job(con, account["id"], body.version_id, "grammar", {"language": body.language}, request.headers.get('idempotency-key'),
                         version_words(body.version_id))
    return {"job_id": job}

class GrammarAcceptance(BaseModel):
    reviewed: bool
    fixes: dict[str, str] = Field(max_length=grammar.MAX_ISSUES)

@app.post("/api/grammar/{job_id}/accept", status_code=201)
def grammar_accept(job_id: str, body: GrammarAcceptance, request: Request):
    """Save only the fixes the student chose, as a new version. The checked version is never changed."""
    account = user(request, True)
    if not body.reviewed:
        raise HTTPException(422, "Check each chosen fix in context before saving.")
    if not body.fixes:
        raise HTTPException(422, "GRAMMAR_NO_FIXES: Accept at least one suggestion, or keep your text as it is.")
    from .extract import extract
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM jobs WHERE id=? AND owner=? AND kind='grammar' AND state='succeeded'", (job_id, account["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Completed grammar check not found.")
        result = json.loads(row["result"])
        if result.get("accepted_version"):
            if result.get("accepted_fixes") != body.fixes:
                raise HTTPException(409, "GRAMMAR_ALREADY_SAVED: Fixes from this check were already saved. Run a new check on the new version.")
            return {"version_id": result["accepted_version"]}
        parent = owned_version(con, account["id"], row["version"], True)
        original = db.extraction(row["version"])
        if original["text_sha256"] != result["document_sha256"]:
            raise HTTPException(409, "GRAMMAR_FIX_STALE: The text changed since the check. Run the check again.")
        text = grammar.apply(original["text"], result["issues"], body.fixes)
        ex = extract(text.encode(), "grammar.txt")
        version = db.identifier()
        folder = db.version_path(version)
        folder.mkdir(parents=True)
        (folder / "source").write_text(text, encoding="utf-8")
        db.write_json(folder / "extraction.json", ex)
        con.execute("INSERT INTO versions VALUES(?,?,?,?,?,?,0)", (version, parent["document"], row["version"], "grammar.txt", sha(text), time.time()))
        result["accepted_version"], result["accepted_fixes"] = version, body.fixes
        con.execute("UPDATE jobs SET result=? WHERE id=?", (json.dumps(result), job_id))
        db.audit(con, account["id"], "accept_grammar", version)
    return {"version_id": version, "fixes": len(body.fixes)}

def queue_place(con, job):
    """Tell a waiting student how many jobs run before theirs and roughly how long that takes.
    Only counts are shown, nothing about other students' jobs."""
    if job["state"] != "queued":
        return job
    ahead, minutes = db.queue_position(con, job)
    job["jobs_ahead"], job["expected_wait_minutes"] = ahead, minutes
    if ahead:
        jobs_text = f"{ahead} job ahead of yours" if ahead == 1 else f"{ahead} jobs ahead of yours"
        wait_text = "about 1 minute" if minutes <= 1 else f"about {minutes} minutes"
        job["stage"] = f"Waiting: the server is busy, {jobs_text} ({wait_text})"
    else:
        job["stage"] = "Starting soon"
    return job

@app.get("/api/jobs")
def jobs(request: Request):
    account = user(request)
    with db.connection() as con:
        return [queue_place(con, dict(r)) for r in con.execute("SELECT id,version,kind,state,stage,created,attempts,error FROM jobs WHERE owner=? ORDER BY created DESC LIMIT 50", (account["id"],))]

@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str, request: Request):
    account = user(request)
    with db.connection() as con:
        row = con.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job_id, account["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Job not found.")
        out = queue_place(con, dict(row))
    out["result"] = json.loads(out["result"]) if out["result"] else None
    out["config"] = json.loads(out["config"])
    return out

@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str, request: Request):
    account = user(request, True)
    with db.connection() as con:
        row = con.execute("SELECT state FROM jobs WHERE id=? AND owner=?", (job_id, account["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Job not found.")
        con.execute("UPDATE jobs SET cancel=1,state=CASE WHEN state='queued' THEN 'cancelled' ELSE state END WHERE id=? AND state IN ('queued','running')", (job_id,))
    return {"ok": True}

@app.get("/api/versions/{version}/export")
def export(version: str, request: Request):
    account = user(request)
    with db.connection() as con:
        owned_version(con, account["id"], version)
    return Response(db.extraction(version)["text"], media_type="text/plain", headers={"Content-Disposition": 'attachment; filename="submitoo-version.txt"'})

@app.get("/api/jobs/{job_id}/export")
def export_run(job_id: str, request: Request):
    row = job_detail(job_id, request)
    row.pop("owner", None)
    return Response(json.dumps(row, indent=2, ensure_ascii=False), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="submitoo-run.json"'})

class Profile(BaseModel):
    name: str = Field(default="", max_length=40)
    level: str = Field(default="", max_length=20)
    style: str = "APA"
    spelling: str = "en-GB"
    protected: list[str] = Field(default_factory=list, max_length=30)

@app.put("/api/profile")
def save_profile(body: Profile, request: Request):
    account = user(request, True)
    with db.connection() as con:
        return flow.save_profile(con, account["id"], body.model_dump())

@app.get("/api/flow/{doc}")
def flow_state(doc: str, request: Request):
    account = user(request)
    with db.connection() as con:
        out = flow.state(con, account["id"], doc)
        for step in out["steps"].values():
            if step.get("queue"):
                step["stage"] = queue_place(con, step.pop("queue"))["stage"]
    return out

class Link(BaseModel):
    url: str = Field(min_length=8, max_length=2000, pattern=r"^https?://")

@app.post("/api/flow/{doc}/links", status_code=201)
def flow_link(doc: str, body: Link, request: Request):
    account = user(request, True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        flow.owned(con, account["id"], doc)
        flow.add_source(con, doc, {"id": sha(body.url)[:16], "url": body.url, "name": urlsplit(body.url).hostname or body.url})
    return {"ok": True}

@app.delete("/api/flow/{doc}/sources/{source}")
def flow_remove_source(doc: str, source: str, request: Request):
    account = user(request, True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        flow.owned(con, account["id"], doc)
        flow.remove_source(con, doc, source)
    return {"ok": True}

class SourceDetails(BaseModel):
    source: str = Field(max_length=40)
    author: str = Field(default="", max_length=2000)
    year: str = Field(default="", pattern=r"^((1[5-9]|20)\d\d[a-z]?|n\.d\.)?$")
    title: str = Field(min_length=1, max_length=300, pattern=r"\S")
    page: str = Field(default="", max_length=20)
    place: int | None = Field(default=None, ge=0)

@app.post("/api/flow/{doc}/details")
def flow_details(doc: str, body: SourceDetails, request: Request):
    account = user(request, True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        flow.owned(con, account["id"], doc)
        flow.set_details(con, doc, body.source, body.model_dump(exclude={"source", "place"}), body.place)
    return {"ok": True}

class StartOptions(BaseModel):
    find: bool = True  # similarity checker: also look for papers for sentences without a source

@app.post("/api/flow/{doc}/{step}/start", status_code=202)
def flow_start(doc: str, step: str, request: Request, body: StartOptions | None = None):
    account = user(request, True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        return {"job_id": flow.start(con, account["id"], doc, step, body.find if body else True)}

class Choices(BaseModel):
    reviewed: bool = False
    version_id: str
    choices: dict[str, dict] = Field(default_factory=dict, max_length=2000)

@app.post("/api/flow/{doc}/{step}/save")
def flow_save(doc: str, step: str, body: Choices, request: Request):
    """Save the changes the student chose in one step as one new version."""
    account = user(request, True)
    return flow.save(account["id"], doc, step, body.version_id, body.choices, body.reviewed)

@app.get("/api/documents/{doc}/word")
def download_word(doc: str, request: Request):
    account = user(request)
    with db.connection() as con:
        name, data = flow.word_file(con, account["id"], doc)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f"attachment; filename=\"submitoo.docx\"; filename*=UTF-8''{quote(name)}"})

@app.delete("/api/documents/{doc_id}")
def delete(doc_id: str, request: Request):
    account = user(request, True)
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        if not con.execute("SELECT 1 FROM documents WHERE id=? AND owner=?", (doc_id, account["id"])).fetchone():
            raise HTTPException(404, "Document not found.")
        db.delete_document(con, doc_id)
    return {"ok": True}
