"""Grouped train/validation/test with one held-out generator. Numerical export."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, roc_auc_score
from scipy.sparse import hstack
from writinglab.text import sha, passages, tokens

def split(group):
    bucket = int(sha(group)[:8], 16) % 10
    return "test" if bucket < 2 else "validation" if bucket < 4 else "train"

def main():
    source = ROOT / "datasets" / "raid-sample.jsonl"
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    groups = {r["group"]: split(r["group"]) for r in rows}
    partitions = {key: [] for key in ("train", "validation", "test")}
    hashes = {}
    for r in rows:
        part = groups[r["group"]]
        # cohere is never seen in training/validation; test AI is exclusively cohere.
        if (part != "test" and r["model"] == "cohere") or (part == "test" and r["model"] not in ("human", "cohere")):
            continue
        canonical = " ".join(t["value"] for t in tokens(r["text"]))
        h = sha(canonical)
        if h in hashes:
            if hashes[h] != part:
                raise ValueError("Cross-split exact duplicate detected")
            continue
        hashes[h] = part
        partitions[part].append(r)
    if any(len({r["label"] for r in records}) < 2 for records in partitions.values()):
        raise ValueError("Each partition must contain both labels")
    def expand(records):
        result = []
        for r in records:
            chunks = [p for p in passages(r["text"]) if p["eligible"]]
            for p in chunks:
                result.append((r["text"][p["start"]:p["end"]], r["label"], 1 / len(chunks)))
        return result
    train = expand(partitions["train"])
    specs = [dict(analyzer="word", ngram_range=(1, 2), max_features=18000, min_df=2, sublinear_tf=True),
             dict(analyzer="char", ngram_range=(3, 5), max_features=18000, min_df=2, sublinear_tf=True)]
    vectors = [TfidfVectorizer(**p) for p in specs]
    X = hstack([v.fit_transform([r[0] for r in train]) for v in vectors]).tocsr()
    clf = LogisticRegression(C=1.0, max_iter=500, random_state=42, class_weight="balanced")
    clf.fit(X, [r[1] for r in train], sample_weight=np.array([r[2] for r in train]))
    def document_predictions(records):
        truth, probabilities = [], []
        for r in records:
            pp = [p for p in passages(r["text"]) if p["eligible"]]
            if not pp:
                continue
            matrix = hstack([v.transform([r["text"][p["start"]:p["end"]] for p in pp]) for v in vectors]).tocsr()
            value = np.average(clf.predict_proba(matrix)[:, 1], weights=[p["words"] for p in pp])
            truth.append(r["label"])
            probabilities.append(float(value))
        return np.array(truth), np.array(probabilities)
    vy, vp = document_predictions(partitions["validation"])
    # Predefined conservative rule: maximum recall at <=5% observed validation FPR.
    candidates = sorted(set([0.0, 1.0] + vp.tolist()))
    feasible = [t for t in candidates if float(np.mean(vp[vy == 0] >= t)) <= .05]
    threshold = min(feasible) if feasible else 1.0
    ty, tp = document_predictions(partitions["test"])
    tn, fp, fn, truep = confusion_matrix(ty, tp >= threshold, labels=[0, 1]).ravel().tolist()
    def divide(a, b):
        return a / b if b else None
    report = {"unit": "parent_document", "threshold": threshold, "threshold_rule": "validation FPR <= 5%, maximise recall; not a public release gate",
              "test": {"tn": tn, "fp": fp, "fn": fn, "tp": truep, "precision": divide(truep, truep + fp),
                       "recall": divide(truep, truep + fn), "fpr": divide(fp, fp + tn), "fnr": divide(fn, fn + truep),
                       "auroc": float(roc_auc_score(ty, tp)), "human_count": tn + fp, "ai_count": truep + fn,
                       "zero_fp_one_sided_95_upper": 1 - .05 ** (1 / (tn + fp)) if fp == 0 and tn else None},
              "counts": {k: len(v) for k, v in partitions.items()}, "held_out_generator": "cohere"}
    folder = ROOT / "models" / "detector"
    folder.mkdir(parents=True, exist_ok=True)
    arrays = {f"idf_{i}": v.idf_ for i, v in enumerate(vectors)} | {"coef": clf.coef_, "intercept": clf.intercept_}
    np.savez_compressed(folder / "weights.npz", **arrays)
    features = [{"params": {k: val for k, val in spec.items() if k != "max_features"},
                 "vocabulary": {key: int(value) for key, value in v.vocabulary_.items()}} for spec, v in zip(specs, vectors)]
    (folder / "features.json").write_text(json.dumps(features), encoding="utf-8")
    manifest = {"id": "tfidf-logistic-v1", "version": sha((folder / "weights.npz").read_bytes())[:12],
                "weights_sha256": sha((folder / "weights.npz").read_bytes()), "features_sha256": sha((folder / "features.json").read_bytes()),
                "dataset_sha256": sha(source.read_bytes()), "split_sha256": sha(json.dumps(groups, sort_keys=True)),
                "seed": 42, "library": "scikit-learn", "status": "local_research_only", "commercial_clearance": False,
                "public_flags_enabled": False, "calibrated": False, "report": report,
                "limitations": ["Non-random bounded benchmark sample; no customer accuracy claim.",
                                "Old generators; source-domain shortcuts and near-duplicate leakage remain research risks.",
                                "Upstream human-text commercial rights not cleared; no public launch of this artifact.",
                                "Passage model scores are not document authorship probabilities."]}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (folder / "split.json").write_text(json.dumps(groups, indent=2), encoding="utf-8")
    (folder / "evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    from writinglab.detector import Detector
    loaded = Detector(folder)
    check_text = train[0][0]
    expected = clf.predict_proba(hstack([v.transform([check_text]) for v in vectors]).tocsr())[0, 1]
    assert abs(loaded.score([check_text])[0] - expected) < 1e-10
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
