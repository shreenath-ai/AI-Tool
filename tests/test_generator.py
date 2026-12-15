"""Offline smoke tests with synthetic metadata and a mock local model."""
import json

import httpx
import pytest

from scripts import generate_detector as gen
from writinglab import detector_data as dd

SOURCE = "We examined the effect of shade on the temperature of water in a lake. " * 7
DRAFT = "The research team used an instrument to measure the temperature of a coastal lake. " * 7


def fake_client(completion):
    def respond(request):
        assert request.url.host == "127.0.0.1" and request.url.port == 18082
        return httpx.Response(200, json={"choices": [dict(finish_reason="stop",
                                                       message={"content": completion})]})
    return httpx.Client(base_url="http://127.0.0.1:18082", transport=httpx.MockTransport(respond))


@pytest.fixture
def data(tmp_path):
    groups = {}
    manifest = {"files": {}, "added": [], "protocol": dd.PROTOCOL, "config": dd.SPLIT_CONFIG}
    for split in dd.SPLITS:
        key = "arxiv:" + split
        row = dict(id=key, title="Example research title", group=key, source="arxiv",
                   subject="cs", area="cs", date="2020-01-03", licence="CC0-1.0", text=SOURCE,
                   words=dd.word_count(SOURCE))
        group = groups[key] = dict(split=split, reason="random")
        directory = tmp_path / split
        directory.mkdir()
        for filename, record in [("human.jsonl", dd.human_record), ("requests.jsonl", dd.request_record)]:
            path = directory / filename
            path.write_text(dd.jsonl_text([record(row, group)]), encoding="utf-8")
            if split == "test":
                manifest["files"][filename] = dd.file_sha(path)
    path = tmp_path / "splits.json"
    path.write_text(json.dumps(dict(config=dd.SPLIT_CONFIG, groups=groups)), encoding="utf-8")
    manifest["splits_sha256"] = dd.file_sha(path)
    (tmp_path / "test/MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path


def test_generation_and_resume(data):
    row, _ = next(gen.requests_for(data, "train"))
    assert gen.messages(row, "write")[1]["content"] == row["title"]
    assert gen.messages(row, "polish")[1]["content"] == SOURCE
    with fake_client(DRAFT) as c:
        assert gen.run(data, "train", c, {}, 1, workers=2) == (2, 0, 0)
        assert gen.run(data, "train", c, {}, 1) == (0, 2, 0)
        with pytest.raises(ValueError, match="configuration"):
            gen.run(data, "train", c, {"revision": "new"}, 1)
    rows = dd.load_split(data, "train")
    assert {r["variant"] for r in rows} == {"original", "write", "polish"}
    assert all(r["group"] == "arxiv:train" for r in rows)
    assert len(dd.load_split(data, "validation")) == 1


@pytest.mark.parametrize("completion", [SOURCE, "", "Too short"])
def test_invalid_responses_are_not_examples(data, completion):
    with fake_client(completion) as client:
        assert gen.run(data, "validation", client, {}, 1) == (0, 0, 2)
    assert len(dd.load_split(data, "validation")) == 1


def test_seal_synthetic_once(data):
    with fake_client(DRAFT) as client:
        gen.run(data, "test", client, {}, 1)
        with pytest.raises(dd.SealedError, match="already sealed"):
            gen.run(data, "test", client, {}, 1)
    assert dd.verify_sealed(data)["added"][0]["rows"] == 2
    assert not (data / "test/OPENED.json").exists()
    assert not list((data / "generation-staging").rglob("*.jsonl"))


def test_tamper_checks(data):
    (data / "test/requests.jsonl").write_text("changed", encoding="utf-8")
    with pytest.raises(dd.SealedError):
        list(gen.requests_for(data, "test"))
    (data / "test/OPENED.json").write_text("{}", encoding="utf-8")
    with pytest.raises(dd.SealedError):
        list(gen.requests_for(data, "train"))


@pytest.mark.parametrize("split", ["train", "validation"])
def test_phi_is_never_used_for_development(data, split):
    with pytest.raises(ValueError, match="reserved"):
        gen.run(data, split, None, {"weights_sha256": gen.PHI_WEIGHTS}, 1, family="phi")


def test_phi_and_qwen_same_groups_independent_seals(data):
    with fake_client(DRAFT) as c:
        gen.run(data, "test", c, {}, 1)
        gen.run(data, "test", c, {"weights_sha256":gen.PHI_WEIGHTS}, 1, family="phi")
    manifest = dd.verify_sealed(data)
    assert len(manifest["added"]) == 2
    rows = dd.read_jsonl(data / "test/ai-phi-v1-0-1.jsonl")
    assert len(rows) == 2
    assert all(r["family"] == "phi" and r["model_licence"] == "MIT" for r in rows)
    assert not (data / "test/OPENED.json").exists()


def test_polish_missing_groups_only(data):
    with fake_client(DRAFT) as client:
        for split in ("train", "validation"):
            assert gen.run(data, split, client, {}, 5, polish_missing=True) == (1, 0, 0)
            assert gen.run(data, split, client, {}, 5, polish_missing=True) == (0, 0, 0)
            assert [r["variant"] for r in dd.load_split(data, split)] == ["original", "polish"]
    with pytest.raises(ValueError, match="Development"):
        gen.polish_requests(data, "test")


def test_polish_selection(monkeypatch):
    monkeypatch.setattr(dd, "load_split", lambda *_: [{"group": "used", "label": 1, "variant": "write"}])
    pairs = [({"human_id": key, "group": group}, "CC-BY-4.0")
             for key, group in [("arxiv:a", "used"), ("pmc:b", "new"), ("pmc:c", "new")]]
    monkeypatch.setattr(gen, "requests_for", lambda *_: iter(pairs))
    assert gen.polish_requests(None, "validation") == [pairs[1]]


def test_mistral_matches_attempts_and_resumes(data):
    proof = dict(weights_sha256=gen.MISTRAL_WEIGHTS, revision=gen.MISTRAL_REVISION)
    with fake_client(DRAFT) as c:
        gen.run(data, "train", c, {}, 1, polish_missing=True)
        assert gen.run(data, "train", c, proof, 1, family=gen.MISTRAL) == (1, 0, 0)
        assert gen.run(data, "train", c, proof, 1, family=gen.MISTRAL) == (0, 1, 0)
        with pytest.raises(ValueError, match="development"):
            gen.run(data, "test", c, proof, 1, family=gen.MISTRAL)
        with pytest.raises(ValueError, match="provenance"):
            gen.run(data, "train", c, {}, 1, family=gen.MISTRAL)
    rows = [r for r in dd.load_split(data, "train") if r.get("family") == gen.MISTRAL]
    assert [r["variant"] for r in rows] == ["polish"]


def test_mistral_includes_qwen_rejections(data):
    with fake_client("") as c:
        gen.run(data, "validation", c, {}, 1)
    pairs, variants = gen.matched_requests(data, "validation")
    assert len(pairs) == 1
    assert set(variants["arxiv:validation"]) == {"polish", "write"}
    (data / "generated/validation/qwen-invalid.rejected").touch()
    with pytest.raises(ValueError, match="unresolved"):
        gen.matched_requests(data, "validation")
