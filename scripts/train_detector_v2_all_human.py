"""Detector v2 pilot B: like Codex's baseline (scripts/train_detector_v2.py on codex/detector-generation),
but it also learns from every human training document, not only the topics that have AI pairs.

Human and AI weights are balanced per class: each class adds up to the same total weight, and each
document counts once however many passages it has. Uses only the train split; the threshold is chosen
on validation by scripts/eval_detector.py. Never reads the sealed test set.

  python scripts/train_detector_v2_all_human.py --data D:\\Codex\\WritingLab\\datasets\\detector-v2 --model D:\\Codex\\WritingLab\\models\\detector-v2-pilot-2 --validate
"""
import argparse
import json
import subprocess
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import sklearn
from scipy.sparse import hstack
from sklearn.exceptions import ConvergenceWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab import detector_data as dd  # noqa: E402
from writinglab.detector import Detector  # noqa: E402
from writinglab.text import sha  # noqa: E402

SPECS = [dict(analyzer="word", ngram_range=(1, 2), max_features=18000, min_df=2, sublinear_tf=True),
         dict(analyzer="char", ngram_range=(3, 5), max_features=18000, min_df=2, sublinear_tf=True)]


def weighted_passages(rows):
    """(passage, label, weight): every document weighs 1/len(its class); its passages share that weight."""
    per_class = Counter(r["label"] for r in rows)
    if len(per_class) != 2:
        raise ValueError("Training needs human and AI documents")
    for row in rows:
        parts = dd.eligible_passages(row["text"])
        for passage in parts:
            yield passage, row["label"], 1 / (per_class[row["label"]] * len(parts))


def train(root, output, seed=42):
    if output.exists():
        raise FileExistsError("Use a new model folder; model folders are never overwritten")
    rows = sorted(dd.load_split(root, "train"), key=lambda r: r["id"])
    validation = dd.load_split(root, "validation")
    if {r["group"] for r in rows} & {r["group"] for r in validation}:
        raise ValueError("Group shared between train and validation")
    held_out = dd.splits_of(root)["config"]["held_out_family"]
    if any(r.get("family") == held_out for r in rows + validation):
        raise ValueError(f"The held-out family {held_out!r} must never be used outside the test set")
    if dd.leaking_rows(validation, rows):
        raise ValueError("Duplicate or near-duplicate across train and validation")
    texts, labels, weights = zip(*weighted_passages(rows))
    vectors = [TfidfVectorizer(**spec) for spec in SPECS]
    matrix = hstack([v.fit_transform(texts) for v in vectors]).tocsr()
    fit = LogisticRegression(C=1.0, max_iter=1000, random_state=seed)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        # Scale weights so they sum to the number of passages; this keeps C comparable to unweighted fits.
        w = np.asarray(weights) * len(weights) / sum(weights)
        fit.fit(matrix, labels, sample_weight=w)
    output.mkdir(parents=True)
    features = [{"params": spec, "vocabulary": {t: int(i) for t, i in v.vocabulary_.items()}}
                for spec, v in zip(SPECS, vectors)]
    (output / "features.json").write_text(json.dumps(features, sort_keys=True), encoding="utf-8")
    np.savez_compressed(output / "weights.npz", coef=fit.coef_, intercept=fit.intercept_,
                        **{f"idf_{i}": v.idf_ for i, v in enumerate(vectors)})
    weights_hash = dd.file_sha(output / "weights.npz")
    manifest = {
        "id": "tfidf-logistic-v2-pilot-all-human", "version": weights_hash[:12], "weights_sha256": weights_hash,
        "features_sha256": dd.file_sha(output / "features.json"), "protocol": dd.PROTOCOL,
        "train_sha256": sha(dd.jsonl_text(rows)), "seed": seed, "sklearn": sklearn.__version__,
        "documents": {f"{k[0]}/{k[1]}": n for k, n in sorted(Counter((r["family"], r["variant"]) for r in rows).items())},
        "sources": dict(Counter(r["source"] for r in rows if r["label"] == 0)), "passages": len(texts),
        "status": "local_research_only", "public_flags_enabled": False, "calibrated": False,
        "limitations": ["One open-weight generator family (Qwen2.5-1.5B) in training.",
                        "Results on ChatGPT, Claude and Gemini text are unknown.",
                        "Passage scores are not authorship probabilities."]}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    reloaded = Detector(output)
    np.testing.assert_allclose(reloaded.score(list(texts[:50])), fit.predict_proba(matrix[:50])[:, 1], atol=1e-10)
    return manifest


def validate(root, output):
    """Choose the threshold on validation, write it into the manifest, then save the frozen model's report."""
    path = output / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if "passage_threshold" in manifest:
        raise ValueError("This model already has a threshold")
    base = [sys.executable, str(ROOT / "scripts" / "eval_detector.py"), "--data", str(root), "--model", str(output),
            "--split", "validation"]
    subprocess.run(base + ["--choose-threshold"], check=True, stdout=subprocess.DEVNULL)
    chosen = json.loads((output / "validation-report.json").read_text(encoding="utf-8"))
    manifest["passage_threshold"] = chosen["threshold"]
    manifest["threshold_source"] = "chosen on validation: lowest threshold with <=1% false alarms per passage and per document"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    subprocess.run(base, check=True, stdout=subprocess.DEVNULL)
    frozen = json.loads((output / "validation-report.json").read_text(encoding="utf-8"))
    if frozen["threshold"] != chosen["threshold"]:
        raise ValueError("Frozen validation report does not use the chosen threshold")
    return frozen


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    print(json.dumps(train(args.data, args.model), indent=2))
    if args.validate:
        report = validate(args.data, args.model)
        print(json.dumps({k: report[k] for k in ("threshold", "human_false_alarms", "recall_by_family_and_variant",
                                                 "passage_auroc", "gate")}, indent=1))
