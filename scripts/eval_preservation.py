"""Score preservation.check against seeded meaning errors and safe edits. Offline, no model."""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab.preservation import check  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "preservation_seeded.jsonl"


def load(path=FIXTURE):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(rows):
    errors = defaultdict(lambda: {"caught": 0, "seeded": 0, "missed_ids": []})
    controls = defaultdict(lambda: {"false_alarms": 0, "total": 0, "flagged_ids": []})
    for row in rows:
        result = check(row["original"], row["revised"])
        flagged = bool(result["changes"])
        if row["kind"] == "error":
            group = errors[row["category"]]
            group["seeded"] += 1
            group["caught"] += flagged
            if not flagged:
                group["missed_ids"].append(row["id"])
        else:
            group = controls[row["category"]]
            group["total"] += 1
            group["false_alarms"] += flagged
            if flagged:
                group["flagged_ids"].append(row["id"])
    return {"preservation_version": check("", "")["version"],
            "caught": sum(g["caught"] for g in errors.values()),
            "seeded": sum(g["seeded"] for g in errors.values()),
            "false_alarms": sum(g["false_alarms"] for g in controls.values()),
            "controls": sum(g["total"] for g in controls.values()),
            "errors_by_category": dict(errors), "controls_by_category": dict(controls),
            "note": "Synthetic single-sentence fixture. 'Caught' means any item change was listed, "
                    "not that the listed item explains the meaning error."}


def main():
    report = evaluate(load())
    out = ROOT / "runtime" / "verification" / "preservation_eval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Seeded errors caught: {report['caught']}/{report['seeded']}")
    for name, group in report["errors_by_category"].items():
        print(f"  {name:24} {group['caught']}/{group['seeded']}")
    print(f"False alarms on safe edits: {report['false_alarms']}/{report['controls']}")
    for name, group in report["controls_by_category"].items():
        print(f"  {name:24} {group['false_alarms']}/{group['total']}")


if __name__ == "__main__":
    main()
