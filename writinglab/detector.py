"""Load numerical artifacts, never executable pickle. Expose scores, not authorship."""
import json
import math
from pathlib import Path
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from .config import MODELS
from .text import passages, sha

def aggregate(spans, total, threshold=None):
    """Only a separately validated passage threshold may enable coverage."""
    if threshold is not None and not 0 <= threshold <= 1:
        raise ValueError("Invalid passage threshold")
    end = scored = skipped = flagged = 0
    weighted = []
    for span in spans:
        count = span["words"]
        if span["start"] < end or span["end"] <= span["start"] or count <= 0:
            raise ValueError("Invalid or overlapping passage")
        end = span["end"]
        if not span["eligible"]:
            skipped += count
            continue
        score = span["score"]
        if not 0 <= score <= 1:
            raise ValueError("Invalid passage score")
        scored += count
        weighted.append(count * score)
        if threshold is not None and score >= threshold:
            flagged += count
    if scored + skipped > total:
        raise ValueError("Word accounting mismatch")
    return {"aggregation_version": "word-weighted-v1", "total_words": total,
            "scored_words": scored, "short_prose_words": skipped,
            "excluded_words": total - scored - skipped,
            "mean_passage_score": math.fsum(weighted) / scored if scored else None,
            "passage_threshold": threshold,
            "flagged_coverage": 100 * flagged / scored if scored and threshold is not None else None}


class Detector:
    def __init__(self, path=None):
        self.path = Path(path or MODELS / "detector")
        self.manifest = json.loads((self.path / "manifest.json").read_text(encoding="utf-8"))
        data_path = self.path / "weights.npz"
        if sha(data_path.read_bytes()) != self.manifest["weights_sha256"]:
            raise ValueError("MODEL_INTEGRITY: Detector weights do not match manifest.")
        features_path = self.path / "features.json"
        if sha(features_path.read_bytes()) != self.manifest["features_sha256"]:
            raise ValueError("MODEL_INTEGRITY: Feature vocabulary does not match manifest.")
        features = json.loads(features_path.read_text(encoding="utf-8"))
        weights = np.load(data_path, allow_pickle=False)
        self.vectors = []
        for i, spec in enumerate(features):
            vector = TfidfVectorizer(**spec["params"], vocabulary=spec["vocabulary"])
            vector.idf_ = weights[f"idf_{i}"]
            self.vectors.append(vector)
        self.coef = weights["coef"][0]
        self.bias = float(weights["intercept"][0])

    def score(self, texts):
        from scipy.sparse import hstack
        values = hstack([v.transform(texts) for v in self.vectors]).tocsr() @ self.coef + self.bias
        if not np.isfinite(values).all():
            raise ValueError("MODEL_INTEGRITY: Non-finite detector output.")
        return [float(1 / (1 + math.exp(-max(-700, min(700, float(x)))))) for x in values]

    def analyse(self, extraction):
        spans = []
        # Combine neighbouring prose blocks before windowing. Many short paragraphs
        # still provide sufficient document context; tables must remain a boundary.
        groups = []
        for block in extraction["blocks"]:
            if block['kind'] == 'prose':
                if groups and groups[-1][-1] is not None:
                    groups[-1].append(block)
                else:
                    groups.append([block])
            elif groups and groups[-1][-1] is not None:
                groups[-1].append(None)
        for group in groups:
            blocks = [b for b in group if b is not None]
            start, end = blocks[0]['start'], blocks[-1]['end']
            for p in passages(extraction["text"][start:end]):
                p["start"] += start
                p["end"] += start
                p["location"] = ', '.join(b['location'] for b in blocks if b['end'] > p['start'] and b['start'] < p['end'])
                spans.append(p)
        scored = [p for p in spans if p["eligible"]]
        if scored:
            values = self.score([extraction["text"][p["start"]:p["end"]] for p in scored])
            for p, value in zip(scored, values):
                p["score"] = value
        return {"state": "assessed" if scored else "not_assessable", "passages": spans,
                **aggregate(spans, extraction["word_count"]), "categorical_flags_enabled": False,
                "model": self.manifest, "label": "Experimental model score — unvalidated for real-world authorship",
                "note": "Local research model. No authorship probability, Turnitin equivalence, or misconduct conclusion."}
