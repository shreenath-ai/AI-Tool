"""Close rewording, quotation and reference-list rules for similarity."""
import json
import random
import re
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


def test_every_second_word_changed_in_a_short_passage_is_not_found():
    # Half the words changed needs 24 identical words; this 38-word passage keeps only 19.
    assert compare(replace_every(SOURCE, 2), ref(SOURCE))["match_coverage"] == 0


def test_every_second_word_changed_in_a_longer_passage_is_found():
    for row in jsonl("similarity_reorder.jsonl"):
        r = compare(replace_every(row["source"], 2), ref(row["source"]))
        assert r["coverage"] == 0
        assert r["match_coverage"] > 40, row["id"]


def test_neighbouring_word_swaps_are_found():
    words = SOURCE.split()
    for i in range(0, len(words) - 1, 4):
        words[i], words[i + 1] = words[i + 1], words[i]
    assert compare(" ".join(words), ref(SOURCE))["match_coverage"] > 80


def test_shuffled_words_are_not_a_match():
    words = SOURCE.split()
    random.Random(3).shuffle(words)
    assert compare(" ".join(words), ref(SOURCE))["match_coverage"] == 0


@pytest.mark.parametrize("name", ["similarity_independent.jsonl", "similarity_independent_2.jsonl"])
def test_independent_same_topic_texts_do_not_match(name):
    for row in jsonl(name):
        r = compare(row["document"], ref(row["source"]))
        assert r["match_coverage"] == 0, row["id"]
        assert r["coverage"] == 0, row["id"]


def test_independent_texts_do_not_match_any_written_source():
    sources = [row["source"] for row in jsonl("similarity_reorder.jsonl")]
    for row in jsonl("similarity_independent_2.jsonl"):
        r = compare(row["document"], [{"id": str(k), "text": text} for k, text in enumerate(sources)])
        assert r["match_coverage"] == 0, row["id"]


def test_moved_clauses_are_found():
    scores = []
    for row in jsonl("similarity_reorder.jsonl"):
        r = compare(row["reordered"], ref(row["source"]))
        assert r["match_coverage"] > 40, row["id"]
        scores.append(r["match_coverage"])
    assert sum(scores) / len(scores) > 70


def test_moved_clauses_are_marked_reordered():
    row = jsonl("similarity_reorder.jsonl")[5]  # canteen: short clauses moved within sentences
    r = compare(row["reordered"], ref(row["source"]))
    moved = [m for m in r["matches"] if m.get("reordered")]
    assert moved and all(m["kind"] == "near" and m["identical_words"] >= 16 for m in moved)
    assert r["match_coverage"] > 2 * r["coverage"]


def test_sentence_order_with_word_changes_is_found():
    for row in jsonl("similarity_reorder.jsonl"):
        sentences = re.split(r"(?<=[.!?])\s+", row["source"])
        assert compare(replace_every(" ".join(reversed(sentences)), 3), ref(row["source"]))["match_coverage"] > 60, row["id"]


TRIAL = ("A pilot programme in nine rural clinics trained nurses to use a phone app for checking blood pressure at home "
         "visits, and patients received text reminders about their medicine every morning.")


def test_two_short_moved_pieces_need_extra_evidence():
    # Two clauses of 7 identical words each, swapped: 14 identical words is below the 16 needed for moved pieces.
    first, second = "trained nurses to use a phone app", "patients received text reminders about their medicine"
    document = f"In our study {second} while staff {first} during each visit."
    assert compare(document, ref(TRIAL))["match_coverage"] == 0
    longer = (f"In our study patients received text reminders about their medicine every morning, and in nine rural "
              f"clinics the programme {first} for checking blood pressure at home visits.")
    assert compare(longer, ref(TRIAL))["match_coverage"] > 50


def test_stock_phrase_next_to_shared_title_term_is_not_a_match():
    source = ("Early wildfire smoke detection from tower cameras is difficult in hazy weather. In this paper, we propose "
              "a novel method that combines motion cues with colour statistics and test it on footage from two seasons.")
    document = ("In this paper, we propose a novel graph attention network for early wildfire smoke detection from tower "
                "cameras, trained on a public benchmark and evaluated against three baselines.")
    assert compare(document, ref(source))["match_coverage"] == 0


def test_shuffled_clause_fragments_of_three_words_are_not_a_match():
    words = SOURCE.split()
    chunks = [" ".join(words[i:i + 3]) for i in range(0, len(words), 3)]
    random.Random(5).shuffle(chunks)
    assert compare(" ".join(chunks), ref(SOURCE))["match_coverage"] == 0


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


def test_a_passage_is_reported_once():
    # Skip pairs and moved pieces also find ordinary close rewording; it must not be listed twice.
    row = jsonl("similarity_reorder.jsonl")[0]
    for document in (replace_every(row["source"], 3), replace_every(row["source"], 4)):
        r = compare(document, ref(row["source"]))
        spans = [(m["start"], m["end"]) for m in r["matches"]]
        assert not any(a <= c and d <= b and (a, b) != (c, d) for a, b in spans for c, d in spans)
        assert len(spans) == len(set(spans))


@pytest.mark.parametrize("split", ["dev", "heldout"])
def test_moved_and_reworded_copies_are_found(split):
    rows = [row for row in jsonl("similarity_moved_reworded.jsonl") if row["split"] == split]
    scores = [compare(row["document"], ref(row["source"]))["match_coverage"] for row in rows]
    assert min(scores) > 50
    assert sum(scores) / len(scores) > 80


def test_moved_and_reworded_negatives_do_not_match_any_source():
    rows = jsonl("similarity_moved_reworded.jsonl")
    sources = [{"id": row["id"], "text": row["source"]} for row in rows]
    for row in rows:
        r = compare(row["independent"], sources)
        assert r["match_coverage"] == 0 and r["coverage"] == 0, row["id"]


def test_a_piece_that_does_not_fit_does_not_split_the_passage():
    # Regression: a short piece from elsewhere in the source used to close the group and split one copy in two.
    row = next(row for row in jsonl("similarity_moved_reworded.jsonl") if row["id"] == "wetlands")
    r = compare(row["document"], ref(row["source"]))
    assert r["match_coverage"] > 65
    assert any(m.get("reordered") and m["identical_words"] >= 50 for m in r["matches"])
