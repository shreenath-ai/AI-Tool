"""Fit the short-abstract detector v2 baseline. No test access or deployment."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import subprocess
import warnings

import numpy as np
from scipy.sparse import hstack
import sklearn
from sklearn.exceptions import ConvergenceWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab import detector_data as dd  # noqa: E402
from writinglab.detector import Detector  # noqa: E402
from writinglab.text import sha  # noqa: E402
from scripts.generate_detector import MODEL, WEIGHTS  # noqa: E402


def paired_rows(rows):
    """Match topics across labels. Ignore human-only groups in this small pilot."""
    human = {r["group"]: r for r in rows if r["label"] == 0}
    generated = [r for r in rows if r["label"] == 1]
    if not generated:
        raise ValueError("No generated examples")
    topics = {r["group"] for r in generated}
    for r in generated:
        source = human.get(r["group"])
        if (not source or source["source"] != "arxiv" or source["licence"] != "CC0-1.0"
                or sha(source["text"]) != r.get("source_sha256") or source["id"] != r.get("human_id")
                or r["family"] != "qwen" or r.get("weights_sha256") != WEIGHTS
                or r["model"] != MODEL or r["model_licence"] != "Apache-2.0"
                or sha(r["text"]) != r.get("output_sha256")):
            raise ValueError("Unverified row or missing human pair")
    result = sorted([human[g] for g in topics] + generated, key=lambda x: x["id"])
    if len({r["id"] for r in result}) != len(result):
        raise ValueError("Repeated row ID")
    return result


def examples(rows):
    # Each topic has weight one per class, regardless of variant count or length.
    counts = Counter((r["group"], r["label"]) for r in rows)
    for row in rows:
        parts = dd.eligible_passages(row["text"])
        if not parts:
            raise ValueError("An example has no eligible passage")
        for passage in parts:
            yield passage, row["label"], 1 / (counts[row["group"], row["label"]] * len(parts))


def train(root, output):
    if output.exists():
        raise FileExistsError("Use a new model folder. Existing artifacts are immutable.")
    train_rows = paired_rows(dd.load_split(root, "train"))
    validation = dd.load_split(root, "validation")
    paired_rows(validation)  # Integrity check only. Evaluation uses the whole validation set.
    if {r["group"] for r in train_rows} & {r["group"] for r in validation}:
        raise ValueError("Topic leakage between train and validation")
    if dd.leaking_rows(validation, train_rows):
        raise ValueError("Duplicate or near-duplicate across development splits")
    texts, labels, weights = zip(*examples(train_rows))
    specs = [dict(analyzer=unit, ngram_range=lengths, max_features=18000,
                  min_df=2, sublinear_tf=True) for unit, lengths in (("word", (1, 2)), ("char", (3, 5)))]
    vectors = [TfidfVectorizer(**spec) for spec in specs]
    matrix = hstack([v.fit_transform(texts) for v in vectors]).tocsr()
    fit = LogisticRegression(C=1.0, max_iter=500, random_state=42)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        fit.fit(matrix, labels, sample_weight=np.asarray(weights))
    output.mkdir(parents=True, exist_ok=False)
    features = [{"params": spec, "vocabulary": {t: int(i) for t, i in v.vocabulary_.items()}}
                for spec, v in zip(specs, vectors)]
    (output / "features.json").write_text(json.dumps(features, sort_keys=True), encoding="utf-8")
    np.savez_compressed(output / "weights.npz", coef=fit.coef_, intercept=fit.intercept_,
                        **{f"idf_{i}": v.idf_ for i, v in enumerate(vectors)})
    weight_hash = dd.file_sha(output / "weights.npz")
    manifest = dict(id="tfidf-logistic-v2-pilot", version=weight_hash[:12], weights_sha256=weight_hash,
                    features_sha256=dd.file_sha(output / "features.json"), protocol=dd.PROTOCOL,
                    train_sha256=sha(dd.jsonl_text(train_rows)),
                    validation_sha256=sha(dd.jsonl_text(sorted(validation, key=lambda r: r["id"]))),
                    seed=42, sklearn=sklearn.__version__, fit=fit.get_params(), model=MODEL,
                    train_topics=len({r["group"] for r in train_rows}), passages=len(texts),
                    documents=Counter(r["variant"] for r in train_rows), status="local_research_only",
                    commercial_clearance=False, public_flags_enabled=False, calibrated=False,
                    limitations=["Short academic abstracts and one generator family only.",
                                 "Performance on ChatGPT, Claude and Gemini text is unknown.",
                                 "No final or student evaluation. Do not infer authorship."])
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    reloaded = Detector(output)
    np.testing.assert_allclose(reloaded.score(texts), fit.predict_proba(matrix)[:, 1], atol=1e-10)
    return manifest


def validate(root, output):
    """Use only the official validation selector, then verify the pinned artifact."""
    path = output / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if "passage_threshold" in manifest:
        raise ValueError("This candidate already has a threshold")
    rows = sorted(dd.load_split(root, "validation"), key=lambda r: r["id"])
    if manifest["validation_sha256"] != sha(dd.jsonl_text(rows)):
        raise ValueError("Validation data changed since fitting")
    command = [sys.executable, str(ROOT / "scripts/eval_detector.py"), "--data", str(root),
               "--model", str(output), "--split", "validation", "--choose-threshold"]
    report_path = output / "validation-report.json"

    def evaluate():
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        return json.loads(report_path.read_text(encoding="utf-8"))

    report = evaluate()
    if not 0 <= report["threshold"] <= 1 or report["target_false_alarm_rate"] != 0.01:
        raise ValueError("Invalid validation operating point")
    if report["split"] != "validation" or not report["gate"]["false_alarm_point_estimate_ok"]:
        raise ValueError("Validation target not met")
    manifest["passage_threshold"] = report["threshold"]
    manifest["threshold_source"] = report["threshold_source"]
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    # The fingerprint covers the manifest. Reproduce the same result with the
    # frozen manifest so the saved validation report names the correct model.
    frozen = evaluate()
    if frozen != {**report, "model_fingerprint": frozen["model_fingerprint"]}:
        raise ValueError("Validation was not reproducible")
    return frozen


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--validate", action="store_true", help="Run the official validation-only selector")
    args = parser.parse_args()
    print(json.dumps(train(args.data, args.model), indent=2))
    if args.validate:
        print(json.dumps(validate(args.data, args.model), indent=2))
