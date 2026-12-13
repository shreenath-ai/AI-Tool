"""Close rewording, quotation and reference-list rules for similarity."""
import json
import random
from pathlib import Path

import pytest

from writinglab.similarity import compare, find_quotations, find_reference_list
from writinglab.text import tokens

FIXTURES = Path(__file__).parent / "fixtures"
SOURCE = ("Water samples collected downstream of the treatment works contained higher phosphate concentrations "
          "during summer months, and the authors attributed this rise to reduced dilution when river flow was low "
          "and to increased discharge from nearby holiday accommodation.")


def ref(text, identifier="source"):
    return [{"id": identifier, "text": text}]


def replace_every(text, every, filler="notably"):
    words = text.split()
    return " ".join(filler if (i + 1) % every == 0 else w for i, w in enumerate(words))


def jsonl(name):
    return [json.loads(line) for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def test_exact_copy_is_exact_not_near():
    r = compare(SOURCE, ref(SOURCE))
    assert r["match_coverage"] == r["coverage"] == 100
    assert {m["kind"] for m in r["matches"]} == {"exact"}
    assert r["breakdown"]["near_words"] == 0


@pytest.mark.parametrize("every", [4, 5, 8])
def test_word_swaps_are_close_rewording(every):
    r = compare(replace_every(SOURCE, every), ref(SOURCE))
    assert r["coverage"] < 50
    assert r["match_coverage"] > 90
    near = [m for m in r["matches"] if m["kind"] == "near"]
    assert near and near[0]["identical_words"] < near[0]["words"]
    assert near[0]["source_excerpt"].startswith("Water samples")


def test_inserted_and_deleted_words_still_match():
    words = SOURCE.split()
    edited = words[:6] + ["clearly"] + words[6:14] + words[15:24] + ["in", "general"] + words[24:]
    assert compare(" ".join(edited), ref(SOURCE))["match_coverage"] > 85


def test_word_forms_are_folded():
    edited = SOURCE.replace("contained", "contain").replace("concentrations", "concentration").replace("months", "month")
    assert compare(replace_every(edited, 9), ref(SOURCE))["match_coverage"] > 90


def test_every_third_word_changed_is_found():
    assert compare(replace_every(SOURCE, 3), ref(SOURCE))["match_coverage"] > 90


def test_every_second_word_changed_is_not_found():
    # Documented limit: half the words changed is below the 60% identity rule.
    assert compare(replace_every(SOURCE, 2), ref(SOURCE))["match_coverage"] == 0


def test_neighbouring_word_swaps_are_found():
    words = SOURCE.split()
    for i in range(0, len(words) - 1, 4):
        words[i], words[i + 1] = words[i + 1], words[i]
    assert compare(" ".join(words), ref(SOURCE))["match_coverage"] > 80


def test_shuffled_words_are_not_a_match():
    words = SOURCE.split()
    random.Random(3).shuffle(words)
    assert compare(" ".join(words), ref(SOURCE))["match_coverage"] == 0


def test_independent_same_topic_texts_do_not_match():
    for row in jsonl("similarity_independent.jsonl"):
        r = compare(row["document"], ref(row["source"]))
        assert r["match_coverage"] == 0, row["id"]
        assert r["coverage"] == 0, row["id"]


def test_short_stock_phrase_with_insertions_is_not_a_match():
    a = "In this paper, we propose a simple but effective self-guided learning approach for noisy labels."
    b = "In this paper, we propose a self-guided learning approach that handles label noise."
    assert compare(a, ref(b))["match_coverage"] == 0


OWN = "Our own survey found a similar seasonal pattern in two smaller rivers."


@pytest.mark.parametrize("citation", ["(Patel, 2021).", "(Patel & Wong, 2021, p. 4).", "[12].", "(p. 4)."])
def test_cited_quotation_is_left_out_and_reported(citation):
    doc = f'One report noted that "{SOURCE}" {citation} {OWN}'
    r = compare(doc, ref(SOURCE))
    assert r["coverage"] > 50  # Exact coverage keeps its original meaning.
    assert r["match_coverage"] == 0
    assert r["breakdown"]["cited_quotation_words"] == len(tokens(SOURCE))
    assert r["matches"][0]["quotation"] == "cited" and not r["matches"][0]["counted"]
    assert [s["kind"] for s in r["highlight_spans"]] == ["cited_quotation"]


def test_narrative_citation_before_quotation():
    doc = f'Patel et al. (2021) reported that “{SOURCE}” {OWN}'
    assert compare(doc, ref(SOURCE))["breakdown"]["cited_quotation_words"] > 0


def test_uncited_quotation_counts_and_is_flagged():
    doc = f'One report noted that "{SOURCE}" {OWN}'
    r = compare(doc, ref(SOURCE))
    assert r["match_coverage"] == r["coverage"]
    assert r["breakdown"]["uncited_quotation_words"] == len(tokens(SOURCE))
    assert r["matches"][0]["quotation"] == "uncited" and r["matches"][0]["counted"]


def test_unquoted_copy_followed_by_citation_still_counts():
    # A citation without quotation marks does not excuse copied wording.
    r = compare(f"{SOURCE} (Patel, 2021). {OWN}", ref(SOURCE))
    assert r["match_coverage"] == r["coverage"] > 50


def test_quotations_do_not_cross_paragraphs():
    assert find_quotations('He said "first paragraph\n\nsecond paragraph" here.') == []


ENTRY = "Patel, R. and Wong, L. (2021) Seasonal phosphate in lowland rivers below treatment works. Journal of River Science, 14(2), pp. 101-118."


def test_reference_list_is_left_out_and_reported():
    body = " ".join([OWN] * 6)
    doc = f"{body}\n\nReferences\n\n{ENTRY}"
    r = compare(doc, ref(f"Cite as: {ENTRY}"))
    assert r["coverage"] > 0 and r["match_coverage"] == 0
    assert r["breakdown"]["reference_list_words"] == len(tokens(ENTRY))
    assert r["matches"][0]["in_reference_list"]
    assert find_reference_list(doc)["start"] == doc.index("References")


def test_early_reference_heading_is_ignored():
    doc = "Contents\nReferences\n" + " ".join([OWN] * 10)
    assert find_reference_list(doc) is None


def test_highlight_spans_mark_each_kind():
    doc = f"{replace_every(SOURCE, 5)} {OWN} {SOURCE}"
    r = compare(doc, ref(SOURCE))
    kinds = [s["kind"] for s in r["highlight_spans"]]
    assert "near" in kinds and "exact" in kinds
    assert r["breakdown"]["exact_words"] + r["breakdown"]["near_words"] == round(r["match_coverage"] * len(tokens(doc)) / 100)


def test_no_sources_gives_no_match_coverage():
    assert compare(SOURCE, [])["match_coverage"] is None
    assert compare("", ref(SOURCE))["match_coverage"] is None
