"""Detector v2 human data: download, licence manifest, de-duplication, splits and sealed test.

  python scripts/detector_data.py fetch-arxiv            # CC0 arXiv abstracts, dated before 30 Nov 2022
  python scripts/detector_data.py fetch-pmc              # CC BY / CC0 PubMed Central open-access articles
  python scripts/detector_data.py build                  # filter, de-duplicate, write pool/ and the licence manifest
  python scripts/detector_data.py split                  # grouped splits; seals test/human.jsonl once
  python scripts/detector_data.py seal-ai FILE LABEL     # add generated AI rows for test groups to the sealed set
  python scripts/detector_data.py seal-students DIR LABEL  # add consented student texts (DIR/texts.jsonl, DIR/consent.jsonl)
  python scripts/detector_data.py seal-persuade CSV      # add PERSUADE 2.0 essays (CC BY 4.0), evaluation only
  python scripts/detector_data.py status                 # counts per split

Data goes to datasets/detector-v2 (gitignored) unless --data is given. Never commit it.
No student uploads are read. Downloads are cached under raw/, so a rerun does not fetch again.
"""
import argparse
import collections
import datetime
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab import detector_data as dd  # noqa: E402
from writinglab.text import sha  # noqa: E402

USER_AGENT = "WritingLab-detector-data/1.0 (research dataset builder)"
ARXIV_OAI = "https://oaipmh.arxiv.org/oai"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
PMC_BUCKET = "https://pmc-oa-opendata.s3.amazonaws.com"
ARXIV_SETS = ["cs", "econ", "eess", "math", "physics", "q-bio", "q-fin", "stat"]
ARXIV_YEARS = [2010, 2012, 2014, 2016, 2018, 2019, 2020, 2021, 2022]
PMC_YEARS = list(range(2012, 2023))


def get(url, attempts=5, pause=5):
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=180) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise
            wait = int(error.headers.get("Retry-After") or pause * (attempt + 1))
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            wait = pause * (attempt + 1)
        time.sleep(min(wait, 120))
    raise RuntimeError("unreachable")


def window(key, year):
    """A deterministic 7-day window between February and early October of the year."""
    start = datetime.date(year, 2, 1) + datetime.timedelta(days=int(sha(f"{key}:{year}")[:8], 16) % 240)
    return start.isoformat(), (start + datetime.timedelta(days=6)).isoformat()


def today():
    return datetime.date.today().isoformat()


def fetch_arxiv(data, per_window):
    raw = data / "raw" / "arxiv"
    raw.mkdir(parents=True, exist_ok=True)
    for archive in ARXIV_SETS:
        for year in ARXIV_YEARS:
            path = raw / f"{archive}-{year}.xml"
            if path.exists():
                continue
            start, end = window(archive, year)
            query = urllib.parse.urlencode({"verb": "ListRecords", "metadataPrefix": "arXiv", "set": archive,
                                            "from": start, "until": end})
            content = get(f"{ARXIV_OAI}?{query}")
            path.write_bytes(content)
            records, _ = dd.parse_arxiv_oai(content)
            print(f"arxiv {archive} {start}..{end}: {len(records)} records", flush=True)
            time.sleep(5)  # arXiv asks harvesters to pace requests
    meta = {"source": ARXIV_OAI, "sets": ARXIV_SETS, "years": ARXIV_YEARS, "per_window": per_window,
            "retrieved": today(), "note": "First OAI-PMH page of a 7-day datestamp window per set and year"}
    (raw / "fetch.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


def arxiv_rows(data, per_window):
    raw = data / "raw" / "arxiv"
    retrieved = json.loads((raw / "fetch.json").read_text(encoding="utf-8"))["retrieved"]
    rows, rejected = [], collections.Counter()
    for path in sorted(raw.glob("*.xml")):
        records, _ = dd.parse_arxiv_oai(path.read_bytes())
        good = []
        for record in records:
            row, reason = dd.arxiv_row(record, retrieved)
            if row:
                good.append(row)
            else:
                rejected[reason] += 1
        good.sort(key=lambda r: sha(r["id"]))  # deterministic pseudo-random sample
        rejected["not_sampled"] += max(0, len(good) - per_window)
        rows.extend(good[:per_window])
    return rows, rejected


def fetch_pmc(data, per_year, per_journal):
    raw = data / "raw" / "pmc"
    (raw / "articles").mkdir(parents=True, exist_ok=True)
    selected, failures = [], []
    for year in PMC_YEARS:
        start, end = window("pmc", year)
        search_path = raw / f"search-{year}.json"
        if not search_path.exists():
            query = (f'OPEN_ACCESS:y AND IN_EPMC:y AND (LICENSE:"cc by" OR LICENSE:"cc0") AND SRC:MED '
                     f'AND LANG:eng AND FIRST_PDATE:[{start} TO {end}]')
            params = urllib.parse.urlencode({"query": query, "resultType": "core", "pageSize": 1000, "format": "json"})
            search_path.write_bytes(get(f"{EPMC}/search?{params}"))
            time.sleep(1)
        results = json.loads(search_path.read_text(encoding="utf-8"))["resultList"]["result"]
        results = [r for r in results if r.get("pmcid") and (r.get("license") or "").lower() in ("cc by", "cc0")]
        results.sort(key=lambda r: sha(r["pmcid"]))
        journals, kept = collections.Counter(), 0
        for meta in results:
            if kept >= per_year:
                break
            journal = ((meta.get("journalInfo") or {}).get("journal") or {}).get("title") or "?"
            if journals[journal] >= per_journal:
                continue
            path = raw / "articles" / f"{meta['pmcid']}.xml"
            info_path = raw / "articles" / f"{meta['pmcid']}.json"
            if not path.exists():
                try:
                    info, content = fetch_pmc_article(meta["pmcid"])
                except (urllib.error.URLError, TimeoutError, ValueError) as error:
                    failures.append({"pmcid": meta["pmcid"], "error": str(error)[:200]})
                    continue
                info_path.write_text(json.dumps(info), encoding="utf-8")
                path.write_bytes(content)
            row, _ = dd.pmc_row(meta, path.read_bytes(), today(), json.loads(info_path.read_text(encoding="utf-8")))
            if row:
                journals[journal] += 1
                kept += 1
                selected.append(meta)
        print(f"pmc {year} {start}..{end}: {len(results)} licensed results, {kept} articles kept", flush=True)
    meta = {"source": f"search: {EPMC}; articles and licence codes: {PMC_BUCKET} (NCBI PMC Open Access)", "years": PMC_YEARS, "per_year": per_year, "per_journal": per_journal,
            "retrieved": today(), "failed_downloads": failures, "selected": selected}
    (raw / "fetch.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


def fetch_pmc_article(pmcid):
    """Metadata and JATS XML from the NCBI PMC Open Access bucket; checks the published MD5."""
    for version in (1, 2, 3, 4):
        try:
            info = json.loads(get(f"{PMC_BUCKET}/{pmcid}.{version}/{pmcid}.{version}.json", attempts=2, pause=2))
        except urllib.error.HTTPError as error:
            if error.code in (403, 404):
                continue
            raise
        xml_url = info.get("xml_url") or ""
        if not xml_url.startswith("s3://pmc-oa-opendata/"):
            raise ValueError("no XML in the open-access bucket")
        key, _, query = xml_url[len("s3://pmc-oa-opendata/"):].partition("?")
        content = get(f"{PMC_BUCKET}/{key}", attempts=3, pause=2)
        expected = urllib.parse.parse_qs(query).get("md5", [None])[0]
        if expected and hashlib.md5(content).hexdigest() != expected:
            raise ValueError("MD5 mismatch")
        return info, content
    raise ValueError("not in the PMC open-access bucket")


def pmc_rows(data):
    raw = data / "raw" / "pmc"
    if not (raw / "fetch.json").exists():
        return [], collections.Counter()
    fetch = json.loads((raw / "fetch.json").read_text(encoding="utf-8"))
    rows, rejected = [], collections.Counter()
    for meta in fetch["selected"]:
        article = raw / "articles" / meta["pmcid"]
        info = json.loads(article.with_suffix(".json").read_text(encoding="utf-8"))
        row, reason = dd.pmc_row(meta, article.with_suffix(".xml").read_bytes(), fetch["retrieved"], info)
        if row:
            rows.append(row)
        else:
            rejected[reason] += 1
    return rows, rejected


def build(data, per_window):
    arxiv, arxiv_rejected = arxiv_rows(data, per_window)
    pmc, pmc_rejected = pmc_rows(data)
    rows = sorted(arxiv, key=lambda r: r["id"]) + sorted(pmc, key=lambda r: r["id"])
    kept, dedup = dd.deduplicate(rows)
    pool = data / "pool"
    pool.mkdir(parents=True, exist_ok=True)
    content = dd.jsonl_text(kept)
    (pool / "human.jsonl").write_text(content, encoding="utf-8", newline="\n")
    count = lambda key: dict(sorted(collections.Counter(r[key] for r in kept).items()))
    manifest = {
        "built": today(), "cutoff": f"dated before {dd.CUTOFF}", "human_jsonl_sha256": sha(content),
        "items": len(kept), "words": sum(r["words"] for r in kept),
        "by_source": count("source"), "by_licence": count("licence"), "by_area": count("area"),
        "by_year": dict(sorted(collections.Counter(r["date"][:4] for r in kept).items())),
        "rejected": {"arxiv": dict(arxiv_rejected), "pmc": dict(pmc_rejected)},
        "deduplication": dedup,
        "filters": ["English prose check (function-word share, non-ASCII letters)", "no LaTeX or markup",
                    "arXiv abstracts 80-400 words; PMC paragraphs 60-350 words from introduction, background, "
                    "discussion or conclusion sections, 2-6 per article, at least 250 words",
                    "arXiv: OAI datestamp, first version and last version all before the cutoff",
                    "PMC: Europe PMC licence 'cc by' or 'cc0', no conflicting licence in the article XML",
                    "near duplicates: 5-word shingle Jaccard >= 0.5 (MinHash LSH), first kept"],
        "licence_notes": {
            "CC0-1.0": "No conditions. arXiv says descriptive metadata, including titles and abstracts, is CC0.",
            "CC-BY": "Attribution required when text is shared: each PMC item keeps its citation in 'attribution'."},
        "use": "Detector training and evaluation. Never mixed with student uploads.",
    }
    (pool / "MANIFEST.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k not in ("filters", "licence_notes")}
                     | {"deduplication": {k: v for k, v in dedup.items() if k != "examples"}}, indent=1))


PERSUADE_SOURCE = {
    "dataset": "PERSUADE 2.0 corpus (training-set CSV with full essays and writer information)",
    "url": "https://github.com/scrosseye/persuade_corpus_2.0",
    "download": "https://drive.google.com/file/d/13phHyDzIsb0MHyJr6q-B-qIa9P2tM135 (linked from the README)",
    "licence": "CC-BY-4.0",
    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
    "licence_evidence": ["Repository README: 'The data is provided under Creative Commons Attribution 4.0 "
                         "International License (CC BY 4.0).'",
                         "Zenodo record 8221504 (paper preprint): license cc-by-4.0"],
    "writers": "US students in grades 6-12, 2010-2020 (before ChatGPT); 15 persuasive-essay prompts",
    "use": "Evaluation only: false alarms on student writing, learners and non-learners compared. "
           "Never training or threshold choice. Sealed in the detector test set.",
}


def seal_persuade(data, path):
    import csv
    csv.field_size_limit(2**31 - 1)
    with open(path, encoding="utf-8", newline="") as handle:
        records, counts = dd.persuade_records(csv.DictReader(handle))
    manifest = dict(PERSUADE_SOURCE, attribution=dd.PERSUADE_CITATION, file=path.name,
                    file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), built=today(), counts=counts,
                    selection="every essay marked ell_status Yes, plus the same number of ell_status No essays "
                              "chosen by a SHA-256 hash; essays with unknown status or under 100 words left out")
    (path.parent.parent / "MANIFEST.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    sealed = dd.seal_human_set(data, records, "persuade", "PERSUADE 2.0, CC BY 4.0, evaluation only")
    print(json.dumps({"counts": counts, "sealed": sealed["added"][-1]}, indent=1))


def status(data):
    out = {}
    for name in ("train", "validation"):
        rows = dd.load_split(data, name)
        out[name] = dict(collections.Counter(f"{r['family']}/{r['variant']}" for r in rows))
    manifest = dd.verify_sealed(data)
    out["test"] = {"sealed_files": manifest["files"], "counts": manifest["counts"], "added": manifest["added"],
                   "opened": (data / "test" / "OPENED.json").exists()}
    print(json.dumps(out, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["fetch-arxiv", "fetch-pmc", "build", "split", "seal-ai", "seal-students", "seal-persuade", "status"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--data", type=Path, default=ROOT / "datasets" / "detector-v2")
    parser.add_argument("--per-window", type=int, default=50, help="arXiv abstracts kept per set and year")
    parser.add_argument("--pmc-per-year", type=int, default=60)
    parser.add_argument("--pmc-per-journal", type=int, default=6)
    args = parser.parse_args()
    data = args.data.resolve()
    data.mkdir(parents=True, exist_ok=True)
    if args.command == "fetch-arxiv":
        fetch_arxiv(data, args.per_window)
    elif args.command == "fetch-pmc":
        fetch_pmc(data, args.pmc_per_year, args.pmc_per_journal)
    elif args.command == "build":
        build(data, args.per_window)
    elif args.command == "split":
        rows = dd.read_jsonl(data / "pool" / "human.jsonl")
        splits, manifest = dd.write_splits(data, rows)
        summary = collections.Counter((v["split"], v["reason"]) for v in splits.values())
        print(json.dumps({"groups": {f"{s}/{r}": n for (s, r), n in sorted(summary.items())},
                          "sealed": manifest["files"], "test": manifest["counts"]}, indent=1))
    elif args.command == "seal-ai":
        if len(args.args) != 2:
            parser.error("seal-ai needs FILE LABEL")
        manifest = dd.seal_generated(data, dd.read_jsonl(args.args[0]), args.args[1])
        print(json.dumps(manifest["added"][-1], indent=1))
    elif args.command == "seal-students":
        if len(args.args) != 2:
            parser.error("seal-students needs DIR LABEL")
        folder = Path(args.args[0])
        consent = {r["code"]: r["status"] for r in dd.read_jsonl(folder / "consent.jsonl")}
        manifest = dd.seal_students(data, dd.read_jsonl(folder / "texts.jsonl"), consent, args.args[1])
        print(json.dumps(manifest["added"][-1], indent=1))
    elif args.command == "seal-persuade":
        if len(args.args) != 1:
            parser.error("seal-persuade needs the PERSUADE 2.0 CSV path")
        seal_persuade(data, Path(args.args[0]))
    else:
        status(data)


if __name__ == "__main__":
    main()
