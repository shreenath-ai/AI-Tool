"""One document through the steps: similarity checker, humanizer, grammar checker, AI detector, download.

Each step reads the newest saved version. Suggestions are only shown; the student decides on each one, and save()
writes the chosen changes as one new version. A Word upload stays the same Word file with only those words changed.
"""
import json
import re
import time
from collections import Counter
from pathlib import Path
from fastapi import HTTPException
from . import about, citing, config, db, grammar, meaning
from .extract import build
from .phrases import plain_words, reason, sentences, stock_phrases
from .similarity import NARRATIVE_CITATION, NUMERIC_CITATION, PAREN_CITATION, find_quotations, find_reference_list
from .text import sha, tokens

STEPS = {"sim": "analyse", "hum": "humanize", "gram": "grammar"}
LEVELS = ("", "Year 1", "Year 2", "Year 3", "Year 4", "Master’s", "PhD", "Lecturer")
MAX_SOURCES = 10
MAX_LINKS = 5
MAX_SUGGESTIONS = 60
MODEL_BUDGET = 150  # seconds for the local model in one document; the worker stops the job at 240 s
MLA_CITATION = re.compile(r"\([A-Z][\w'’-]+(?:(?: and| et al\.)(?: [A-Z][\w'’-]+)?)? \d{1,4}(?:[-–]\d{1,4})?\)")


# --- what we keep per account and per document ---------------------------------------------------

def profile(con, owner):
    row = con.execute("SELECT data FROM profiles WHERE owner=?", (owner,)).fetchone()
    return json.loads(row[0]) if row else None


def save_profile(con, owner, data):
    if data["level"] not in LEVELS or data["style"] not in citing.STYLES or data["spelling"] not in grammar.VARIANTS:
        raise HTTPException(422, "Choose one of the listed options.")
    data["name"] = " ".join(data["name"].split())
    data["protected"] = list(dict.fromkeys(" ".join(x.split())[:80] for x in data["protected"] if x.strip()))
    con.execute("INSERT OR REPLACE INTO profiles VALUES(?,?)", (owner, json.dumps(data)))
    return data


def settings(con, owner):
    return profile(con, owner) or {"name": "", "level": "", "style": "APA", "spelling": "en-GB", "protected": []}


def owned(con, owner, doc):
    row = con.execute("SELECT * FROM documents WHERE id=? AND owner=? AND source_for IS NULL", (doc, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Document not found.")
    return dict(row)


def load(con, doc):
    row = con.execute("SELECT data FROM flow WHERE document=?", (doc,)).fetchone()
    return {"sources": [], "details": {}, "steps": {}} | (json.loads(row[0]) if row else {})


def store(con, doc, data):
    con.execute("INSERT OR REPLACE INTO flow VALUES(?,?)", (doc, json.dumps(data)))


def newest(con, doc):
    return dict(con.execute("SELECT * FROM versions WHERE document=? ORDER BY created DESC, rowid DESC LIMIT 1", (doc,)).fetchone())


def add_source(con, doc, source):
    data = load(con, doc)
    if any(s["id"] == source["id"] for s in data["sources"]):
        return
    if len(data["sources"]) >= MAX_SOURCES or source.get("url") and sum("url" in s for s in data["sources"]) >= MAX_LINKS:
        raise HTTPException(409, f"SOURCE_LIMIT: Add up to {MAX_SOURCES} sources, {MAX_LINKS} of them links.")
    data["sources"].append(source | {"added": time.time()})
    unfinished(data, "sim")
    store(con, doc, data)


def remove_source(con, doc, source):
    data = load(con, doc)
    for item in data["sources"]:
        if item["id"] == source and item.get("document"):
            db.delete_document(con, item["document"])
    data["sources"] = [s for s in data["sources"] if s["id"] != source]
    data["details"].pop(source, None)
    unfinished(data, "sim")
    store(con, doc, data)


def unfinished(data, step):
    """New sources make an old comparison out of date; a saved step is opened again by the student."""
    data["steps"].pop(step, None)


def set_details(con, doc, source, details, place=None):
    """Details typed or corrected by the student. With a place, the page number belongs to that passage only."""
    data = load(con, doc)
    if source not in [s["id"] for s in data["sources"]]:
        raise HTTPException(404, "Source not found.")
    details = {k: " ".join(v.split()) for k, v in details.items()}
    details["year"] = details["year"] or "n.d."
    if place is not None:
        pages = data["details"].get(source, {}).get("pages", {})
        details |= {"pages": pages | {str(place): details["page"]}, "page": ""}
    data["details"][source] = details
    store(con, doc, data)


def next_step(con, doc):
    """Where the student left off, for the list of documents."""
    if not con.execute("SELECT 1 FROM versions WHERE document=? AND reviewed=1", (doc,)).fetchone():
        return "read"
    steps = load(con, doc)["steps"]
    return next((step for step in STEPS if not steps.get(step, {}).get("done")), "fin")


def finds():
    """Whether this installation can look for papers."""
    return config.FIND_SOURCES and meaning.available()


def all_sources(data, references):
    """The student's own sources and the papers we found, by id."""
    papers = {r["id"]: {"id": r["id"], "name": r["title"], "url": r["url"], "added": None} for r in references.values() if r.get("kind") == "found_paper"}
    return papers | {s["id"]: s for s in data["sources"]}


def source_details(ex, data, references):
    """{source: details} for the citations: what the student typed, else what the source itself or the student's own
    reference list says. "missing" names what we could not find; a source without even a title is left to the student."""
    listed, out = find_reference_list(ex["text"]), {}
    known = [e for e in map(about.entry, ex["text"][listed["start"]:].split("\n\n")[1:]) if e] if listed else []
    for source in all_sources(data, references).values():
        typed, ref = data["details"].get(source["id"]), references.get(source["id"], {})
        if ref.get("kind") == "found_paper":
            out[source["id"]] = ref["about"] | {"page": "", "missing": []}  # the publisher's record
            continue
        if typed:
            out[source["id"]] = typed | {"missing": []}
            continue
        if not ref:
            continue
        found = ref.get("about") or about.safely(about.from_lines, ref["text"][:6000].split("\n\n")[:12], {}, source["name"]) or {"author": "", "year": "", "title": ""}
        names = citing.surnames(found) if found["author"] else []
        mine = next((e for e in known if about.same_title(e["title"], found["title"])
                     or names and e["year"][:4] == found["year"] and citing.surnames(e)[0].casefold() == names[0].casefold()), None)
        found = {k: (mine or found)[k] for k in ("author", "year", "title")}
        out[source["id"]] = found | {"year": found["year"] or "n.d.", "page": "", "found": True, "by_site": bool(not mine and (ref.get("about") or {}).get("by_site")),
                                     "missing": [k for k in ("author", "year", "title") if not found[k]]}
    return out


def page_of(details, reference, match):
    """The page for one passage: typed for it, typed for the source, or the number printed on that page of the file."""
    typed = details.get("pages", {}).get(str(match["source_start"]))
    if typed is not None or details.get("page"):
        return typed if typed is not None else details["page"]
    starts = reference.get("pages") or []
    first, last = ([p for at, p in starts if at <= place][-1:] for place in (match["source_start"], match["source_end"] - 1))
    return "" if not first or not last else str(first[0]) if first == last else f"{first[0]}-{last[0]}"


# --- finding things to look at -------------------------------------------------------------------

def sentence_range(ex, start, end):
    """(start, end) of the whole sentences around a passage inside one block, or None."""
    block = next((b for b in ex["blocks"] if b["start"] <= start < b["end"]), None)
    if not block:
        return None
    spans = [(a + block["start"], b + block["start"]) for a, b in sentences(ex["text"][block["start"]:block["end"]])]
    inside = [s for s in spans if s[0] < min(end, block["end"]) and start < s[1]]
    return (inside[0][0], inside[-1][1], block) if inside else None


def is_cited(text, names=()):
    return bool(PAREN_CITATION.search(text) or NUMERIC_CITATION.search(text) or NARRATIVE_CITATION.search(text) or MLA_CITATION.search(text)
                or any(re.search(r"\([^()]*\b" + re.escape(name) + r"\b[^()]*\)", text) for name in names))


def similarity_items(ex, found, data, style, references=None):
    """Passages that match a source without proper quotation marks or citation, whole sentences each, and their share of the words."""
    references = references or {}
    known = source_details(ex, data, references)
    text, names = ex["text"], [n for d in known.values() if d["title"] for n in citing.surnames(d)]
    sources = all_sources(data, references)
    spans, quotations = [], find_quotations(text)
    for match in found["matches"]:
        if not match["counted"] or match["quotation"] == "cited":
            continue
        for block in ex["blocks"]:
            a, b = max(match["start"], block["start"]), min(match["end"], block["end"])
            if block["kind"] != "prose" or a >= b or len(tokens(text[a:b])) < 6:
                continue
            around = sentence_range(ex, a, b)
            cited = is_cited(text[around[0]:around[1]], names)
            quoted = any(q["start"] <= a and b <= q["end"] for q in quotations)
            if cited and (match["kind"] == "near" or quoted):
                continue
            spans.append({"start": a, "end": b, "range": around[:2], "block": block, "cited": cited, "match": match})
    groups = []
    for span in sorted(spans, key=lambda s: s["range"]):
        if groups and span["range"][0] < groups[-1]["end"]:
            groups[-1]["end"] = max(groups[-1]["end"], span["range"][1])
            groups[-1]["spans"].append(span)
        else:
            groups.append({"start": span["range"][0], "end": span["range"][1], "spans": [span]})
    words, items = tokens(text), []
    for group in groups:
        weight = {}
        for span in group["spans"]:
            weight[span["match"]["source_id"]] = weight.get(span["match"]["source_id"], 0) + span["match"]["identical_words"]
        source = max(weight, key=weight.get)
        mine = [s for s in group["spans"] if s["match"]["source_id"] == source]
        best = max(mine, key=lambda s: s["match"]["identical_words"])["match"]
        item = {"id": f"s{len(items) + 1}", "start": group["start"], "end": group["end"], "original": text[group["start"]:group["end"]],
                "source": source, "source_name": sources.get(source, {}).get("name", "your source"),
                "source_excerpt": " ".join(best["source_excerpt"].split())[:600],
                "also": sorted({sources.get(s, {}).get("name", "another source") for s in weight if s != source}),
                "words": sum(any(s["start"] <= w["start"] < s["end"] for s in group["spans"]) for w in words if group["start"] <= w["start"] < group["end"])}
        details = known.get(source)
        if details:
            exact = max((s["match"] for s in mine), key=lambda m: (m["kind"] == "exact", m["identical_words"]))
            details = {k: v for k, v in details.items() if k != "pages"} | {"page": page_of(details, references.get(source, {}), exact)}
        item |= {"place": best["source_start"] if not details else exact["source_start"], "details": details}
        item |= improve(text, group, mine, details if details and details["title"] else None, style)
        item["entry"] = citing.reference(style, details, sources.get(source, {}).get("url"), sources.get(source, {}).get("added")) if details and details["title"] else None
        if item["reference"]:
            item["reference"] = item["entry"]["text"]
        items.append(item)
    share = 100 * sum(i["words"] for i in items) / len(words) if words else 0
    return items, share


def paper_items(ex, found, references, style, taken):
    """One suggestion for each sentence without a source for which we found a paper: the finished citation and reference entry."""
    listed, items, names = find_reference_list(ex["text"]), [], {}
    known = [e for e in map(about.entry, ex["text"][listed["start"]:].split("\n\n")[1:]) if e] if listed else []
    for claim in found["claims"]:
        start, end, options = claim["start"], claim["end"], []
        if any(a < end and start < b for a, b in taken):
            continue
        original = ex["text"][start:end]
        stop = re.search(r"[.!?]+[\"”’')\]]*$", original)
        for paper in claim["papers"]:
            source = references.get(paper["id"])
            if not source:
                continue
            details = source["about"] | {"page": ""}
            # Two sources that would get the same citation cannot be told apart by a reader, so the second is not offered.
            name = (citing.surnames(details)[0].casefold(), details["year"])
            if names.setdefault(name, paper["id"]) != paper["id"] or any((citing.surnames(e)[0].casefold(), e["year"][:4]) == name and not about.same_title(e["title"], details["title"]) for e in known):
                continue
            entry, at = citing.reference(style, details, source["url"]), stop.start() if stop else len(original)
            options.append({"source": paper["id"], "source_name": source["title"], "source_excerpt": paper["finding"], "url": source["url"], "details": details,
                            "to": original[:at] + " " + citing.citation(style, details) + original[at:], "entry": entry, "reference": entry["text"]})
        if options:
            items.append({"id": f"p{len(items) + 1}", "start": start, "end": end, "original": original, "kind": "find", "words": 0, "also": [], "needs": None, "long": False, "place": None, "options": options} | options[0])
    return items


def improve(text, group, spans, details, style):
    """Quotation marks for copied words and a citation for both kinds, as one new version of the sentences."""
    exact = [(s["start"], s["end"]) for s in spans if s["match"]["kind"] == "exact"]
    merged = []
    for a, b in sorted(exact):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    quotes = [(q["start"], q["end"]) for q in find_quotations(text[group["start"]:group["end"]])]
    quotes = [(a + group["start"], b + group["start"]) for a, b in quotes]
    inside = [(a, b) for a, b in merged if any(x <= a and b <= y for x, y in quotes)]
    marks = []
    for a, b in merged:
        over = [(x, y) for x, y in quotes if x < b and a < y]
        if (a, b) in inside or len(over) != 1 or len(re.findall(r"[\"“”]", text[min(a, over[0][0]):max(b, over[0][1])])) != 2 or any(x < over[0][1] and over[0][0] < y for x, y, *_ in marks):
            continue
        x, y = over[0]
        if b > y and "(" in text[y:b]:
            continue  # the citation stands inside the copied words
        # The quotation starts or ends too early: its marks move so that all copied words are inside.
        marks.append((min(a, x), max(b, y), x, y))
    copy = [(a, b) for a, b in merged if (a, b) not in inside and not any(x < b and a < y for x, y in quotes) and not re.search(r"[\"“”]", text[a:b])]
    cited = all(s["cited"] for s in spans)
    kind = "quote" if copy or marks else "cite"
    if kind == "cite" and cited:
        return {"kind": "check", "to": None, "needs": None, "long": False, "reference": None}
    edits = [(b, b, "”") for _, b in copy] + [(a, a, "“") for a, _ in copy]
    for a, b, x, y in marks:
        edits += [(x, x + 1, "" if a < x else "“"), (y - 1, y, "" if b > y else "”")] + ([(a, a, "“")] if a < x else []) + ([(b, b, "”")] if b > y else [])
    entry = None
    if not cited:
        if not details:
            return {"kind": kind, "to": None, "needs": "source", "long": any(len(text[a:b].split()) >= 40 for a, b in copy), "reference": None}
        note = " " + citing.citation(style, details, page=bool(copy or inside or marks))
        if copy or marks:
            edits.append((max([b for _, b in copy] + [m[1] for m in marks]),) * 2 + (note,))
        elif inside:
            edits.append((next(y for x, y in quotes if x <= inside[-1][0] and inside[-1][1] <= y),) * 2 + (note,))
        else:
            last = max(s["range"][1] for s in spans)
            stop = re.search(r"[.!?]+[\"”’')\]]*$", text[group["start"]:last])
            edits.append((group["start"] + stop.start() if stop else last,) * 2 + (note,))
        entry = True
    # At one place the closing mark comes before the citation.
    result = text[group["start"]:group["end"]]
    for start, end, value in sorted(edits, key=lambda e: (e[1], e[2] not in ("”", "“", "")), reverse=True):
        result = result[:start - group["start"]] + value + result[end - group["start"]:]
    return {"kind": kind, "to": result, "needs": None, "long": any(len(text[a:b].split()) >= 40 for a, b in copy), "reference": entry}


def pointed_sentences(ex):
    """Sentences with stock phrases in the student's own prose: no headings, tables or reference list."""
    references = find_reference_list(ex["text"])
    found = []
    for block in ex["blocks"]:
        if block["kind"] != "prose" or block.get("heading") or references and block["start"] >= references["start"]:
            continue
        value = ex["text"][block["start"]:block["end"]]
        for a, b in sentences(value):
            if len(tokens(value[a:b])) >= 5 and value[b - 1] in ".!?\"”’')]":
                phrases = stock_phrases(value[a:b])
                if phrases:
                    found.append((block["start"] + a, block["start"] + b, phrases))
    return found


def suggest(ex, protected, progress=lambda text: None, language="en-GB"):
    """Suggestions for the pointed sentences: fixed plain replacements first, the local model only when they are not enough."""
    from .preservation import check
    from .rewriter import HARD_CHANGES, rewrite_sentence
    found, items, started, unavailable = pointed_sentences(ex), [], time.monotonic(), None
    for number, (start, end, phrases) in enumerate(found[:MAX_SUGGESTIONS], 1):
        progress(f"Sentence {number} of {min(len(found), MAX_SUGGESTIONS)}")
        original = ex["text"][start:end]
        mine = [p for p in protected if p in original]
        answer, plain = None, plain_words(original)
        if plain:
            changes = check(original, plain, mine)["changes"]
            if not any(c["category"] in HARD_CHANGES for c in changes) and not grammar.adds_problems(original, plain, language):
                answer = {"text": plain, "changes": changes, "by": "list"}
        if not answer and not unavailable and time.monotonic() - started < MODEL_BUDGET:
            try:
                answer = rewrite_sentence(original, phrases, mine)
                if answer and grammar.adds_problems(original, answer["text"], language):
                    answer = None
            except ValueError as exc:
                unavailable = str(exc)
        items.append({"id": f"h{number}", "start": start, "end": end, "original": original, "reason": reason(phrases),
                      "to": answer["text"] if answer else None, "changes": answer["changes"] if answer else [], "by": answer.get("by", "model") if answer else None})
    return {"items": items, "found": len(found), "unavailable": unavailable, "created": time.time()}


def grammar_items(ex, result, protected):
    """Issues the student can act on. Words inside quotation marks and protected words stay as they are."""
    quotes, kept, last = find_quotations(ex["text"]), [], 0
    for issue in sorted(result["issues"], key=lambda i: (i["start"], i["end"])):
        if issue["start"] < last or any(q["start"] < issue["start"] and issue["end"] < q["end"] for q in quotes):
            continue
        if issue["kind"] == "spelling" and any(issue["original"] in p for p in protected):
            continue
        last = issue["end"]
        kept.append({k: issue[k] for k in ("id", "start", "end", "original", "message", "kind", "replacements")}
                    | {"to": issue["replacements"][0] if issue["replacements"] else None})
    return kept


# --- the steps -----------------------------------------------------------------------------------

def read_references(version):
    path = db.version_path(version) / "sources.json"
    return {r["id"]: r for r in db.read_json(path)} if path.exists() else {}


def items_for(con, owner, step, ex, job, data):
    result, mine = json.loads(job["result"]), settings(con, owner)
    if step == "sim":
        references = read_references(job["version"])
        items, share = similarity_items(ex, result["similarity"], data, mine["style"], references)
        names, looked = {e.split(":")[0] for e in result["errors"]}, result.get("found")
        own = {s["id"] for s in data["sources"]}
        checked = sum(s["id"] in own for s in result["similarity"]["sources"])
        out = {"share": share if checked or items else None, "checked_sources": checked, "unread": len(own) - checked, "errors": sorted(names), "found": None}
        if looked:
            papers = paper_items(ex, looked, references, mine["style"], [(i["start"], i["end"]) for i in items])
            busy = [(i["start"], i["end"]) for i in items + papers]
            # Sentences that surely need a source, for which no paper was clear enough.
            without = [ex["text"][c["start"]:c["end"]] for c in looked["claims"] if c["strong"] and not any(a < c["end"] and c["start"] < b for a, b in busy)]
            items = sorted(items + papers, key=lambda i: i["start"])
            out["found"] = {"papers": len(papers), "looked": len(looked["claims"]), "total": looked["total"], "without": without, "unavailable": (looked["unavailable"] or "").split(":")[0] or None}
        return {"items": items} | out
    if step == "hum":
        return {"items": result["items"], "found": result["found"], "unavailable": bool(result["unavailable"])}
    return {"items": grammar_items(ex, result, mine["protected"])}


def state(con, owner, doc):
    document, data, version = owned(con, owner, doc), load(con, doc), newest(con, doc)
    versions = con.execute("SELECT count(*) FROM versions WHERE document=?", (doc,)).fetchone()[0]
    path = db.version_path(version["id"]) / "extraction.json"
    ex = db.read_json(path) if path.exists() else None
    if ex:
        listed = find_reference_list(ex["text"])
        for block in ex["blocks"]:
            block["heading"] = is_heading(block, ex["text"][block["start"]:block["end"]], listed)
    first = con.execute("SELECT id FROM versions WHERE document=? ORDER BY created, rowid LIMIT 1", (doc,)).fetchone()[0]
    reading = con.execute("SELECT state,error FROM jobs WHERE version=? AND kind='extract'", (first,)).fetchone()
    sources = []
    for source in data["sources"]:
        job = con.execute("SELECT state,error FROM jobs WHERE version=? AND kind='extract'", (source["id"],)).fetchone() if source.get("document") else None
        sources.append({k: source.get(k) for k in ("id", "name", "url")} | {"details": data["details"].get(source["id"]),
                       "state": "ready" if not job or job["state"] == "succeeded" else job["state"], "error": job["error"] if job else None})
    out = {"id": doc, "title": document["title"], "delete_on": document["created"] + config.RETENTION_DAYS * 86400, "version": version["id"],
           "versions": versions, "reviewed": bool(version["reviewed"]), "word_file": version["filename"].lower().endswith(".docx"),
           "reading": {"state": reading["state"], "error": reading["error"]} if reading else None,
           "text": ex["text"] if ex else None, "blocks": ex["blocks"] if ex else [], "words": ex["word_count"] if ex else 0,
           "warnings": ex["warnings"] if ex else [], "sources": sources, "finds": finds(), "steps": {}}
    for step in STEPS:
        saved = data["steps"].get(step, {})
        if saved.get("done"):
            out["steps"][step] = {"state": "done", "used": saved["used"], "total": saved["total"], "share": saved.get("share"), "skipped": saved.get("skipped", False)}
            continue
        row = con.execute("SELECT * FROM jobs WHERE id=?", (saved.get("job"),)).fetchone()
        if not row or row["version"] != version["id"] or row["state"] == "cancelled":
            out["steps"][step] = {"state": "new"}
        elif row["state"] in ("queued", "running"):
            out["steps"][step] = {"state": "working", "job": row["id"], "stage": row["stage"], "queue": {k: row[k] for k in row.keys() if k not in ("result", "config")} if row["state"] == "queued" else None}
        elif row["state"] == "failed":
            out["steps"][step] = {"state": "failed", "job": row["id"], "error": row["error"]}
        else:
            out["steps"][step] = {"state": "review", "job": row["id"]} | items_for(con, owner, step, ex, dict(row), data)
    final = data.get("recheck", {})
    row = con.execute("SELECT * FROM jobs WHERE id=?", (final.get("job"),)).fetchone()
    if row and row["version"] == version["id"]:
        out["final"] = {"state": row["state"]}
        if row["state"] == "succeeded":
            compared = data["steps"].get("sim", {}).get("compared")
            out["final"]["share"] = similarity_items(ex, json.loads(row["result"])["similarity"], data, settings(con, owner)["style"], read_references(compared) if compared else None)[1]
    return out


def words_to_count(con, data, ex):
    """A document counts once, with all its words, for all steps and for the versions saved on the way.
    Only a text that is mostly new (more than half its words) counts again, so nobody can swap in another essay."""
    words = Counter(t["value"] for t in tokens(ex["text"]))
    for entry in data.get("counted", []):
        row = con.execute("SELECT state FROM jobs WHERE id=?", (entry["job"],)).fetchone()
        if not row or row["state"] in ("failed", "cancelled"):
            continue
        before = Counter(t["value"] for t in tokens(db.extraction(entry["version"])["text"]))
        if 2 * sum((words - before).values()) <= sum(words.values()):
            return 0
    return sum(words.values())


def start(con, owner, doc, step, find=True):
    owned(con, owner, doc)
    data, version = load(con, doc), newest(con, doc)
    if not version["reviewed"]:
        raise HTTPException(409, "EXTRACTION_REVIEW_REQUIRED: Confirm the extracted text first.")
    running = con.execute("SELECT id FROM jobs WHERE id=? AND version=? AND state IN ('queued','running')",
                          ((data["recheck"] if step == "final" and "recheck" in data else data["steps"].get(step, {})).get("job"), version["id"])).fetchone()
    if running:
        return running["id"]
    ex, mine = db.extraction(version["id"]), settings(con, owner)
    if step == "final":
        compared = data["steps"].get("sim", {}).get("compared")
        if not compared:
            raise HTTPException(409, "NO_SOURCES: There was nothing to compare with.")
        job = db.new_job(con, owner, version["id"], "recheck", {"sources_version": compared})
        store(con, doc, data | {"recheck": {"job": job}})
        return job
    if step not in STEPS:
        raise HTTPException(404, "Step not found.")
    recent = con.execute("SELECT count(*) FROM jobs j JOIN versions v ON v.id=j.version WHERE v.document=? AND j.kind IN ('analyse','humanize','grammar') "
                         "AND j.created>?", (doc, time.time() - 86400)).fetchone()[0]
    if recent >= config.CHECKS_PER_DOCUMENT and db.words_left(con, owner) is not None:
        raise HTTPException(429, f"CHECK_LIMIT: You can check one document {config.CHECKS_PER_DOCUMENT} times in 24 hours. Please try again later.")
    if step == "sim":
        ready = []
        for source in data["sources"]:
            if source.get("document"):
                row = con.execute("SELECT state FROM jobs WHERE version=? AND kind='extract'", (source["id"],)).fetchone()
                if row and row["state"] in ("queued", "running"):
                    raise HTTPException(409, "SOURCE_READING: We are still reading your sources. Try again in a moment.")
                if row and row["state"] == "succeeded":
                    con.execute("UPDATE versions SET reviewed=1 WHERE id=?", (source["id"],))
                    ready.append(source["id"])
        links = [s["url"] for s in data["sources"] if s.get("url")]
        find = find and finds()
        if not ready and not links and not find:
            raise HTTPException(409, "NO_SOURCES: Add a file or a link to compare with.")
        settings_ = {"detector": False, "similarity": True, "reference_ids": ready, "urls": links, "search_queries": [], "keep_sources": True}
        if find:
            settings_ |= {"find_sources": True, "private": mine["protected"] + [mine["name"]]}
    elif step == "hum":
        settings_ = {"protected": mine["protected"], "language": mine["spelling"]}
    else:
        settings_ = {"language": mine["spelling"]}
    words = words_to_count(con, data, ex)
    job = db.new_job(con, owner, version["id"], STEPS[step], settings_, words=words)
    if words:
        data["counted"] = data.get("counted", []) + [{"job": job, "version": version["id"]}]
    data["steps"][step] = {"job": job}
    store(con, doc, data)
    return job


def save(owner, doc, step, version_id, choices, reviewed):
    if step not in STEPS:
        raise HTTPException(404, "Step not found.")
    with db.connection() as con:
        owned(con, owner, doc)
        data, version = load(con, doc), newest(con, doc)
        mine = settings(con, owner)
        if version["id"] != version_id:
            raise HTTPException(409, "VERSION_CHANGED: This document changed in another window. Open it again.")
        saved = data["steps"].get(step, {})
        if saved.get("done"):
            return {"version": version["id"], "used": saved["used"]}
        ex = db.extraction(version["id"])
        row = con.execute("SELECT * FROM jobs WHERE id=? AND version=? AND state IN ('succeeded','partial')", (saved.get("job"), version["id"])).fetchone()
        if not row and not (step == "sim" and not choices):
            raise HTTPException(409, "STEP_NOT_READY: Run this step first.")
        found = items_for(con, owner, step, ex, dict(row), data) if row else {"items": []}
    items = {i["id"]: i for i in found["items"]}
    edits, entries, cited = [], [], {}
    for identifier, choice in choices.items():
        item = items.get(identifier)
        if not item:
            raise HTTPException(422, "UNKNOWN_CHANGE: A chosen change is not in this check. Open the step again.")
        if item.get("options") and choice.get("pick"):
            item = item | next((o for o in item["options"] if o["source"] == choice["pick"]), {})
        own = choice.get("own")
        if own is not None:
            value = " ".join(str(own).split())
            if not value or len(value) > max(700, 2 * len(item["original"])):
                raise HTTPException(422, "OWN_TEXT: Your sentence is empty or too long.")
        else:
            value = choice.get("pick") if step == "gram" and choice.get("pick") in item.get("replacements", []) else item["to"]
            if value is None:
                raise HTTPException(422, "NO_SUGGESTION: There is no suggestion to use here.")
        edits.append((item["start"], item["end"], value))
        details = item.get("details")
        if step == "sim" and details and details["title"] and is_cited(value, citing.surnames(details)) and (own is not None or item["reference"]):
            entry = item["entry"]
            if any(name in value for name in citing.surnames(details)) and entry not in entries:
                entries.append(entry)
                cited[item["source"]] = {k: details[k] for k in ("author", "year", "title", "page")}
    record = {"done": True, "used": len(edits), "total": len(items), "job": saved.get("job")}
    if step == "sim":
        record |= {"share": found.get("share"), "skipped": not row, "compared": version["id"] if row and found["share"] is not None else None}
    new = None
    if edits:
        if not reviewed:
            raise HTTPException(422, "REVIEW_REQUIRED: Read the changes in the text and tick the box before saving.")
        new = changed_version(version, ex, edits, entries, mine["style"])  # outside the database lock: a Word file takes about a second
    with db.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        owned(con, owner, doc)
        if newest(con, doc)["id"] != version["id"] or load(con, doc) != data:
            raise HTTPException(409, "VERSION_CHANGED: This document changed in another window. Open it again.")
        current = version["id"]
        if new:
            filename, source, extraction = new
            current = db.identifier()
            folder = db.version_path(current)
            folder.mkdir(parents=True)
            (folder / "source").write_bytes(source)
            db.write_json(folder / "extraction.json", extraction)
            con.execute("INSERT INTO versions VALUES(?,?,?,?,?,?,1)", (current, doc, version["id"], filename, sha(source), time.time()))
            db.audit(con, owner, "save_" + step, current)
        data["steps"][step] = record
        data["details"] = cited | data["details"]  # the last comparison recognises these citations
        store(con, doc, data)
    return {"version": current, "used": len(edits)}


def changed_version(version, ex, edits, entries, style):
    """(file name, file, extraction) with the edits [(start, end, text)] and reference entries applied."""
    from .word import small_changes
    edits = sorted(edits)
    if any(b[0] < a[1] for a, b in zip(edits, edits[1:])):
        raise HTTPException(422, "OVERLAP: Two chosen changes touch the same words. Keep one of them.")
    blocks, changes = [dict(b) | {"text": ex["text"][b["start"]:b["end"]]} for b in ex["blocks"]], {}
    for block in blocks:
        mine = [(a - block["start"], b - block["start"], t) for a, b, t in edits if block["start"] <= a and b <= block["end"]]
        if mine:
            # Only the words that differ are replaced, so bold, italics and links around them stay.
            changes[block["location"]] = [(a + x, a + y, z) for a, b, t in mine for x, y, z in small_changes(block["text"][a:b], t)]
            for a, b, t in reversed(mine):
                block["text"] = block["text"][:a] + t + block["text"][b:]
    if sum(len([e for e in edits if b["start"] <= e[0] and e[1] <= b["end"]]) for b in ex["blocks"]) != len(edits):
        raise HTTPException(422, "CHANGE_PLACE: A change crosses two paragraphs. Nothing was saved.")
    inserts = add_references(ex, blocks, entries, style)
    parts = [(b["location"], b["text"], b["kind"], b.get("heading"), b.get("italic")) for b in blocks]
    warnings = [w for w in ex["warnings"]]
    if version["filename"].lower().endswith(".docx"):
        from .isolation import edit_word
        data, extraction = edit_word((db.version_path(version["id"]) / "source").read_bytes(), changes, inserts)
        if extraction["text"].split() != " ".join(p[1] for p in parts).split():
            raise HTTPException(422, "WORD_EDIT: The change could not be placed exactly in your Word file. Nothing was saved.")
        return version["filename"], data, extraction
    text = build(parts, warnings, "")
    data = text["text"].encode()
    return Path(version["filename"]).stem + ".txt", data, text | {"file_sha256": sha(data)}


def add_references(ex, blocks, entries, style):
    """Put new entries into the reference list (in order when it is alphabetical), or start one. Changes blocks, returns Word inserts."""
    if not entries:
        return []
    listed, inserts = find_reference_list(ex["text"]), []
    entries = sorted(entries, key=lambda e: e["text"].casefold())
    prose = [b for b in blocks if b["kind"] == "prose"]
    body = max(prose, key=lambda b: len(b["text"]))["location"]
    if not listed:
        heading = "Works Cited" if style == "MLA" else "References"
        inserts.append({"after": None, "text": heading, "italic": "", "like": None, "heading": True})
        blocks.append({"location": "new", "text": heading, "kind": "prose", "heading": 1})
        for entry in entries:
            inserts.append({"after": None, "text": entry["text"], "italic": entry["italic"], "like": body, "heading": False})
            blocks.append({"location": "new", "text": entry["text"], "kind": "prose", "italic": entry["italic"]})
        return inserts
    first = next(i for i, b in enumerate(blocks) if b.get("start", -1) <= listed["start"] < b.get("end", -1))
    last = first
    while last + 1 < len(blocks) and blocks[last + 1]["kind"] == "prose" and not blocks[last + 1].get("heading") \
            and not re.match(r"(?:appendix|appendices|annex)\b", blocks[last + 1]["text"], re.I):
        last += 1
    old = blocks[first + 1:last + 1]
    in_order = [b["text"].casefold() for b in old] == sorted(b["text"].casefold() for b in old)
    for entry in entries:
        name = re.split(r"[,.(]", entry["text"])[0].casefold()
        year = re.search(r"\b(?:\d{4}[a-z]?|n\.d\.)", entry["text"]).group()
        if any(b["text"].casefold().startswith(name) and year in b["text"] for b in old):
            continue  # already in the list
        before = [b for b in old if b["text"].casefold() <= entry["text"].casefold()] if in_order else old
        after = before[-1] if before else blocks[first]
        like = (before or old or [None])[-1]
        inserts.append({"after": after["location"], "text": entry["text"], "italic": entry["italic"], "like": like["location"] if like else body, "heading": False})
        place = next(i for i, b in enumerate(blocks) if b is after) + 1
        while place < len(blocks) and blocks[place]["location"] == "new":
            place += 1  # entries for the same place stay in order
        blocks.insert(place, {"location": "new", "text": entry["text"], "kind": "prose", "italic": entry["italic"]})
    return inserts


def word_file(con, owner, doc):
    """The student's own Word file with the saved changes, or a new simple one for a PDF or pasted text."""
    from . import word
    document, version = owned(con, owner, doc), newest(con, doc)
    name = re.sub(r"\.(docx|pdf|txt)$", "", document["title"], flags=re.I) + ".docx"
    if version["filename"].lower().endswith(".docx"):
        return name, (db.version_path(version["id"]) / "source").read_bytes()
    ex = db.extraction(version["id"])
    listed = find_reference_list(ex["text"])
    blocks = []
    for index, block in enumerate(ex["blocks"]):
        text = ex["text"][block["start"]:block["end"]]
        style = ("Title" if not index else "Heading1") if is_heading(block, text, listed) else "Reference" if listed and block["start"] > listed["start"] else ""
        blocks.append({"text": text, "style": style, "italic": block.get("italic", "")})
    return name, word.create(blocks)


def is_heading(block, text, listed=None):
    """A heading by its Word style, or a short line without a full stop before the reference list."""
    if block.get("heading"):
        return True
    return (block["kind"] == "prose" and len(text.split()) <= 14 and text.strip()[-1:] not in ".!?:;,\"”" and not (listed and block["start"] > listed["start"]))
