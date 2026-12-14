"""Detector v2 data pipeline: licences, de-duplication, grouped splits, sealed test and metrics."""
import json
import os
import random
import stat
import sys
from pathlib import Path

import pytest

from writinglab import detector_data as dd
from writinglab import detector_metrics as dm

ROOT = Path(__file__).resolve().parents[1]

WORDS = ("river model sample method signal data network theory result value field energy system process "
         "measure growth policy market cell protein layer image graph query noise power flow heat light").split()


def prose(seed, n=120):
    """Deterministic English-looking prose that differs by seed."""
    rng = random.Random(seed)
    out = [rng.choice(["the", "of", "and", "we", "that", "is"]) if i % 3 == 0 else
           rng.choice(WORDS) + str(rng.randrange(1000)) for i in range(n)]
    return "We study " + " ".join(out) + "."


def human(i, area="cs", date="2018-05-01", text=None):
    return {"id": f"arxiv:{i}", "group": f"arxiv:{i}", "source": "arxiv", "source_id": str(i), "title": f"Paper {i}",
            "text": text or prose(i), "words": 120, "area": area, "subject": f"{area}.XX", "date": date,
            "licence": "CC0-1.0"}


def ai(group, family="qwen", variant="write", seed=0, split_hint=""):
    return {"id": f"{group}:{family}:{variant}", "group": group, "family": family, "model": f"{family}-small",
            "model_licence": "Apache-2.0", "variant": variant, "text": prose(10_000 + seed)}


ARXIV_PAGE = """<?xml version="1.0" encoding="UTF-8"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><ListRecords>
<record><header><identifier>oai:arXiv.org:2101.00001</identifier><datestamp>2021-03-01</datestamp></header>
<metadata><arXiv xmlns="http://arxiv.org/OAI/arXiv/"><id>2101.00001</id><created>2021-01-02</created>
<title>A  Title</title><categories>cs.CL stat.ML</categories><license>http://arxiv.org/licenses/nonexclusive-distrib/1.0/</license>
<abstract>{abstract}</abstract></arXiv></metadata></record>
<record><header><identifier>oai:arXiv.org:2301.00002</identifier><datestamp>2023-02-01</datestamp></header>
<metadata><arXiv xmlns="http://arxiv.org/OAI/arXiv/"><id>2301.00002</id><created>2023-01-02</created>
<title>Late</title><categories>astro-ph.GA</categories><abstract>{abstract}</abstract></arXiv></metadata></record>
<record><header status="deleted"><identifier>oai:arXiv.org:x</identifier><datestamp>2020-01-01</datestamp></header></record>
<resumptionToken>next-page</resumptionToken>
</ListRecords></OAI-PMH>"""


def test_arxiv_parsing_dates_and_licence():
    text = " ".join(["We show that the method is useful for the task and that it works in practice."] * 8)
    records, token = dd.parse_arxiv_oai(ARXIV_PAGE.format(abstract=text).encode())
    assert token == "next-page" and [r["id"] for r in records] == ["2101.00001", "2301.00002"]
    row, reason = dd.arxiv_row(records[0], "2026-12-13")
    assert reason is None
    assert row["licence"] == "CC0-1.0" and row["area"] == "cs" and row["subject"] == "cs.CL"
    assert row["title"] == "A Title" and row["date"] == "2021-01-02" and row["url"].endswith("2101.00001")
    assert dd.arxiv_row(records[1], "2026-12-13") == (None, "dated_after_cutoff")
    assert dd.arxiv_area("astro-ph.GA") == "physics" and dd.arxiv_area("q-fin.ST") == "q-fin"


def test_human_text_filters():
    good = " ".join(["We show that the method is useful for the task and that it works in practice."] * 8)
    assert dd.text_problem(good) is None
    assert dd.text_problem("We show that this works.") == "too_short"
    assert dd.text_problem(good + " The bound is $O(n^2)$.") == "markup_or_latex"
    assert dd.text_problem("Dieses Papier wurde zurückgezogen und ist nicht mehr verfügbar. " * 12) == "not_english_prose"
    assert dd.text_problem("This paper has been withdrawn by the author due to an error in the proof. " * 6) == "withdrawn"


PMC_XML = """<article xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta><permissions>
<license xlink:href="{licence}"><license-p>Open access.</license-p></license></permissions></article-meta></front>
<body><sec><title>Introduction</title>
<p>{p1} as shown before <xref ref-type="bibr">[3]</xref>, and later <xref>(Smith et al., 2010)</xref>.</p>
<p>{p2}</p><p>Formula paragraph <inline-formula>x</inline-formula> {p2}</p></sec>
<sec><title>Methods</title><p>{p3}</p></sec>
<sec><title>4. Discussion</title><p>{p3}</p></sec></body></article>"""


def pmc_meta(licence="cc by", date="2019-03-05"):
    return {"pmcid": "PMC1", "license": licence, "firstPublicationDate": date, "title": "A study.",
            "authorString": "Doe J, Roe R.", "doi": "10.1/x", "journalInfo": {"journal": {"title": "PloS one"}}}


def test_pmc_paragraphs_licence_and_citations():
    sentence = "We found that the treatment of the patients in the trial was safe and that it was well tolerated by most. "
    p1, p2, p3 = sentence * 5, sentence.replace("safe", "useful") * 6, sentence.replace("trial", "cohort") * 7
    xml = PMC_XML.format(licence="https://creativecommons.org/licenses/by/4.0/", p1=p1, p2=p2, p3=p3).encode()
    row, reason = dd.pmc_row(pmc_meta(), xml, "2026-12-13")
    assert reason is None and row["licence"] == "CC-BY-4.0" and row["area"] == "biomed"
    paragraphs = row["text"].split("\n\n")
    assert len(paragraphs) == 3  # Introduction x2 + Discussion; formula paragraph and Methods skipped
    assert "[3]" not in row["text"] and "Smith" not in row["text"] and "()" not in row["text"]
    assert "as shown before, and later." in paragraphs[0]
    assert "Doe J" in row["attribution"] and "PMC1" in row["attribution"]
    nc = PMC_XML.format(licence="https://creativecommons.org/licenses/by-nc/4.0/", p1=p1, p2=p2, p3=p3).encode()
    assert dd.pmc_row(pmc_meta(), nc, "x") == (None, "licence_conflict")
    assert dd.pmc_row(pmc_meta("cc by-nc"), xml, "x") == (None, "licence_not_allowed")
    assert dd.pmc_row(pmc_meta(date="2023-01-01"), xml, "x") == (None, "dated_after_cutoff")
    assert dd.pmc_row(pmc_meta(), xml, "x", {"license_code": "CC BY"})[0]["licence"] == "CC-BY-4.0"
    assert dd.pmc_row(pmc_meta(), xml, "x", {"license_code": "CC BY-NC"}) == (None, "licence_conflict")
    assert dd.pmc_row(pmc_meta(), xml, "x", {"license_code": "CC BY", "is_retracted": True}) == (
        None, "retracted_or_not_open_access")


def test_citation_leftovers_are_removed():
    assert dd.tidy_citations("spawn in spring (Olsen et al.,). Next (Bao et al.,; Gay et al.,), end [ , ] .") == \
        "spawn in spring. Next, end."
    assert dd.tidy_citations("as (Smith, 2010) showed") == "as (Smith, 2010) showed"
    assert dd.tidy_citations("assessment (Sanford et al.) and (Aymard et al.; Faist et al.). Done") == "assessment and. Done"
    assert dd.tidy_citations("(Smith et al., 2010)") == "(Smith et al., 2010)"
    assert dd.tidy_citations("observed (Roby et al. ). Then (e.g.,), and coast (;;, fig. 7;;, fig. 8) end") == \
        "observed. Then, and coast end"
    assert dd.tidy_citations("of MLH1 (Figure). And (see Figures and). Keep (Table 2).") == "of MLH1. And. Keep (Table 2)."


def test_deduplicate_exact_and_near():
    base = prose(1, 150)
    words = base.split()
    words[40] = "changed"
    rows = [human(1, text=base), human(2, text=base.upper().replace(" ", "  ")), human(3, text=" ".join(words)),
            human(4), human(1, text=prose(99))]
    kept, report = dd.deduplicate(rows)
    assert [r["id"] for r in kept] == ["arxiv:1", "arxiv:4"]
    assert (report["same_source_id"], report["exact"], report["near"]) == (1, 1, 1)


def test_unrelated_texts_are_not_near_duplicates():
    assert dd.near_duplicate_pairs([prose(i, 150) for i in range(1, 40)]) == []


def test_splits_grouped_held_out_and_deterministic():
    rows = [human(i, area="econ" if i % 10 == 0 else "cs", date="2022-03-01" if i % 10 == 1 else "2018-01-01")
            for i in range(600)]
    splits = dd.assign_splits(rows)
    assert splits == dd.assign_splits(list(reversed(rows)))
    for i in range(600):
        info = splits[f"arxiv:{i}"]
        if i % 10 == 0:
            assert info == {"split": "test", "reason": "held_out_subject"}
        elif i % 10 == 1:
            assert info == {"split": "test", "reason": "held_out_time"}
    random = [v["split"] for v in splits.values() if v["reason"] == "random"]
    shares = {s: random.count(s) / len(random) for s in dd.SPLITS}
    assert 0.6 < shares["train"] < 0.8 and 0.08 < shares["validation"] < 0.22 and 0.08 < shares["test"] < 0.22
    with pytest.raises(ValueError):
        dd.assign_splits([human(1), {**human(1), "area": "math"}])


def test_generated_rows_follow_their_group_and_held_out_family():
    splits = {"g-train": {"split": "train", "reason": "random"}, "g-test": {"split": "test", "reason": "random"}}
    assert dd.route_generated(ai("g-train"), splits) == "train"
    assert dd.route_generated(ai("g-train", family="phi"), splits) is None
    assert dd.route_generated(ai("g-test", family="phi"), splits) == "test"
    with pytest.raises(ValueError):
        dd.route_generated(ai("unknown"), splits)
    with pytest.raises(ValueError):
        dd.route_generated({**ai("g-train"), "model_licence": ""}, splits)
    with pytest.raises(ValueError):
        dd.route_generated({**ai("g-train"), "variant": "humanized"}, splits)


@pytest.fixture
def sealed(tmp_path):
    rows = [human(i, area="econ" if i % 7 == 0 else "cs") for i in range(80)]
    splits, manifest = dd.write_splits(tmp_path, rows, now="2026-12-13T00:00:00+00:00")
    return tmp_path, rows, splits


def test_split_files_and_seal(sealed):
    root, rows, splits = sealed
    manifest = dd.verify_sealed(root)
    assert set(manifest["files"]) == {"human.jsonl", "requests.jsonl"}
    test_groups = {r["group"] for r in dd.read_jsonl(root / "test" / "human.jsonl")}
    train = dd.load_split(root, "train")
    validation = dd.load_split(root, "validation")
    assert test_groups and train and validation
    assert not test_groups & {r["group"] for r in train + validation}
    assert {r["group"] for r in train}.isdisjoint({r["group"] for r in validation})
    assert all(r["label"] == 0 and r["family"] == "human" for r in train)
    assert len(test_groups) + len(train) + len(validation) == len(rows)
    assert not os.access(root / "test" / "human.jsonl", os.W_OK)
    assert dd.generation_requests(root, "test")[0]["title"].startswith("Paper ")
    with pytest.raises(dd.SealedError):
        dd.load_split(root, "test")
    with pytest.raises(dd.SealedError):
        dd.write_splits(root, rows)


def test_tampering_is_detected(sealed):
    root, _, _ = sealed
    path = root / "test" / "human.jsonl"
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(dd.SealedError):
        dd.verify_sealed(root)


def test_stray_file_in_test_is_refused(sealed):
    root, _, _ = sealed
    (root / "test" / "extra.jsonl").write_text("{}", encoding="utf-8")
    with pytest.raises(dd.SealedError):
        dd.verify_sealed(root)


def test_generated_rows_load_and_seal(sealed):
    root, _, splits = sealed
    by_split = {s: sorted(g for g, v in splits.items() if v["split"] == s) for s in dd.SPLITS}
    gen = root / "generated" / "train"
    gen.mkdir(parents=True)
    rows = [ai(g, seed=i) for i, g in enumerate(by_split["train"][:3])] + [ai(by_split["train"][3], family="phi", seed=50)]
    (gen / "qwen.jsonl").write_text(dd.jsonl_text(rows), encoding="utf-8")
    train = dd.load_split(root, "train")
    assert sum(r["label"] for r in train) == 3  # the held-out family row is dropped
    (gen / "wrong.jsonl").write_text(dd.jsonl_text([ai(by_split["validation"][0], seed=60)]), encoding="utf-8")
    with pytest.raises(ValueError):
        dd.load_split(root, "train")
    (gen / "wrong.jsonl").unlink()

    test_rows = [ai(g, family="phi", seed=100 + i) for i, g in enumerate(by_split["test"][:4])]
    copy = {**ai(by_split["test"][4], family="qwen"), "text": train[0]["text"]}  # leaks a training text
    manifest = dd.seal_generated(root, test_rows + [copy], "phi-write", now="t")
    assert manifest["added"][-1]["rows"] == 4
    assert manifest["added"][-1]["dropped_as_duplicates_of_train_or_validation"] == 1
    assert dd.verify_sealed(root)["files"]["ai-phi-write.jsonl"]
    with pytest.raises(ValueError):
        dd.seal_generated(root, [ai(by_split["train"][0])], "train-rows")
    with pytest.raises(dd.SealedError):
        dd.seal_generated(root, test_rows, "phi-write")
    with pytest.raises(ValueError):
        dd.seal_generated(root, test_rows, "phi-write-again")


def test_sealed_test_opens_once_per_model(sealed):
    root, _, _ = sealed
    rows, manifest = dd.open_sealed_test(root, "model-a", 0.9, now="t")
    assert rows and all(r["label"] == 0 for r in rows)
    again, _ = dd.open_sealed_test(root, "model-a", 0.9)
    assert again == rows
    with pytest.raises(dd.SealedError):
        dd.open_sealed_test(root, "model-a", 0.8)
    with pytest.raises(dd.SealedError):
        dd.open_sealed_test(root, "model-b", 0.9)
    with pytest.raises(dd.SealedError):
        dd.seal_generated(root, [], "late")


def test_bounds():
    assert dm.upper_95(0, 300) == pytest.approx(1 - 0.05 ** (1 / 300), rel=1e-6)
    assert dm.upper_95(0, 0) is None and dm.upper_95(5, 5) == 1.0
    low, high = dm.interval_95(10, 100)
    assert 0.04 < low < 0.1 < high < 0.18


def item(label, scores, family="human", variant="original", source="arxiv"):
    return {"label": label, "scores": scores, "family": family, "variant": variant, "source": source,
            "area": "cs", "split_reason": "random"}


def test_choose_threshold_limits_passage_and_document_false_alarms():
    human_items = [item(0, [i / 1000, (i + 500) / 1000]) for i in range(200)]
    t = dm.choose_threshold(human_items, target=0.01)
    passages = [s for h in human_items for s in h["scores"]]
    documents = [max(h["scores"]) for h in human_items]
    assert sum(s >= t for s in passages) <= 4 and sum(s >= t for s in documents) <= 2
    assert sum(s >= t - 0.0011 for s in documents) > 2  # the lowest threshold that meets the target


def test_evaluate_report_and_score_rows():
    text = prose(3, 260)  # two eligible passages
    rows = [{"id": "h", "group": "g", "label": 0, "source": "arxiv", "area": "cs", "family": "human",
             "variant": "original", "split_reason": "random", "text": text},
            {"id": "a", "group": "g", "label": 1, "source": "arxiv", "area": "cs", "family": "phi",
             "variant": "polish", "split_reason": "random", "text": text.replace("We study", "AI")},
            {"id": "s", "group": "g2", "label": 0, "source": "arxiv", "area": "cs", "family": "human",
             "variant": "original", "split_reason": "random", "text": "Too short."}]
    scored = dm.score_rows(rows, lambda texts: [0.9 if t.startswith("AI") else 0.1 for t in texts], batch=1)
    assert [len(s["scores"]) for s in scored] == [2, 2, 0]
    report = dm.evaluate(scored, 0.5)
    assert report["human_false_alarms"]["passages"]["count"] == 0
    assert report["human_false_alarms"]["documents_without_eligible_passage"] == 1
    assert report["recall_by_family"]["phi"]["documents"]["count"] == 1
    assert report["recall_by_family"]["phi"]["passages"] == {**report["recall_by_family"]["phi"]["passages"], "n": 2, "count": 1}
    assert report["recall_by_family_and_variant"]["phi/polish"]["documents"]["rate"] == 1.0
    assert report["gate"]["false_alarm_point_estimate_ok"] and not report["gate"]["false_alarm_upper_95_ok"]
    with pytest.raises(ValueError):
        dm.score_rows(rows[:1], lambda texts: [1.5 for _ in texts])


class FakeScorer:
    def __init__(self, folder):
        self.folder = folder

    def score(self, texts):
        return [0.2 for _ in texts]


def test_eval_script_refuses_test_without_final_and_opens_once(sealed, monkeypatch, capsys):
    root, _, _ = sealed
    sys.path.insert(0, str(ROOT / "scripts"))
    import eval_detector
    model = root / "model"
    model.mkdir()
    (model / "manifest.json").write_text(json.dumps({"passage_threshold": 0.5}), encoding="utf-8")
    sys.modules["fake_scorer_module"] = sys.modules[__name__]
    common = ["--data", str(root), "--model", str(model), "--scorer", f"{__name__}:FakeScorer"]
    with pytest.raises(SystemExit):
        eval_detector.main(common + ["--split", "test"])
    with pytest.raises(SystemExit):
        eval_detector.main(common + ["--split", "test", "--final", "--threshold", "0.1"])
    assert not (root / "test" / "OPENED.json").exists()
    eval_detector.main(common + ["--split", "validation", "--choose-threshold"])
    assert json.loads((model / "validation-report.json").read_text())["split"] == "validation"
    eval_detector.main(common + ["--split", "test", "--final"])
    report = json.loads((model / "final-test-report.json").read_text())
    assert report["human_false_alarms"]["documents"]["count"] == 0
    (model / "manifest.json").write_text(json.dumps({"passage_threshold": 0.4}), encoding="utf-8")
    with pytest.raises(dd.SealedError):
        eval_detector.main(common + ["--split", "test", "--final"])


def student(code, tools=("none",), words=320, seed=None):
    return {"code": code, "text": prose(seed if seed is not None else 500 + int(code[-2:]), words), "tools": list(tools),
            "written": "2023_or_later", "subject": "business"}


def test_student_texts_filtered_sealed_and_withdrawable(sealed):
    root, _, _ = sealed
    rows = [student("SW-01"), student("SW-02", ("grammar", "spell")), student("SW-03", ("ai",)),
            student("SW-04", ("not_sure",)), student("SW-05", words=100), student("SW-06"),
            student("SW-07", ()), {**student("SW-08"), "text": student("SW-01")["text"]}]
    consent = {f"SW-0{i}": "active" for i in range(1, 9)} | {"SW-06": "withdrawn"}
    kept, left_out = dd.student_records(rows, consent)
    assert [r["code"] for r in kept] == ["SW-01", "SW-02"]
    assert kept[1]["tools"] == "grammar" and kept[0]["source"] == "student" and kept[0]["label"] == 0
    assert left_out == {"translation_ai_or_not_sure": 2, "too_short": 1, "no_active_consent": 1,
                        "tools_answer_missing_or_unknown": 1, "duplicate": 1}
    manifest = dd.seal_students(root, rows, consent, "batch1", now="t")
    assert manifest["added"][-1]["rows"] == 2 and dd.verify_sealed(root)["files"]["students-batch1.jsonl"]
    with pytest.raises(dd.SealedError):
        dd.seal_students(root, rows, consent, "batch1")
    with pytest.raises(ValueError):
        dd.seal_students(root, rows, consent, "batch2")
    opened, _ = dd.open_sealed_test(root, "m", 0.5)
    assert {r["code"] for r in opened if r["source"] == "student"} == {"SW-01", "SW-02"}
    remaining = dd.without_withdrawn(opened, consent | {"SW-02": "withdrawn"})
    assert {r.get("code") for r in remaining if r["source"] == "student"} == {"SW-01"}
    assert len(remaining) == len(opened) - 1


def test_report_compares_students_with_academic_text():
    items = [item(0, [0.1, 0.2]) for _ in range(5)] + [
        {**item(0, [0.9], source="student"), "tools": "grammar", "written": "2023_or_later"},
        {**item(0, [0.1], source="student"), "tools": "none", "written": "before_2022-12"}]
    report = dm.evaluate(items, 0.5)
    assert not report["gate"]["students_measured"] and report["gate"]["student_documents"] == 2  # plan needs 300
    assert report["gate"]["student_vs_academic_documents"]["student"]["count"] == 1
    many = [{**item(0, [0.1], source="student"), "tools": "none", "written": "2023_or_later"}] * dm.MIN_STUDENT_DOCUMENTS
    assert dm.evaluate(items[:5] + many, 0.5)["gate"]["students_measured"]
    assert report["students_by_tools"]["grammar"]["documents"]["count"] == 1
    assert not dm.evaluate([item(0, [0.1])], 0.5)["gate"]["students_measured"]


def persuade_row(key, ell, words=150, part=0):
    return {"essay_id_comp": key, "ell_status": ell, "full_text": prose(sum(map(ord, key)) * 13 + 7, words),
            "grade_level": "10", "task": "Independent", "prompt_name": "Phones and driving", "discourse_id": str(part)}


def test_persuade_selection_marks_learners_and_balances(sealed):
    root, _, _ = sealed
    rows = [persuade_row("A1", "Yes"), persuade_row("A1", "Yes", part=1), persuade_row("A2", "Yes"),
            persuade_row("B1", "No"), persuade_row("B2", "No"), persuade_row("B3", "No"),
            persuade_row("C1", ""), persuade_row("C2", " "), persuade_row("D1", "Yes", words=40)]
    records, counts = dd.persuade_records(rows)
    assert counts["essays"] == 8 and counts["unknown_ell_status"] == 2 and counts["too_short"] == 1
    assert sorted(r["ell"] for r in records) == ["no", "no", "yes", "yes"]
    assert all(r["licence"] == "CC-BY-4.0" and r["label"] == 0 and "Crossley" in r["attribution"] for r in records)
    assert records == dd.persuade_records(list(reversed(rows)))[0]
    dd.seal_human_set(root, records, "persuade", "test", now="t")
    with pytest.raises(dd.SealedError):
        dd.seal_human_set(root, records, "persuade", "again")
    with pytest.raises(dd.SealedError):
        dd.load_split(root, "test")
    opened, _ = dd.open_sealed_test(root, "m", 0.5)
    assert sum(r["source"] == "persuade" for r in opened) == 4
    scored = [{**item(0, [0.9 if r.get("ell") == "yes" else 0.1], source=r["source"]), "ell": r.get("ell")}
              for r in opened if r["source"] == "persuade"]
    report = dm.evaluate(scored, 0.5)
    assert report["persuade_by_ell"]["learner"]["documents"]["rate"] == 1.0
    assert report["gate"]["persuade_learner_vs_non_learner_documents"]["non_learner"]["count"] == 0


def test_jsonl_round_trip_keeps_unusual_line_separators(tmp_path):
    rows = [{"text": "one\u2028two\x1cthree\u0085four\r\nfive"}, {"text": "next"}]
    path = tmp_path / "rows.jsonl"
    path.write_text(dd.jsonl_text(rows), encoding="utf-8", newline="\n")
    assert dd.read_jsonl(path) == rows


def test_all_human_training_weights_balance_classes():
    sys.path.insert(0, str(ROOT / "scripts"))
    import train_detector_v2_all_human as tr
    rows = [{"label": 0, "text": prose(i, 130)} for i in range(6)] + [{"label": 1, "text": prose(900, 260)}]
    items = list(tr.weighted_passages(rows))
    by_label = {0: 0.0, 1: 0.0}
    for _, label, weight in items:
        by_label[label] += weight
    assert by_label[0] == pytest.approx(1.0) and by_label[1] == pytest.approx(1.0)
    assert sum(1 for _, label, _ in items if label == 1) == 2  # one long AI text, two passages sharing its weight
    with pytest.raises(ValueError):
        list(tr.weighted_passages(rows[:3]))


def test_score_rows_refuses_missing_scores():
    rows = [{"id": "h", "group": "g", "label": 0, "text": prose(4, 120)}]
    with pytest.raises(ValueError, match="returned 0 scores"):
        dm.score_rows(rows, lambda texts: [])


def test_every_subgroup_must_meet_the_target():
    good = [item(0, [0.1]) for _ in range(300)]
    bad = [item(0, [0.9], source="persuade") for _ in range(2)] + [item(0, [0.1], source="persuade") for _ in range(8)]
    report = dm.evaluate(good + bad, 0.5)
    assert report["gate"]["false_alarm_point_estimate_ok"]  # 2 of 310 overall is under 1%
    assert not report["gate"]["every_subgroup_point_estimate_ok"]  # but 2 of 10 PERSUADE essays is not
    assert report["gate"]["subgroup_documents"]["source:persuade"]["count"] == 2


def test_changed_split_assignment_is_detected(sealed):
    root, _, _ = sealed
    path = root / "splits.json"
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(dd.SealedError, match="splits.json"):
        dd.verify_sealed(root)


def test_human_rows_must_belong_to_their_split(sealed):
    root, _, _ = sealed
    train = root / "train" / "human.jsonl"
    test_row = dd.read_jsonl(root / "test" / "human.jsonl")[0]
    os.chmod(train, stat.S_IWRITE | stat.S_IREAD)
    train.write_text(train.read_text(encoding="utf-8") + dd.jsonl_text([test_row]), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="not assigned to train"):
        dd.load_split(root, "train")


def test_opening_is_bound_to_the_evaluation_setup(sealed):
    root, _, _ = sealed
    dd.open_sealed_test(root, "model-a", 0.9, binding={"code_fingerprint": "c1", "target": 0.01})
    dd.open_sealed_test(root, "model-a", 0.9, binding={"code_fingerprint": "c1", "target": 0.01})
    with pytest.raises(dd.SealedError):
        dd.open_sealed_test(root, "model-a", 0.9, binding={"code_fingerprint": "c2", "target": 0.01})
    with pytest.raises(dd.SealedError):
        dd.open_sealed_test(root, "model-a", 0.9)  # dropping part of the setup is refused too


class BrokenScorer:
    def __init__(self, folder):
        raise RuntimeError("model files missing")


def test_failed_preflight_does_not_use_up_the_test(sealed):
    root, _, _ = sealed
    sys.path.insert(0, str(ROOT / "scripts"))
    import eval_detector
    model = root / "model"
    model.mkdir()
    (model / "manifest.json").write_text(json.dumps({"passage_threshold": 0.5}), encoding="utf-8")
    with pytest.raises(RuntimeError):
        eval_detector.main(["--data", str(root), "--model", str(model), "--scorer", f"{__name__}:BrokenScorer",
                            "--split", "test", "--final"])
    assert not (root / "test" / "OPENED.json").exists()
