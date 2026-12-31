import json
from pathlib import Path

import pytest
from writinglab.meaning_cues import compare_order
from writinglab.preservation import check

ROWS = [json.loads(line) for line in (Path(__file__).parent / "fixtures" / "preservation_dev_dec31.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r["id"])
def test_development_pairs(row):
    assert bool(check(row["original"], row["revised"])["changes"]) == (row["kind"] == "error")


def test_order_ignores_wording_but_not_meaning():
    a = "The samples were cooled before they were weighed."
    assert compare_order(a, "After the samples were cooled, they were weighed.") == "same"
    assert compare_order(a, "The samples were weighed before they were cooled.") == "swapped"
    assert compare_order(a, "The samples were cooled and weighed.") is None


def test_long_text_stays_fast():
    import time
    text = " ".join(f"Group {i} used tablets and class {i} used paper, while the {i} others wrote before they read." for i in range(60))
    started = time.monotonic()
    check(text, text.replace("tablets", "phones").replace("before", "after"))
    assert time.monotonic() - started < 3
