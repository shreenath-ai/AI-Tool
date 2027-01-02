"""One disposable job process. Parent worker enforces a wall-clock deadline."""
import json
import sys
import time
from . import db
from .text import sha

FIND_END = 205  # seconds after the start at which the search for papers begins no new sentence
FETCH_BUDGET = 150  # seconds for all source fetches; the worker kills analysis jobs at 240 s.

def run(job_id):
    with db.connection() as con:
        row = con.execute("SELECT * FROM jobs WHERE id=? AND state='running' AND cancel=0", (job_id,)).fetchone()
        if not row:
            return
        job = dict(row)
        version = con.execute("SELECT * FROM versions WHERE id=?", (job["version"],)).fetchone()
    cfg = json.loads(job["config"])
    partial, began = False, time.monotonic()
    def progress(text):
        with db.connection() as con:
            con.execute("UPDATE jobs SET stage=? WHERE id=? AND state='running'", (text, job_id))
    try:
        if job["kind"] == "extract":
            from .isolation import extract
            data = (db.version_path(job["version"]) / "source").read_bytes()
            # Parse in a separate limited process that cannot reach the database or other files.
            result = extract(data, version["filename"])
        elif job["kind"] == "rewrite":
            from .rewriter import rewrite
            ex = db.extraction(job["version"])
            result = rewrite(ex["text"][cfg["start"]:cfg["end"]], cfg["protected"])
        elif job["kind"] == "humanize":
            from .flow import suggest
            ex = db.extraction(job["version"])
            result = suggest(ex, cfg["protected"], progress, cfg["language"]) | {"document_sha256": ex["text_sha256"]}
        elif job["kind"] == "recheck":
            from .similarity import compare
            # The same sources as before, against the newest text. Nothing is fetched again.
            path = db.version_path(cfg["sources_version"]) / "sources.json"
            result = {"similarity": compare(db.extraction(job["version"])["text"], db.read_json(path) if path.exists() else [])}
        elif job["kind"] == "grammar":
            from .grammar import check
            from .similarity import find_reference_list
            ex = db.extraction(job["version"])
            # Only the extracted plain text goes to the local LanguageTool process on 127.0.0.1.
            references = find_reference_list(ex["text"])
            result = check(ex, cfg["language"], reference_list_start=references["start"] if references else None)
            result |= {"document_sha256": ex["text_sha256"], "version_id": job["version"], "created": time.time()}
        else:
            ex = db.extraction(job["version"])
            result = {"document_sha256": ex["text_sha256"], "version_id": job["version"], "errors": [], "created": time.time()}
            if cfg["detector"]:
                try:
                    from .detector import Detector
                    result["detector"] = Detector().analyse(ex)
                except FileNotFoundError:
                    result["errors"].append("MODEL_UNAVAILABLE: Detector has not been trained.")
                    partial = True
            if cfg["similarity"]:
                from .similarity import compare
                from .sources import search, SourceError
                from .isolation import fetch
                references = []
                for ref in cfg["reference_ids"]:
                    with db.connection() as con:
                        owned = con.execute("SELECT v.id,d.title FROM versions v JOIN documents d ON d.id=v.document WHERE v.id=? AND d.owner=? AND v.reviewed=1", (ref, job["owner"])).fetchone()
                    if owned:
                        source = db.extraction(ref)
                        references.append({"id": ref, "title": owned["title"], "text": source["text"], "kind": "uploaded_reference", "about": source.get("about"), "pages": source.get("pages")})
                    else:
                        result["errors"].append("REFERENCE_UNAVAILABLE: A selected reference was removed.")
                urls = list(cfg["urls"])
                if cfg["search_queries"]:
                    try:
                        found, errors = search(cfg["search_queries"])
                        urls += found
                        result["errors"] += errors
                    except SourceError as exc:
                        result["errors"].append(str(exc))
                attempted = list(dict.fromkeys(urls))[:20]
                started = time.monotonic()
                for index, url in enumerate(attempted):
                    if time.monotonic() - started > FETCH_BUDGET:
                        result["errors"].append(f"SOURCE_BUDGET: {len(attempted) - index} sources were not fetched within the time limit.")
                        attempted = attempted[:index]
                        break
                    try:
                        # Fetched pages are downloaded and parsed in a separate limited process.
                        references.append(fetch(url))
                    except ValueError as exc:
                        result["errors"].append(str(exc))
                mine = len(references)
                if cfg.get("find_sources"):
                    from . import finding
                    result["found"] = finding.find(ex, cfg["private"], progress, budget=min(finding.BUDGET, FIND_END - (time.monotonic() - began)))
                    references += result["found"].pop("references")
                # What a source says about itself is for the citation only, not part of the comparison result.
                result["similarity"] = compare(ex["text"], [{k: v for k, v in r.items() if k not in ("about", "pages")} for r in references])
                if cfg.get("keep_sources"):
                    db.write_json(db.version_path(job["version"]) / "sources.json", references)
                result["similarity"]["discovery"] = {"queries_attempted": len(cfg["search_queries"]), "urls_attempted": len(attempted),
                    "verified_web_sources": sum(bool(r.get("verified_fetch")) for r in references), "complete_web_coverage": False}
                if not mine and not cfg.get("find_sources"):
                    result["similarity"]["state"] = "sources_unavailable"
                    result["similarity"]["coverage"] = None
                    result["similarity"]["match_coverage"] = None
                    result["errors"].append("NO_SOURCES: Add a verified reference or retrieve a source; no coverage score can be assessed.")
                partial = partial or bool(result["errors"])
        with db.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            current = con.execute("SELECT state,cancel FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not current or current["cancel"] or current["state"] != "running":
                return
            if job["kind"] == "extract":
                db.write_json(db.version_path(job["version"]) / "extraction.json", result)
                stored = {k: v for k, v in result.items() if k not in ("text", "blocks")}
            else:
                stored = result
            con.execute("UPDATE jobs SET state=?,stage='Complete',result=?,heartbeat=? WHERE id=?", ("partial" if partial else "succeeded", json.dumps(stored), time.time(), job_id))
    except Exception as exc:
        # Only known validation messages cross the process boundary; no raw parser/provider traces.
        message = str(exc) if isinstance(exc, ValueError) else "PROCESSING_FAILED: No result was saved; retry after checking the input/model."
        with db.connection() as con:
            con.execute("UPDATE jobs SET state='failed',stage='Failed',error=? WHERE id=? AND state='running'", (message[:500], job_id))

if __name__ == "__main__":
    run(sys.argv[1])
