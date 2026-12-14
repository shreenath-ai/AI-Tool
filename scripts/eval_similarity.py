"""Measure similarity as copied passages are edited, and false matches between independent texts. Offline, no model.

Edited copies come from the committed synthetic fixture (random words) and from short written passages
(tests/fixtures/similarity_reorder.jsonl), each with a hand-written version whose clauses are moved. False matches use
the committed same-topic fixtures and, when present, the local research sample in datasets/raid-sample.jsonl or
$WRITINGLAB_RAID (gitignored; skipped in CI).
"""
import json
import os
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab.similarity import compare  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "similarity_edits.jsonl"
INDEPENDENT = ROOT / "tests" / "fixtures" / "similarity_independent.jsonl"
INDEPENDENT_2 = ROOT / "tests" / "fixtures" / "similarity_independent_2.jsonl"
REORDER = ROOT / "tests" / "fixtures" / "similarity_reorder.jsonl"
MOVED_REWORDED = ROOT / "tests" / "fixtures" / "similarity_moved_reworded.jsonl"
FILLERS = ("broadly", "notably", "markedly", "plainly", "largely", "chiefly", "fairly", "quietly")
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


def replace_every(text, every):
    """Replace every Nth word with a filler word that the passages never use."""
    words = text.split()
    return " ".join(FILLERS[i % len(FILLERS)] if (i + 1) % every == 0 else w for i, w in enumerate(words))


def swap_neighbours(text, every=4):
    words = text.split()
    for i in range(0, len(words) - 1, every):
        words[i], words[i + 1] = words[i + 1], words[i]
    return " ".join(words)


def reverse_sentences(text):
    return " ".join(reversed(re.split(r"(?<=[.!?])\s+", text.strip())))


EDITS = {
    "unedited copy": lambda row: row["source"],
    "every 3rd word changed": lambda row: replace_every(row["source"], 3),
    "every 2nd word changed": lambda row: replace_every(row["source"], 2),
    "neighbouring words swapped": lambda row: swap_neighbours(row["source"]),
    "sentence order reversed": lambda row: reverse_sentences(row["source"]),
    "clauses moved (hand-written)": lambda row: row["reordered"],
    "clauses moved + every 4th word": lambda row: replace_every(row["reordered"], 4),
    "clauses moved + every 3rd word": lambda row: replace_every(row["reordered"], 3),
    "sentences reversed + every 3rd word": lambda row: replace_every(reverse_sentences(row["source"]), 3),
}


def evaluate_passages(rows):
    """Match coverage of each edited passage against its source. The whole passage is copied, so 100% is ideal."""
    table = []
    for name, edit in EDITS.items():
        scores = [compare(edit(row), [{"id": "source", "text": row["source"]}])["match_coverage"] for row in rows]
        table.append({"edit": name, "passages": len(scores), "mean_match_coverage": sum(scores) / len(scores),
                      "min_match_coverage": min(scores)})
    return table


def evaluate_moved_reworded(rows):
    """Hand-written copies with clauses moved and some words changed. 'dev' passages were studied while changing the
    method; 'heldout' passages were scored only before and after."""
    table = []
    for split in ("dev", "heldout"):
        scores = [compare(r["document"], [{"id": "source", "text": r["source"]}])["match_coverage"]
                  for r in rows if r["split"] == split]
        table.append({"split": split, "passages": len(scores), "mean_match_coverage": sum(scores) / len(scores),
                      "min_match_coverage": min(scores)})
    return table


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


def raid_long_pairs(per_document=10, versions=3):
    """Long documents: the human texts of 10 titles joined, against model texts for the same 10 titles in the same order."""
    rows = [json.loads(line) for line in RAID.read_text(encoding="utf-8").splitlines() if line.strip()]
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(row)
    pairs = []
    for domain in sorted({row["domain"] for row in rows}):
        usable = [g for g in groups.values() if g[0]["domain"] == domain
                  and any(r["label"] == 0 for r in g) and any(r["label"] == 1 for r in g)]
        for k in range(0, len(usable) - per_document + 1, per_document):
            chunk = usable[k:k + per_document]
            human = " ".join(next(r for r in g if r["label"] == 0)["text"] for g in chunk)
            for version in range(versions):
                models = [[r for r in g if r["label"] == 1] for g in chunk]
                pairs.append((human, " ".join(m[version % len(m)]["text"] for m in models)))
    return pairs


def main():
    report = evaluate(load())
    reorder = load(REORDER)
    report["written_passages"] = evaluate_passages(reorder)
    moved = load(MOVED_REWORDED)
    report["moved_and_reworded"] = evaluate_moved_reworded(moved)
    second = load(INDEPENDENT_2)
    report["false_matches"] = {
        "same_topic_fixture": false_matches([(r["document"], r["source"]) for r in load(INDEPENDENT)]),
        "same_topic_fixture_2": false_matches([(r["document"], r["source"]) for r in second]),
        "fixture_2_every_document_vs_every_source": false_matches(
            [(r["document"], s["source"]) for r in second for s in reorder]),
        "moved_reworded_fixture_every_independent_vs_every_source": false_matches(
            [(r["independent"], s["source"]) for r in moved for s in moved]),
    }
    if RAID.exists():
        same_title, different = raid_pairs()
        report["false_matches"]["local_raid_same_title_human_vs_model"] = false_matches(same_title)
        report["false_matches"]["local_raid_different_titles_same_domain"] = false_matches(different)
        report["false_matches"]["local_raid_long_10_titles_joined"] = false_matches(raid_long_pairs())
    out = ROOT / "runtime" / "verification" / "similarity_eval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{'edit every':>10} {'quoted':>7} {'exact %':>8} {'match %':>8} {'jaccard':>8}")
    for row in report["by_edit_density"]:
        print(f"{row['edit_every'] or 'none':>10} {str(row['quoted']):>7} {row['mean_exact_coverage']:8.1f} "
              f"{row['mean_match_coverage']:8.1f} {row['mean_jaccard']:8.2f}")
    print(f"\nWritten passages ({len(reorder)}), whole passage copied then edited")
    print(f"{'edit':>36} {'mean match %':>13} {'lowest %':>9}")
    for row in report["written_passages"]:
        print(f"{row['edit']:>36} {row['mean_match_coverage']:13.1f} {row['min_match_coverage']:9.1f}")
    print("\nHand-written copies with clauses moved and words changed")
    for row in report["moved_and_reworded"]:
        print(f"{row['split']:>36} {row['mean_match_coverage']:13.1f} {row['min_match_coverage']:9.1f}")
    print("\nFalse matches between independently written texts")
    for name, row in report["false_matches"].items():
        print(f"{name:>42}: {row['with_any_match']}/{row['pairs']} pairs matched, max {row['max_match_coverage']:.1f}%")


if __name__ == "__main__":
    main()
