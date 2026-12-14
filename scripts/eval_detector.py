"""Evaluate a detector v2 model on validation, or ONCE on the sealed test set.

Validation (as often as needed, and the only place to choose a threshold):
  python scripts/eval_detector.py --model models/detector-v2 --split validation --choose-threshold

Final, one time, after the model and its threshold are frozen in the model manifest:
  python scripts/eval_detector.py --model models/detector-v2 --split test --final

The test threshold comes from "passage_threshold" in the model's manifest.json. The first final
run records the model fingerprint and threshold in test/OPENED.json; any other model or threshold
is refused after that. A new model needs a new test set.

--scorer names a class "module:Class" built as Class(model_folder) with a .score(texts) method.
The default is the current TF-IDF detector (writinglab.detector:Detector).
"""
import argparse
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab import detector_data as dd  # noqa: E402
from writinglab import detector_metrics as dm  # noqa: E402
from writinglab.text import sha  # noqa: E402

REPORTS = ("validation-report.json", "final-test-report.json")


def fingerprint(folder):
    """SHA-256 over every file in the model folder except reports."""
    files = sorted(p for p in Path(folder).rglob("*") if p.is_file() and p.name not in REPORTS)
    if not files:
        raise ValueError(f"No model files in {folder}")
    return sha("\n".join(f"{p.relative_to(folder).as_posix()} {sha(p.read_bytes())}" for p in files))


def code_fingerprint(spec):
    """SHA-256 over the evaluation code and the scorer's module, so a final re-run cannot swap them."""
    module = importlib.import_module(spec.partition(":")[0])
    files = [Path(__file__), Path(dm.__file__), Path(dd.__file__), Path(module.__file__)]
    return sha("\n".join(f"{f.name} {sha(f.read_bytes())}" for f in sorted(set(files))))


def load_scorer(spec, folder):
    module, _, name = spec.partition(":")
    return getattr(importlib.import_module(module), name)(folder)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=ROOT / "datasets" / "detector-v2")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--scorer", default="writinglab.detector:Detector")
    parser.add_argument("--split", choices=["validation", "test"], required=True)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--choose-threshold", action="store_true", help="validation only")
    parser.add_argument("--target", type=float, default=0.01, help="false-alarm target for choosing the threshold")
    parser.add_argument("--final", action="store_true", help="required to open the sealed test set")
    parser.add_argument("--students", type=Path, default=ROOT / "datasets" / "student-eval",
                        help="folder with consent.jsonl; sealed student texts whose consent is withdrawn are skipped")
    args = parser.parse_args(argv)
    model = args.model.resolve()
    manifest = json.loads((model / "manifest.json").read_text(encoding="utf-8"))
    print_id = fingerprint(model)

    if args.split == "test":
        if not args.final:
            parser.error("The test set is sealed. Add --final only for the one-time final evaluation.")
        if args.threshold is not None or args.choose_threshold:
            parser.error("On the test set the threshold must come from the model manifest (chosen on validation).")
        threshold = manifest.get("passage_threshold")
        if not isinstance(threshold, (int, float)):
            parser.error("Set passage_threshold in the model manifest (chosen on validation) before the final run.")
        # Every check runs before the one-time marker is written, so a failure cannot use up the test.
        sealed_files = dd.verify_sealed(args.data)["files"]
        consent_path = args.students / "consent.jsonl"
        has_students = any(name.startswith("students-") for name in sealed_files)
        if has_students and not consent_path.exists():
            parser.error(f"Sealed student texts need {consent_path} to skip withdrawn consent; pass --students")
        scorer = load_scorer(args.scorer, model)
        binding = {"code_fingerprint": code_fingerprint(args.scorer), "scorer": args.scorer, "target": args.target,
                   "consent_sha256": dd.file_sha(consent_path) if consent_path.exists() else None}
        rows, sealed = dd.open_sealed_test(args.data, print_id, float(threshold), binding=binding)
        consent = {r["code"]: r["status"] for r in dd.read_jsonl(consent_path)} if consent_path.exists() else {}
        before = len(rows)
        rows = dd.without_withdrawn(rows, consent)
        withdrawn = before - len(rows)
    else:
        if args.final:
            parser.error("--final is only for the test split")
        rows, sealed, withdrawn = dd.load_split(args.data, "validation"), None, 0
        threshold = args.threshold if args.threshold is not None else manifest.get("passage_threshold")
        scorer = load_scorer(args.scorer, model)

    scored = dm.score_rows(rows, scorer.score)
    if args.choose_threshold:
        threshold = dm.choose_threshold([i for i in scored if i["label"] == 0], args.target)
    if threshold is None:
        parser.error("Give --threshold or --choose-threshold")
    report = dm.evaluate(scored, float(threshold), args.target)
    report.update({"split": args.split, "model_fingerprint": print_id, "scorer": args.scorer,
                   "threshold_source": "chosen on validation" if args.choose_threshold else
                   ("model manifest" if args.threshold is None else "command line")})
    if sealed:
        report["sealed_test"] = {"protocol": sealed["protocol"], "files": sealed["files"],
                                 "student_texts_skipped_withdrawn": withdrawn}
    name = "final-test-report.json" if args.split == "test" else "validation-report.json"
    (model / name).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
