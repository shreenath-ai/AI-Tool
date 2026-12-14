"""Exercise a complete fit and the official validation path on synthetic examples."""
import json
import random

import pytest

from scripts import train_detector_v2 as baseline
from writinglab import detector_data as dd
from writinglab.text import sha


def synthetic(n):
    rng = random.Random(n)
    return " ".join(rng.choices(("a", "sample", "the", "test", "example", "number", "of",
                                "for", "different", "groups", "from", "to", "student", "in"), k=95))


def pair(n):
    group = f"arxiv:{n}"
    human = dict(id=group, group=group, text=synthetic(n), source="arxiv", family="human",
                 label=0, variant="original", licence="CC0-1.0")
    text = synthetic(1000+n)
    ai = dict(id=group + ":write", group=group, human_id=group, model=baseline.MODEL, label=1,
              model_licence="Apache-2.0", variant="write", family="qwen", weights_sha256=baseline.WEIGHTS,
              text=text, output_sha256=sha(text), source_sha256=sha(human["text"]))
    return [human, ai]


def test_balanced_pairs_and_provenance():
    human, ai = pair(1)
    records = baseline.paired_rows([human, ai, dict(ai, id="edited", variant="polish"), pair(2)[0]])
    assert len(records) == 3
    for label in (0, 1):
        assert sum(w for _, y, w in baseline.examples(records) if y == label) == pytest.approx(1)
    for field in ("weights_sha256", "human_id", "family", "text", "model_licence"):
        with pytest.raises(ValueError):
            baseline.paired_rows([human, dict(ai, **{field: "other"})])


def test_fit_reload_and_validation_without_test_directory(tmp_path):
    groups = {}
    for split, start in (("train", 0), ("validation", 25)):
        (tmp_path / split).mkdir()
        generated = tmp_path / "generated" / split
        generated.mkdir(parents=True)
        people, ai = zip(*(pair(n) for n in range(start, start+12)))
        groups.update({r["group"]: dict(split=split, reason="random") for r in people})
        (tmp_path / split / "human.jsonl").write_text(dd.jsonl_text(people), encoding="utf-8")
        (generated / "example.jsonl").write_text(dd.jsonl_text(ai), encoding="utf-8")
    (tmp_path / "splits.json").write_text(json.dumps(dict(config=dd.SPLIT_CONFIG, groups=groups)), encoding="utf-8")
    out = tmp_path / "model"
    manifest = baseline.train(tmp_path, out)
    assert manifest["train_topics"] == 12
    assert not manifest["public_flags_enabled"]
    report = baseline.validate(tmp_path, out)
    saved = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert saved["passage_threshold"] == report["threshold"]
    with pytest.raises(ValueError, match="already"):
        baseline.validate(tmp_path, out)
    assert report["counts"] == {"human_documents": 12, "ai_documents": 12}
    assert report["threshold_source"] == "chosen on validation"
    assert not (tmp_path / "test").exists()
    with pytest.raises(FileExistsError):
        baseline.train(tmp_path, out)
