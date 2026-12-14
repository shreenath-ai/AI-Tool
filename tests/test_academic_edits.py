"""Fresh minimal pairs for academic paraphrases and reversals.

These are development checks. They do not measure performance on student writing.
"""
import pytest

from writinglab.preservation import check

SAFE = [
    ("The readings suggest interference.", "The readings point to interference."),
    ("Our evidence points to delayed migration.", "Our evidence suggests delayed migration."),
    ("These data suggest that erosion accelerated.", "These data point to the possibility that erosion accelerated."),
    ("We did not detect any drift.", "We failed to detect any drift."),
    ("The auditors failed to identify a discrepancy.", "The auditors did not identify a discrepancy."),
    ("The field team did not observe a bloom.", "The field team failed to observe a bloom."),
    ("It is possible that the slides were contaminated.", "The slides may have been contaminated."),
    ("The image may have been blurred.", "It is possible that the image was blurred."),
    ("The samples might have been misplaced.", "It is possible that the samples were misplaced."),
    ("Observers could not hear the tone.", "Observers couldn't hear the tone."),
    ("We did not verify the signal.", "We didn't verify the signal."),
    ("The trial was postponed.", "The trial was delayed."),
]

RISKS = [
    ("The claims were upheld.", "The claims were overturned.", "decision"),
    ("The budget was approved.", "The budget was approved with conditions.", "conditions"),
    ("The committee approved the survey.", "The committee rejected the survey.", "decision"),
    ("The reviewers reject the proposal.", "The reviewers accept the proposal.", "decision"),
    ("The policy permits sharing.", "The policy prohibits sharing.", "decision"),
    ("The committee denied funding.", "The committee granted funding.", "decision"),
    ("The board approved travel but rejected meals.", "The board rejected travel but approved meals.", "decision"),
    ("Our results support this prediction.", "Our results contradict this prediction.", "direction"),
    ("The observations suggest drought.", "The observations prove drought.", "qualifiers"),
    ("The readings suggest interference.", "The readings point to instrument failure.", "qualifiers"),
    ("The panel did not detect drift.", "The panel detected drift.", "negations"),
    ("We did not attend.", "We failed to attend.", "negations"),
    ("We did not detect a change.", "We failed to detect a decrease.", "negations"),
    ("The students may leave.", "The students must leave.", "qualifiers"),
    ("It is possible that the forms were lost.", "The forms were lost.", "qualifiers"),
    ("It is possible that the forms were lost.", "The forms may have been copied.", "qualifiers"),
    ("The students could not attend.", "The students could attend.", "negations"),
    ("She did not report fever but reported pain.", "She reported fever but did not report pain.", "negations"),
    ("The samples were not dry.", "The samples were dry.", "negations"),
    ("A low dose may help.", "A low dose will help.", "qualifiers"),
]


@pytest.mark.parametrize("original,revised", SAFE)
def test_safe_academic_paraphrases(original, revised):
    result = check(original, revised)
    assert result["changes"] == []
    assert result["needs_review"] and not result["automatic_acceptance_allowed"]


@pytest.mark.parametrize("original,revised,expected", RISKS)
def test_review_signals(original, revised, expected):
    assert expected in {item["category"] for item in check(original, revised)["changes"]}


def test_safe_rewording_does_not_override_verbatim_protection():
    before, after = SAFE[0]
    assert any(c["category"] == "protected_text" for c in check(before, after, ["suggest"])["changes"])
    assert any(c["category"] == "quotations" for c in check(f'"{before}"', f'"{after}"')["changes"])


@pytest.mark.parametrize("modal", ["may", "might", "could"])
def test_modal_preserved_in_evidence_paraphrase(modal):
    before = f"The readings {modal} suggest elevated pressure."
    after = f"The readings {modal} point to elevated pressure."
    assert not check(before, after)["changes"]
    assert not check(after, before)["changes"]
    for changed in [after.replace(modal + " ", ""), after.replace(modal, "must"),
                    after.replace("elevated", "reduced")]:
        assert any(c["category"] == "qualifiers" for c in check(before, changed)["changes"])
    assert any(c["category"] == "protected_text" for c in check(before, after, ["suggest"])["changes"])
