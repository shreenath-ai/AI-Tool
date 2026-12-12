"""Measure exact-match coverage as copied passages are edited. Offline, no model."""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab.similarity import compare  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "similarity_edits.jsonl"


def load(path=FIXTURE):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(rows):
    groups = defaultdict(list)
    version = None
    for row in rows:
        result = compare(row["document"], [{"id": "source", "text": row["source"]}])
        version = result["configuration"]["version"]
        groups[(row["edit_every"], row["quoted"])].append((result["coverage"], result["sources"][0]["jaccard"]))
    table = [{"edit_every": every, "quoted": quoted, "passages": len(values),
              "mean_coverage": sum(v[0] for v in values) / len(values),
              "mean_jaccard": sum(v[1] for v in values) / len(values)}
             for (every, quoted), values in sorted(groups.items(), key=lambda item: (item[0][1], item[0][0]))]
    return {"similarity_version": version, "by_edit_density": table,
            "note": "Synthetic passages. edit_every=0 means an unedited copy; N means every Nth word replaced. "
                    "Quoted rows are attributed quotations, which the current engine counts as matches."}


def main():
    report = evaluate(load())
    out = ROOT / "runtime" / "verification" / "similarity_eval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{'edit every':>10} {'quoted':>7} {'coverage %':>11} {'jaccard':>8}")
    for row in report["by_edit_density"]:
        print(f"{row['edit_every'] or 'none':>10} {str(row['quoted']):>7} {row['mean_coverage']:11.1f} {row['mean_jaccard']:8.2f}")


if __name__ == "__main__":
    main()
