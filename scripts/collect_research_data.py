"""Bounded RAID samples for LOCAL RESEARCH only, not a commercial rights clearance.
No beta uploads are read. Keep upstream source IDs together when splitting.
"""
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request
import time

ROOT = Path(__file__).resolve().parents[1]

def main():
    folder = ROOT / "datasets"
    folder.mkdir(exist_ok=True)
    output = folder / "raid-sample.jsonl"
    rows = {}
    for domain in ("abstracts", "news", "wiki"):
        for model in ("human", "gpt4", "mistral-chat", "cohere"):
            params = {"dataset": "liamdugan/raid", "config": "raid", "split": "train",
                      "where": f'"model"=\'{model}\' AND "attack"=\'none\' AND "domain"=\'{domain}\'',
                      "offset": 0, "length": 100}
            url = "https://datasets-server.huggingface.co/filter?" + urllib.parse.urlencode(params)
            cache = folder / f"{domain}-{model}.json"
            if cache.exists():
                data = json.loads(cache.read_text(encoding="utf-8"))
            else:
                for attempt in range(3):
                    try:
                        req = urllib.request.Request(url, headers={"User-Agent": "WritingLab-research/0.1"})
                        data = json.load(urllib.request.urlopen(req, timeout=90))
                        break
                    except Exception:
                        if attempt == 2:
                            raise
                        time.sleep(2)
                cache.write_text(json.dumps(data), encoding="utf-8")
            for record in data["rows"]:
                r = record["row"]
                text = r["generation"].strip()
                if 100 <= len(text.split()) <= 5000:
                    rows[r["id"]] = {"id": r["id"], "group": r["source_id"], "label": int(model != "human"),
                                     "model": model, "domain": domain, "text": text, "provenance": url,
                                     "usage": "local_research_only_pending_upstream_rights_review"}
            print(domain, model, "total unique", len(rows), flush=True)
    content = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows.values()) + "\n"
    output.write_text(content, encoding="utf-8")
    (folder / "provenance.json").write_text(json.dumps({
        "dataset": "liamdugan/raid", "dataset_card_license": "MIT", "sha256": hashlib.sha256(content.encode()).hexdigest(),
        "source_groups": len({r["group"] for r in rows.values()}), "examples": len(rows),
        "commercial_clearance": False,
        "limitations": ["Bounded non-random first-page samples; not representative of customers.",
                        "Original human source rights not independently cleared. Local research only.",
                        "Older generator families; cannot substantiate current frontier-model accuracy."]}, indent=2), encoding="utf-8")

if __name__ == "__main__":
    main()
