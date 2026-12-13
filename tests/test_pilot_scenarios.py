"""The three pilot scenarios, asserting today's behaviour."""
import json
from pathlib import Path

import pytest

from writinglab import db
from writinglab.detector import Detector
from writinglab.preservation import check
from writinglab.similarity import compare
from writinglab.task import run

FIXTURES = Path(__file__).parent / "fixtures"


def scenario(name):
    return json.loads((FIXTURES / "pilot" / f"{name}.json").read_text(encoding="utf-8"))


def jsonl(name):
    return [json.loads(line) for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines()]


PHD = scenario("phd_methods")


def test_lab_report_counts_shared_sentence_once():
    case = scenario("lab_report")
    result = compare(case["report"], case["sources"])
    expected = case["expected"]
    assert result["eligible_words"] == expected["report_words"]
    assert result["matched_words"] == expected["matched_words"]
    assert round(result["coverage"], 1) == expected["coverage_1dp"]
    assert {m["source_id"] for m in result["matches"]} == {s["id"] for s in case["sources"]}
    assert len(result["sources"]) == expected["source_count"]


def test_lab_report_short_sample_is_unscored():
    case = scenario("lab_report")
    text, words = case["short_sample"], case["short_sample_words"]
    # No model artifacts needed: short text must never reach scoring.
    detector = Detector.__new__(Detector)
    detector.manifest = {}
    detector.score = lambda texts: pytest.fail("short text was sent to the model")
    result = detector.analyse({"text": text, "word_count": words,
                               "blocks": [{"kind": "prose", "start": 0, "end": len(text), "location": "line 1"}]})
    assert result["state"] == "not_assessable"
    assert result["short_prose_words"] == words
    assert result["mean_passage_score"] is None


def test_dissertation_lost_hedge_is_listed():
    case = scenario("dissertation_hedge")
    result = check(case["original"], case["revised"])
    lost = case["lost_item"]
    assert any(c["category"] == lost["category"] and c["value"] == lost["value"] and c["action"] == "removed"
               for c in result["changes"])
    assert result["needs_review"] and not result["automatic_acceptance_allowed"]


def test_dissertation_hedge_is_not_reported_as_a_month():
    case = scenario("dissertation_hedge")
    assert not [c for c in check(case["original"], case["revised"])["changes"] if c["category"] == "months"]


def candidate(owner, monkeypatch, original, revised, protected):
    """Upload a text, run a rewrite job with a fixed candidate, return the job id."""
    from writinglab import rewriter
    response = owner.post("/api/documents", files={"file": ("draft.txt", original.encode(), "text/plain")})
    info = response.json()

    def work(job):
        with db.connection() as con:
            con.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
        run(job)

    work(info["job_id"])
    owner.post(f"/api/versions/{info['version_id']}/confirm", json={"reviewed": True, "english": True})
    monkeypatch.setattr(rewriter, "rewrite", lambda text, phrases: {
        "original": text, "revised": revised, "preservation": check(text, revised, phrases), "diff": []})
    job = owner.post("/api/revisions", json={"version_id": info["version_id"], "start": 0, "end": len(original),
                                             "protected": protected}).json()["job_id"]
    work(job)
    return job


@pytest.mark.parametrize("edit", PHD["blocked_edits"], ids=["dose", "citation"])
def test_phd_protected_change_rejected_after_acknowledgement(owner, monkeypatch, edit):
    revised = PHD["text"].replace(edit["find"], edit["replace"])
    assert revised != PHD["text"]
    job = candidate(owner, monkeypatch, PHD["text"], revised, PHD["protected"])
    response = owner.post(f"/api/revisions/{job}/accept", json={"reviewed": True, "acknowledge_changes": True})
    assert response.status_code == 422 and "PROTECTED_TEXT" in response.text


def test_dissertation_saves_only_after_review(owner, monkeypatch):
    case = scenario("dissertation_hedge")
    # The rewrite API needs at least 10 words, so the sentence gets a neighbour.
    context = " This was measured across two wards during the spring term."
    job = candidate(owner, monkeypatch, case["original"] + context, case["revised"] + context, [])
    url = f"/api/revisions/{job}/accept"
    assert owner.post(url, json={"reviewed": False}).status_code == 422
    assert owner.post(url, json={"reviewed": True}).status_code == 422
    assert owner.post(url, json={"reviewed": True, "acknowledge_changes": True}).status_code == 201


def test_phd_group_swap_is_flagged():
    swap = PHD["group_swap"]
    revised = PHD["text"].replace(swap["find"], swap["replace"])
    assert revised != PHD["text"]
    assert check(PHD["text"], revised, PHD["protected"])["changes"]


def test_reversed_cause_is_flagged():
    row = next(r for r in jsonl("preservation_seeded.jsonl") if r["id"] == "cause_reversal-01")
    assert check(row["original"], row["revised"])["changes"]


def test_fixtures_are_well_formed():
    rows = jsonl("preservation_seeded.jsonl")
    errors = [r for r in rows if r["kind"] == "error"]
    assert len(errors) >= 100
    assert all(r["original"] != r["revised"] for r in errors)
    assert {"unchanged", "paraphrase"} <= {r["category"] for r in rows if r["kind"] == "control"}
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))
    edits = jsonl("similarity_edits.jsonl")
    assert {r["quoted"] for r in edits} == {True, False}
    assert {0, 12, 11} <= {r["edit_every"] for r in edits}


def test_merged_reversal_requires_acknowledgement(owner, monkeypatch):
    original = "Rain causes flooding. The researchers published the observations last week."
    revised = "Flooding causes rain, and the researchers published the observations last week."
    job = candidate(owner, monkeypatch, original, revised, [])
    url = f"/api/revisions/{job}/accept"
    response = owner.post(url, json={"reviewed": True})
    assert response.status_code == 422 and "PRESERVATION_REVIEW" in response.text
    assert owner.post(url, json={"reviewed": True, "acknowledge_changes": True}).status_code == 201
