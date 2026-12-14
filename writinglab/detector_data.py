"""Detector v2 data: licence records, de-duplication, grouped splits and the sealed test set.

Pure functions only. Downloading lives in scripts/detector_data.py, scoring in
scripts/eval_detector.py. See docs/DETECTOR-PLAN.md for the protocol.

Layout of a data folder (gitignored, under datasets/):
  raw/                    download cache
  pool/human.jsonl        every kept human item, with source, licence and date
  pool/MANIFEST.json      counts, licences, filters, de-duplication, SHA-256
  splits.json             group -> split and reason, with the split config
  train/, validation/     human.jsonl and requests.jsonl (input for the generation runner)
  generated/train/*.jsonl, generated/validation/*.jsonl   AI rows from the generation runner
  test/                   sealed: human.jsonl, requests.jsonl, ai-*.jsonl, MANIFEST.json, OPENED.json
"""
import datetime
import hashlib
import json
import os
import re
import stat
from pathlib import Path

import numpy as np
from defusedxml import ElementTree as ET

from .text import passages, sha, tokens

CUTOFF = "2022-11-30"  # human items must be dated strictly before ChatGPT's release
PROTOCOL = "detector-v2-test-1"
CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"

SPLIT_CONFIG = {
    "protocol": PROTOCOL,
    "salt": "detector-v2",
    # Whole subject areas the model never sees before the final test.
    "held_out_areas": ["econ"],
    # Items first dated on or after this go to test: a time shift the model never saw.
    "test_from_date": "2022-01-01",
    # The rest is split by a hash of the group: 15% test, 15% validation, 70% train.
    "random_test_percent": 15,
    "validation_percent": 15,
    # One open-weight generator family appears in the test set only.
    "held_out_family": "phi",
}

SPLITS = ("train", "validation", "test")
GENERATED_FIELDS = ("id", "group", "family", "model", "model_licence", "variant", "text")
VARIANTS = ("write", "polish")

ARXIV_AREAS = {"cs", "math", "stat", "q-bio", "q-fin", "econ", "eess"}
STOPWORDS = frozenset("the of and to in a is are we that for with on by this as be from an which our it".split())
MARKUP = re.compile(r"[$\\^{}]|</?[A-Za-z][^>]*>")
WITHDRAWN = re.compile(r"\b(withdrawn|has been removed)\b", re.I)


class SealedError(RuntimeError):
    """Raised when code tries to read or change the sealed test set outside the protocol."""


# ---------------------------------------------------------------- text checks

def clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def word_count(text):
    return len(tokens(text))


def canonical(text):
    return " ".join(t["value"] for t in tokens(text))


def looks_english_prose(text):
    """Cheap filter: mostly ASCII letters and a normal share of English function words."""
    words = [t["value"] for t in tokens(text)]
    if len(words) < 20:
        return False
    letters = [c for c in text if c.isalpha()]
    non_ascii = sum(ord(c) > 127 for c in letters)
    return non_ascii / max(len(letters), 1) < 0.02 and sum(w in STOPWORDS for w in words) / len(words) >= 0.15


def text_problem(text, minimum=80, maximum=400):
    """Return why a human text is rejected, or None."""
    words = word_count(text)
    if words < minimum:
        return "too_short"
    if words > maximum:
        return "too_long"
    if MARKUP.search(text):
        return "markup_or_latex"
    if WITHDRAWN.search(text) and words < 120:
        return "withdrawn"
    if not looks_english_prose(text):
        return "not_english_prose"
    return None


def before_cutoff(*dates):
    return all(d and d[:10] < CUTOFF for d in dates)


# ---------------------------------------------------------------- arXiv

OAI = "{http://www.openarchives.org/OAI/2.0/}"
ARX = "{http://arxiv.org/OAI/arXiv/}"


def arxiv_area(category):
    archive = category.split(".")[0]
    return archive if archive in ARXIV_AREAS else "physics"


def parse_arxiv_oai(data):
    """Records from one OAI-PMH ListRecords page in the arXiv metadata format."""
    root = ET.fromstring(data)
    records = []
    for record in root.iter(f"{OAI}record"):
        header = record.find(f"{OAI}header")
        meta = record.find(f"{OAI}metadata/{ARX}arXiv")
        if header is None or meta is None or header.get("status") == "deleted":
            continue
        get = lambda name: clean(meta.findtext(f"{ARX}{name}") or "")
        records.append({"id": get("id"), "datestamp": clean(header.findtext(f"{OAI}datestamp") or ""),
                        "created": get("created"), "updated": get("updated"), "title": get("title"),
                        "categories": get("categories").split(), "paper_licence": get("license"),
                        "abstract": get("abstract")})
    token = root.find(f".//{OAI}resumptionToken")
    return records, (token.text.strip() if token is not None and token.text else None)


def arxiv_row(record, retrieved):
    """Return (row, None) or (None, reason)."""
    if not record["id"] or not record["categories"]:
        return None, "missing_fields"
    if not before_cutoff(record["datestamp"], record["created"], record["updated"] or record["created"]):
        return None, "dated_after_cutoff"
    text = clean(record["abstract"])
    problem = text_problem(text)
    if problem:
        return None, problem
    primary = record["categories"][0]
    source_id = record["id"]
    return {"id": f"arxiv:{source_id}", "group": f"arxiv:{source_id}", "source": "arxiv",
            "source_id": source_id, "title": clean(record["title"]), "text": text, "words": word_count(text),
            "area": arxiv_area(primary), "subject": primary, "date": record["created"][:10],
            "last_changed": (record["updated"] or record["created"])[:10],
            "licence": "CC0-1.0", "licence_url": CC0,
            "licence_evidence": "arXiv API terms: descriptive metadata, including title and abstract, is CC0 1.0",
            "paper_licence": record["paper_licence"] or None,
            "url": f"https://arxiv.org/abs/{source_id}", "retrieved": retrieved}, None


# ---------------------------------------------------------------- PubMed Central (via Europe PMC)

XLINK = "{http://www.w3.org/1999/xlink}href"
PROSE_SECTIONS = re.compile(r"^\s*(\d+\.?\s*)?(introduction|background|discussion|general discussion|conclusions?|concluding remarks)\b", re.I)
DROP_TAGS = {"xref", "fn", "table-wrap", "fig", "label", "supplementary-material"}
SKIP_IF_CONTAINS = ("inline-formula", "disp-formula", "math", "table-wrap", "fig", "list", "tex-math")


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _text_without(element, drop):
    parts = [element.text or ""]
    for child in element:
        if _local(child.tag) not in drop:
            parts.append(_text_without(child, drop))
        parts.append(child.tail or "")
    return "".join(parts)


def tidy_citations(text):
    """Tidy what is left after citation markers are removed (repeated until nothing changes)."""
    for _ in range(4):
        tidied = _tidy_once(text)
        if tidied == text:
            break
        text = tidied
    return text


def _tidy_once(text):
    text = clean(text)
    # "(e.g.,)" or "(;;, fig. 7)": only punctuation or a figure pointer left.
    text = re.sub(r"\s*\((?:e\.g\.|i\.e\.|see|cf\.)?[,;\s]*\)", "", text)
    text = re.sub(r"\(\s*[,;][^()]*\)", "", text)
    # "(Figure)" or "(see Figures and)": figure or table pointers whose numbers were links.
    text = re.sub(r"\s*\((?:\s*(?:see|supplementary|additional|file|figures?|figs?\.?|tables?|and|[,;]))+\s*\)", "",
                  text, flags=re.I)
    # Author names left behind when only the year was linked: "(Olsen et al.,)", "(Bao et al.,; Gay et al.,)".
    text = re.sub(r"\s*[(\[][^()\[\]]*,\s*[)\]]", "", text)
    # "(Sanford et al.)" or "(Aymard et al.; Faist et al.)": author-only citations without a year.
    text = re.sub(r"\s*\((?:see |e\.g\.,? |reviewed in |review by )?[^()\d]*\bet al\.?(?:;[^()\d]*)?\)", "", text)
    for _ in range(2):
        text = re.sub(r"[\[(]\s*(?:[,;:–—\-]|and|\s)*[\])]", "", text)
    text = re.sub(r"\s+([,.;:)\]])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    return clean(re.sub(r",\s*([,.;])", r"\1", text))


def pmc_licence(root):
    """Licence named in the article itself: (spdx-like id or None, evidence text)."""
    found = []
    for element in root.iter():
        name = _local(element.tag)
        if name == "license":
            if element.get(XLINK):
                found.append(element.get(XLINK))
            found.append(clean("".join(element.itertext())))
        elif name == "license_ref":
            found.append(clean(element.text or ""))
        elif name == "ext-link" and element.get(XLINK) and "creativecommons.org" in element.get(XLINK):
            found.append(element.get(XLINK))
    evidence = " | ".join(f for f in found if f)[:600]
    lower = evidence.lower()
    if re.search(r"licenses/by-(nc|nd|sa)|by-nc|by-nd|by-sa|noncommercial|non-commercial|no ?derivative|sharealike", lower):
        return "restricted", evidence
    if "publicdomain/zero" in lower or re.search(r"\bcc0\b", lower):
        return "CC0-1.0", evidence
    version = re.search(r"creativecommons\.org/licenses/by/(\d\.\d)", lower)
    if version:
        return f"CC-BY-{version.group(1)}", evidence
    if re.search(r"creative commons attribution(?! non)(?![- ]noncommercial)", lower) or "cc by" in lower or "cc-by" in lower:
        return "CC-BY", evidence
    return None, evidence


def pmc_paragraphs(data):
    """Prose paragraphs from introduction/background/discussion/conclusion sections of a JATS article."""
    root = ET.fromstring(data)
    body = next((e for e in root.iter() if _local(e.tag) == "body"), None)
    if body is None:
        return root, []
    paragraphs = []
    for section in body:
        if _local(section.tag) != "sec":
            continue
        title = next((clean("".join(c.itertext())) for c in section if _local(c.tag) == "title"), "")
        if not PROSE_SECTIONS.match(title):
            continue
        for p in section.iter():
            if _local(p.tag) != "p" or any(_local(e.tag) in SKIP_IF_CONTAINS for e in p.iter()):
                continue
            paragraphs.append(tidy_citations(_text_without(p, DROP_TAGS)))
    return root, paragraphs


NCBI_ALLOWED = {"CC0": "cc0", "CC BY": "cc by"}


def pmc_row(meta, data, retrieved, ncbi=None, max_paragraphs=6):
    """meta: one Europe PMC search result (resultType=core); ncbi: the article's PMC Open Access
    metadata (license_code, is_retracted). Return (row, None) or (None, reason)."""
    pmcid = meta.get("pmcid")
    stated = (meta.get("license") or "").lower()
    if not pmcid:
        return None, "missing_fields"
    if stated not in ("cc by", "cc0"):
        return None, "licence_not_allowed"
    if ncbi is not None:
        if ncbi.get("is_retracted") or not ncbi.get("is_pmc_openaccess", True):
            return None, "retracted_or_not_open_access"
        if NCBI_ALLOWED.get(ncbi.get("license_code")) != stated:
            return None, "licence_conflict"
    date = meta.get("firstPublicationDate") or ""
    if not before_cutoff(date):
        return None, "dated_after_cutoff"
    try:
        root, paragraphs = pmc_paragraphs(data)
    except ET.ParseError:
        return None, "bad_xml"
    licence, evidence = pmc_licence(root)
    if licence == "restricted":
        return None, "licence_conflict"
    if licence is not None and (licence == "CC0-1.0") != (stated == "cc0"):
        return None, "licence_conflict"
    licence = licence or ("CC0-1.0" if stated == "cc0" else "CC-BY")
    kept = [p for p in paragraphs if text_problem(p, minimum=60, maximum=350) is None][:max_paragraphs]
    text = "\n\n".join(kept)
    if len(kept) < 2 or word_count(text) < 250:
        return None, "too_little_prose"
    journal = ((meta.get("journalInfo") or {}).get("journal") or {}).get("title") or ""
    year = date[:4]
    title = clean(meta.get("title") or "").rstrip(".")
    doi = meta.get("doi")
    citation = f"{clean(meta.get('authorString') or '')} {title}. {journal}. {year}." + (f" doi:{doi}." if doi else "") + f" {pmcid}."
    return {"id": f"pmc:{pmcid}", "group": f"pmc:{pmcid}", "source": "pmc", "source_id": pmcid,
            "title": title, "text": text, "words": word_count(text), "area": "biomed", "subject": journal,
            "date": date[:10], "last_changed": date[:10], "licence": licence,
            "licence_url": CC0 if licence == "CC0-1.0" else "https://creativecommons.org/licenses/by/4.0/",
            "licence_evidence": f"Europe PMC: {stated}; NCBI PMC OA: {(ncbi or {}).get('license_code')}; "
                                f"article: {evidence[:300]}",
            "attribution": clean(citation), "url": f"https://europepmc.org/article/PMC/{pmcid}",
            "retrieved": retrieved}, None


# ---------------------------------------------------------------- de-duplication

_PERMS = 126
_rng = np.random.default_rng(20221130)
_A = _rng.integers(1, 2**63, _PERMS, dtype=np.uint64) | np.uint64(1)
_B = _rng.integers(0, 2**63, _PERMS, dtype=np.uint64)


def shingles(text, k=5):
    words = [t["value"] for t in tokens(text)]
    grams = {" ".join(words[i:i + k]) for i in range(max(1, len(words) - k + 1))}
    return np.array(sorted({int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "little")
                            for g in grams}), dtype=np.uint64)


def signature(hashes):
    with np.errstate(over="ignore"):
        mixed = hashes[None, :] * _A[:, None] + _B[:, None]
    return (mixed >> np.uint64(29)).min(axis=1)


def jaccard(a, b):
    inter = len(np.intersect1d(a, b, assume_unique=True))
    return inter / (len(a) + len(b) - inter) if len(a) + len(b) else 1.0


def near_duplicate_pairs(texts, threshold=0.5, bands=42):
    """Pairs (i, j, jaccard) with i < j whose 5-word shingle Jaccard is at least threshold (MinHash LSH)."""
    sets = [shingles(t) for t in texts]
    rows = _PERMS // bands
    buckets = {}
    for i, s in enumerate(sets):
        sig = signature(s)
        for band in range(bands):
            buckets.setdefault((band, sig[band * rows:(band + 1) * rows].tobytes()), []).append(i)
    candidates = {(a, b) for members in buckets.values() if len(members) > 1
                  for x, a in enumerate(members) for b in members[x + 1:]}
    pairs = []
    for a, b in sorted(candidates):
        score = jaccard(sets[a], sets[b])
        if score >= threshold:
            pairs.append((a, b, score))
    return pairs


def deduplicate(rows, threshold=0.5):
    """Keep the first of each exact or near-duplicate cluster. Rows are kept in input order."""
    report = {"input": len(rows), "same_source_id": 0, "exact": 0, "near": 0, "examples": []}
    seen_ids, seen_hash, unique = set(), set(), []
    for row in rows:
        if row["id"] in seen_ids:
            report["same_source_id"] += 1
            continue
        h = sha(canonical(row["text"]))
        if h in seen_hash:
            report["exact"] += 1
            report["examples"].append({"dropped": row["id"], "reason": "exact"})
            continue
        seen_ids.add(row["id"])
        seen_hash.add(h)
        unique.append(row)
    dropped = set()
    for a, b, score in near_duplicate_pairs([r["text"] for r in unique], threshold):
        if a not in dropped and b not in dropped:
            dropped.add(b)
            report["near"] += 1
            if len(report["examples"]) < 50:
                report["examples"].append({"kept": unique[a]["id"], "dropped": unique[b]["id"],
                                           "jaccard": round(score, 3)})
    kept = [r for i, r in enumerate(unique) if i not in dropped]
    report["kept"] = len(kept)
    return kept, report


def leaking_rows(candidates, others, threshold=0.5):
    """Indices of candidate rows that exactly or nearly duplicate any of the other rows."""
    texts = [r["text"] for r in others] + [r["text"] for r in candidates]
    offset = len(others)
    other_hashes = {sha(canonical(r["text"])) for r in others}
    leaks = {i for i, r in enumerate(candidates) if sha(canonical(r["text"])) in other_hashes}
    for a, b, _ in near_duplicate_pairs(texts, threshold):
        if a < offset <= b:
            leaks.add(b - offset)
    return sorted(leaks)


# ---------------------------------------------------------------- splits

def bucket(group, salt):
    return int(sha(f"{salt}:{group}")[:8], 16) % 100


def assign_split(row, config=SPLIT_CONFIG):
    if row["area"] in config["held_out_areas"]:
        return "test", "held_out_subject"
    if row["date"] >= config["test_from_date"]:
        return "test", "held_out_time"
    b = bucket(row["group"], config["salt"])
    if b < config["random_test_percent"]:
        return "test", "random"
    if b < config["random_test_percent"] + config["validation_percent"]:
        return "validation", "random"
    return "train", "random"


def assign_splits(rows, config=SPLIT_CONFIG):
    """Every row of one group lands in the same split; the group's earliest date decides time."""
    groups = {}
    for row in rows:
        g = groups.setdefault(row["group"], {"area": row["area"], "date": row["date"], "group": row["group"]})
        if g["area"] != row["area"]:
            raise ValueError(f"Group {row['group']} has more than one subject area")
        g["date"] = min(g["date"], row["date"])
    result = {}
    for group, info in sorted(groups.items()):
        split, reason = assign_split(info, config)
        result[group] = {"split": split, "reason": reason}
    return result


def check_generated(row):
    missing = [f for f in GENERATED_FIELDS if not row.get(f)]
    if missing:
        raise ValueError(f"Generated row {row.get('id')} is missing {', '.join(missing)}")
    if row["variant"] not in VARIANTS:
        raise ValueError(f"Generated row {row['id']} has unknown variant {row['variant']!r}")
    if row["family"] == "human":
        raise ValueError("Generated rows cannot use the family name 'human'")


def route_generated(row, splits, config=SPLIT_CONFIG):
    """Split for an AI row, or None when it must not be used (held-out family outside test)."""
    check_generated(row)
    if row["group"] not in splits:
        raise ValueError(f"Generated row {row['id']} names unknown group {row['group']}")
    split = splits[row["group"]]["split"]
    if row["family"] == config["held_out_family"] and split != "test":
        return None
    return split


# ---------------------------------------------------------------- files

def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    # Split on "\n" only: str.splitlines() also breaks on U+2028 and similar characters inside texts.
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def jsonl_text(rows):
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def file_sha(path):
    return sha(Path(path).read_bytes())


def _write_once(path, content):
    path = Path(path)
    if path.exists():
        raise SealedError(f"{path} already exists; sealed files are written once")
    path.write_text(content, encoding="utf-8", newline="\n")
    os.chmod(path, stat.S_IREAD)


def human_record(row, split_info):
    keep = ("id", "group", "source", "area", "subject", "date", "title", "text", "licence")
    return {**{k: row[k] for k in keep}, "label": 0, "family": "human", "variant": "original",
            "split_reason": split_info["reason"]}


def ai_record(row, split_info):
    return {**row, "label": 1, "split_reason": split_info["reason"]}


def request_record(row, split_info):
    return {"group": row["group"], "human_id": row["id"], "split": split_info["split"], "area": row["area"],
            "title": row["title"], "text": row["text"], "words": row["words"]}


def write_splits(root, human_rows, config=SPLIT_CONFIG, now=None):
    """Write splits.json, train/ and validation/ files, and seal test/human.jsonl and test/requests.jsonl."""
    root = Path(root)
    test = root / "test"
    if (test / "MANIFEST.json").exists():
        raise SealedError("The test set is already sealed. A new test needs new data and a new protocol folder.")
    splits = assign_splits(human_rows, config)
    (root / "splits.json").write_text(json.dumps({"config": config, "groups": splits}, indent=1), encoding="utf-8")
    by_split = {s: [r for r in human_rows if splits[r["group"]]["split"] == s] for s in SPLITS}
    for name in ("train", "validation"):
        folder = root / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "human.jsonl").write_text(jsonl_text(human_record(r, splits[r["group"]]) for r in by_split[name]),
                                            encoding="utf-8", newline="\n")
        (folder / "requests.jsonl").write_text(jsonl_text(request_record(r, splits[r["group"]]) for r in by_split[name]),
                                               encoding="utf-8", newline="\n")
    test.mkdir(parents=True, exist_ok=True)
    seen = by_split["train"] + by_split["validation"]
    leaks = set(leaking_rows(by_split["test"], seen))
    test_rows = [r for i, r in enumerate(by_split["test"]) if i not in leaks]
    files = {"human.jsonl": jsonl_text(human_record(r, splits[r["group"]]) for r in test_rows),
             "requests.jsonl": jsonl_text(request_record(r, splits[r["group"]]) for r in test_rows)}
    for name, content in files.items():
        _write_once(test / name, content)
    manifest = {"protocol": config["protocol"], "sealed_at": now or _now(),
                "rule": "Open only with scripts/eval_detector.py --final, once, for the final report.",
                "config": config, "splits_sha256": file_sha(root / "splits.json"),
                "files": {name: sha(content) for name, content in files.items()},
                "counts": {"human_documents": len(test_rows), "dropped_as_duplicates_of_train_or_validation": len(leaks)},
                "added": []}
    _write_manifest(test, manifest)
    return splits, manifest


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _write_manifest(test, manifest):
    path = test / "MANIFEST.json"
    if path.exists():
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8", newline="\n")
    os.chmod(path, stat.S_IREAD)


def load_manifest(root):
    path = Path(root) / "test" / "MANIFEST.json"
    if not path.exists():
        raise SealedError("No sealed test set: run scripts/detector_data.py split first")
    return json.loads(path.read_text(encoding="utf-8"))


def verify_sealed(root):
    """Check every sealed file against its SHA-256. Raises SealedError on any change."""
    test = Path(root) / "test"
    manifest = load_manifest(root)
    for name, expected in manifest["files"].items():
        if not (test / name).exists() or file_sha(test / name) != expected:
            raise SealedError(f"Sealed file test/{name} is missing or changed")
    recorded = manifest.get("splits_sha256")
    if recorded and file_sha(Path(root) / "splits.json") != recorded:
        raise SealedError("splits.json differs from the split assignment recorded when the test was sealed")
    allowed = set(manifest["files"]) | {"MANIFEST.json", "OPENED.json"}
    extra = sorted(p.name for p in test.iterdir() if p.name not in allowed)
    if extra:
        raise SealedError(f"Unsealed files in test/: {', '.join(extra)}")
    return manifest


def splits_of(root):
    return json.loads((Path(root) / "splits.json").read_text(encoding="utf-8"))


def seal_generated(root, rows, label, now=None):
    """Add one batch of AI rows for test groups to the sealed set (write once, before the test is opened)."""
    root = Path(root)
    manifest = verify_sealed(root)
    if (root / "test" / "OPENED.json").exists():
        raise SealedError("The test set has been opened; nothing more can be added")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,60}", label):
        raise ValueError("Label must be short: lower-case letters, digits, dot, dash or underscore")
    name = f"ai-{label}.jsonl"
    if (root / "test" / name).exists():
        raise SealedError(f"test/{name} is already sealed")
    data = splits_of(root)
    splits, config = data["groups"], data["config"]
    sealed_groups = {r["group"] for r in read_jsonl(root / "test" / "human.jsonl")}
    keep = []
    for row in rows:
        if route_generated(row, splits, config) != "test":
            raise ValueError(f"Row {row['id']} is not for a test group")
        if row["group"] in sealed_groups:
            keep.append(ai_record(row, splits[row["group"]]))
    seen = load_split(root, "train") + load_split(root, "validation")
    leaks = set(leaking_rows(keep, seen))
    keep = [r for i, r in enumerate(keep) if i not in leaks]
    ids = {r["id"] for name in manifest["files"] if name.startswith("ai-") for r in read_jsonl(root / "test" / name)}
    if ids & {r["id"] for r in keep}:
        raise ValueError("Some rows were already sealed")
    content = jsonl_text(keep)
    _write_once(root / "test" / name, content)
    manifest["files"][name] = sha(content)
    manifest["added"].append({"file": name, "at": now or _now(), "rows": len(keep),
                              "dropped_as_duplicates_of_train_or_validation": len(leaks),
                              "dropped_not_in_sealed_human_groups": len(rows) - len(keep) - len(leaks)})
    _write_manifest(root / "test", manifest)
    return manifest


STUDENT_TOOLS = ("none", "spell", "grammar", "translation", "ai", "not_sure")
STUDENT_EXCLUDED_TOOLS = {"translation", "ai", "not_sure"}


def student_records(rows, consent, minimum_words=300):
    """Accepted student texts (see docs/STUDENT-WRITING-CONSENT.md) and counts of what was left out.

    rows: {"code", "text", "tools": [...], "written": "before_2022-12"|"2023_or_later"|"not_sure", ...}
    consent: {code: "active"|"withdrawn"}. Only active consent is used.
    """
    kept, left_out, seen = [], {}, set()
    def skip(reason):
        left_out[reason] = left_out.get(reason, 0) + 1
    for row in rows:
        code, text = row.get("code"), clean(row.get("text") or "")
        tools = set(row.get("tools") or [])
        if not code or not text:
            skip("missing_fields")
        elif consent.get(code) != "active":
            skip("no_active_consent")
        elif not tools or tools - set(STUDENT_TOOLS):
            skip("tools_answer_missing_or_unknown")
        elif tools & STUDENT_EXCLUDED_TOOLS:
            skip("translation_ai_or_not_sure")
        elif word_count(text) < minimum_words:
            skip("too_short")
        elif sha(canonical(text)) in seen:
            skip("duplicate")
        else:
            seen.add(sha(canonical(text)))
            kept.append({"id": f"student:{code}", "group": f"student:{code}", "code": code, "label": 0,
                         "source": "student", "area": row.get("subject") or "student", "family": "human",
                         "variant": "original", "split_reason": "student", "text": text,
                         "tools": "grammar" if "grammar" in tools else "spell" if "spell" in tools else "none",
                         "written": row.get("written") or "not_sure",
                         "first_language": row.get("first_language") or None})
    return kept, left_out


def seal_students(root, rows, consent, label, now=None):
    """Seal consented student texts as part of the test set, once, before the test is opened."""
    root = Path(root)
    manifest = verify_sealed(root)
    if (root / "test" / "OPENED.json").exists():
        raise SealedError("The test set has been opened; nothing more can be added")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,60}", label):
        raise ValueError("Label must be short: lower-case letters, digits, dot, dash or underscore")
    name = f"students-{label}.jsonl"
    if (root / "test" / name).exists():
        raise SealedError(f"test/{name} is already sealed")
    kept, left_out = student_records(rows, consent)
    codes = {r["code"] for n in manifest["files"] if n.startswith("students-") for r in read_jsonl(root / "test" / n)}
    if codes & {r["code"] for r in kept}:
        raise ValueError("Some student texts were already sealed")
    content = jsonl_text(kept)
    _write_once(root / "test" / name, content)
    manifest["files"][name] = sha(content)
    manifest["added"].append({"file": name, "at": now or _now(), "rows": len(kept), "left_out": left_out})
    _write_manifest(root / "test", manifest)
    return manifest


PERSUADE_CITATION = ("Crossley, S. A., Baffour, P., Tian, Y., Franklin, A., Benner, M., & Boser, U. (2024). "
                     "A large-scale corpus for assessing written argumentation: PERSUADE 2.0. Assessing Writing, 61. "
                     "https://github.com/scrosseye/persuade_corpus_2.0")


def persuade_records(rows, salt="persuade-eval", minimum_words=100):
    """Evaluation-only PERSUADE 2.0 essays: every English-language-learner essay plus the same number of
    non-learner essays chosen by a hash. rows: one dict per CSV row (essays repeat once per annotated part).
    Returns (records, counts)."""
    essays, counts = {}, {"csv_rows": 0, "unknown_ell_status": 0, "too_short": 0, "duplicate_text": 0}
    for row in rows:
        counts["csv_rows"] += 1
        key = (row.get("essay_id_comp") or "").strip()
        if key and key not in essays:
            essays[key] = row
    learners, others, seen = [], [], set()
    for key, row in sorted(essays.items()):
        ell = (row.get("ell_status") or "").strip().lower()
        text = (row.get("full_text") or "").strip()
        if ell not in ("yes", "no"):
            counts["unknown_ell_status"] += 1
            continue
        if word_count(text) < minimum_words:
            counts["too_short"] += 1
            continue
        h = sha(canonical(text))
        if h in seen:
            counts["duplicate_text"] += 1
            continue
        seen.add(h)
        record = {"id": f"persuade:{key}", "group": f"persuade:{key}", "label": 0, "source": "persuade",
                  "area": "school-essay", "family": "human", "variant": "original", "split_reason": "student",
                  "ell": ell, "grade": (row.get("grade_level") or "").strip() or None,
                  "task": row.get("task") or None, "prompt_name": row.get("prompt_name") or None, "text": text,
                  "licence": "CC-BY-4.0", "attribution": PERSUADE_CITATION}
        (learners if ell == "yes" else others).append(record)
    others.sort(key=lambda r: sha(f"{salt}:{r['id']}"))
    chosen = learners + others[:len(learners)]
    counts.update({"essays": len(essays), "learner_essays": len(learners), "non_learner_essays_available": len(others),
                   "non_learner_essays_chosen": min(len(others), len(learners)), "kept": len(chosen)})
    return chosen, counts


def seal_human_set(root, rows, label, note, now=None):
    """Seal an extra evaluation-only human set (for example PERSUADE) into the test set, once."""
    root = Path(root)
    manifest = verify_sealed(root)
    if (root / "test" / "OPENED.json").exists():
        raise SealedError("The test set has been opened; nothing more can be added")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,60}", label):
        raise ValueError("Label must be short: lower-case letters, digits, dot, dash or underscore")
    name = f"human-{label}.jsonl"
    if (root / "test" / name).exists():
        raise SealedError(f"test/{name} is already sealed")
    for row in rows:
        if row.get("label") != 0 or not row.get("id") or not row.get("text") or not row.get("licence"):
            raise ValueError(f"Row {row.get('id')} is not a licensed human row")
    content = jsonl_text(rows)
    _write_once(root / "test" / name, content)
    manifest["files"][name] = sha(content)
    manifest["added"].append({"file": name, "at": now or _now(), "rows": len(rows), "note": note})
    _write_manifest(root / "test", manifest)
    return manifest


def without_withdrawn(rows, consent):
    """Drop sealed student texts whose consent was withdrawn after sealing."""
    return [r for r in rows if r.get("source") != "student" or consent.get(r.get("code")) == "active"]


def load_split(root, name):
    """Human and AI rows for training or validation. The test split is refused here."""
    if name == "test":
        raise SealedError("The test set is sealed. Only scripts/eval_detector.py --final may open it, once.")
    if name not in SPLITS:
        raise ValueError(name)
    root = Path(root)
    data = splits_of(root)
    splits, config = data["groups"], data["config"]
    rows = read_jsonl(root / name / "human.jsonl")
    for row in rows:
        if splits.get(row["group"], {}).get("split") != name:
            raise ValueError(f"{name}/human.jsonl: row {row['id']} is not assigned to {name}")
    for path in sorted((root / "generated" / name).glob("*.jsonl")):
        for row in read_jsonl(path):
            split = route_generated(row, splits, config)
            if split is None:
                continue
            if split != name:
                raise ValueError(f"{path.name}: row {row['id']} belongs to {split}, not {name}")
            rows.append(ai_record(row, splits[row["group"]]))
    return rows


def generation_requests(root, name):
    """Titles and human texts the generation runner may use. Reading test requests to generate is allowed."""
    return read_jsonl(Path(root) / name / "requests.jsonl")


def open_sealed_test(root, model_fingerprint, threshold, now=None, binding=None):
    """Open the sealed test once for one frozen model, threshold and evaluation setup.

    `binding` holds anything else that must not change between runs (evaluation code, target, consent
    snapshot). A repeat with exactly the same record is allowed (it reproduces the same numbers);
    anything else is refused. Call this only after every preflight check has passed.
    """
    root = Path(root)
    manifest = verify_sealed(root)
    opened = root / "test" / "OPENED.json"
    record = {"model_fingerprint": model_fingerprint, "threshold": threshold, **(binding or {})}
    try:
        # Exclusive create: two runs at once cannot both write the marker.
        with opened.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({**record, "opened_at": now or _now(), "protocol": manifest["protocol"]}, indent=1))
        os.chmod(opened, stat.S_IREAD)
    except FileExistsError:
        previous = json.loads(opened.read_text(encoding="utf-8"))
        if {k: previous.get(k) for k in record} != record or set(previous) - set(record) - {"opened_at", "protocol"}:
            raise SealedError("The test set was already opened for another model, threshold or evaluation setup. "
                              "It is used up: build a new test set for a new model.") from None
    rows = []
    for name in sorted(manifest["files"]):
        if name == "human.jsonl" or name.startswith(("ai-", "students-", "human-")):
            rows.extend(read_jsonl(root / "test" / name))
    return rows, manifest


def eligible_passages(text):
    return [text[p["start"]:p["end"]] for p in passages(text) if p["eligible"]]
