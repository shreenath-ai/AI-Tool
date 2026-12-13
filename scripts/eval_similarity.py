"""Measure similarity as copied passages are edited, and false matches between independent texts. Offline, no model.

Edited copies come from the committed synthetic fixture. False matches use the committed same-topic fixture and,
when present, the local research sample in datasets/raid-sample.jsonl or $WRITINGLAB_RAID (gitignored; skipped in CI).
"""
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab.similarity import compare  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "similarity_edits.jsonl"
INDEPENDENT = ROOT / "tests" / "fixtures" / "similarity_independent.jsonl"
RAID = Path(os.environ.get("WRITINGLAB_RAID", ROOT / "datasets" / "raid-sample.jsonl"))


def load(path=FIXTURE):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(rows):
    groups = defaultdict(list)
    version = None
    for row in rows:
        result = compare(row["document"], [{"id": "source", "text": row["source"]}])
        version = result["configuration"]["near"]["version"]
        groups[(row["edit_every"], row["quoted"])].append(
            (result["coverage"], result["match_coverage"], result["breakdown"]["cited_quotation_words"] > 0,
             result["sources"][0]["jaccard"]))
    table = [{"edit_every": every, "quoted": quoted, "passages": len(values),
              "mean_exact_coverage": sum(v[0] for v in values) / len(values),
              "mean_match_coverage": sum(v[1] for v in values) / len(values),
              "cited_quotation_found": sum(v[2] for v in values),
              "mean_jaccard": sum(v[3] for v in values) / len(values)}
             for (every, quoted), values in sorted(groups.items(), key=lambda item: (item[0][1], item[0][0]))]
    return {"similarity_version": version, "by_edit_density": table,
            "note": "Synthetic passages. edit_every=0 means an unedited copy; N means every Nth word replaced. "
                    "Quoted rows are cited quotations, which match coverage leaves out."}


def false_matches(pairs):
    scores = [compare(a, [{"id": "source", "text": b}])["match_coverage"] for a, b in pairs]
    return {"pairs": len(scores), "with_any_match": sum(s > 0 for s in scores),
            "mean_match_coverage": sum(scores) / len(scores) if scores else None, "max_match_coverage": max(scores, default=None)}


def raid_pairs(seed=7, unrelated=300):
    """Same title written by a person and by models; plus random same-domain pairs from different titles."""
    rows = [json.loads(line) for line in RAID.read_text(encoding="utf-8").splitlines() if line.strip()]
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(row)
    same_title = [(h["text"], other["text"]) for group in groups.values() for h in group if h["label"] == 0
                  for other in group if other["label"] == 1]
    humans = [row for row in rows if row["label"] == 0]
    rng = random.Random(seed)
    different = []
    while len(different) < unrelated and len(humans) > 1:
        a, b = rng.sample(humans, 2)
        if a["group"] != b["group"] and a["domain"] == b["domain"]:
            different.append((a["text"], b["text"]))
    return same_title, different


def main():
    report = evaluate(load())
    report["false_matches"] = {"same_topic_fixture": false_matches([(r["document"], r["source"]) for r in load(INDEPENDENT)])}
    if RAID.exists():
        same_title, different = raid_pairs()
        report["false_matches"]["local_raid_same_title_human_vs_model"] = false_matches(same_title)
        report["false_matches"]["local_raid_different_titles_same_domain"] = false_matches(different)
    out = ROOT / "runtime" / "verification" / "similarity_eval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{'edit every':>10} {'quoted':>7} {'exact %':>8} {'match %':>8} {'jaccard':>8}")
    for row in report["by_edit_density"]:
        print(f"{row['edit_every'] or 'none':>10} {str(row['quoted']):>7} {row['mean_exact_coverage']:8.1f} "
              f"{row['mean_match_coverage']:8.1f} {row['mean_jaccard']:8.2f}")
    print("\nFalse matches between independently written texts")
    for name, row in report["false_matches"].items():
        print(f"{name:>42}: {row['with_any_match']}/{row['pairs']} pairs matched, max {row['max_match_coverage']:.1f}%")


if __name__ == "__main__":
    main()
