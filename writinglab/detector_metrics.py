"""Detector v2 evaluation: false alarms on human text with 95% upper bounds, recall per generator.

Units:
- passage: one eligible passage from writinglab.text.passages (60+ words), as scored on the site.
- document: one human or AI text. A document counts as flagged when ANY of its passages
  reaches the threshold, because that is what a student would see highlighted.
Passages of one document are not independent, so the passage upper bound is optimistic for
long documents; the document bound has independent units.
"""
import collections

import numpy as np
from scipy.stats import beta

from .detector_data import eligible_passages


def upper_95(k, n):
    """One-sided 95% Clopper-Pearson upper bound for a rate of k in n."""
    if n == 0:
        return None
    return 1.0 if k >= n else float(beta.ppf(0.95, k + 1, n - k))


def interval_95(k, n):
    """Two-sided 95% Clopper-Pearson interval."""
    if n == 0:
        return None
    low = 0.0 if k == 0 else float(beta.ppf(0.025, k, n - k + 1))
    high = 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))
    return [low, high]


MIN_STUDENT_DOCUMENTS = 300


def score_rows(rows, score, batch=256):
    """Attach passage scores to each row. score(list_of_texts) -> list of floats in [0, 1]."""
    scored, queue = [], []
    for row in rows:
        texts = eligible_passages(row["text"])
        item = {k: row.get(k) for k in ("id", "group", "label", "source", "area", "family", "variant",
                                        "split_reason", "model", "tools", "written", "ell")}
        item["scores"] = []
        scored.append(item)
        queue.extend((item, t) for t in texts)
    for start in range(0, len(queue), batch):
        part = queue[start:start + batch]
        values = list(score([t for _, t in part]))
        if len(values) != len(part):
            raise ValueError(f"The scorer returned {len(values)} scores for {len(part)} passages")
        for (item, _), value in zip(part, values):
            value = float(value)
            if not 0 <= value <= 1:
                raise ValueError("Scores must be between 0 and 1")
            item["scores"].append(value)
    return scored


def _units(items):
    items = [i for i in items if i["scores"]]
    passages = np.array([s for i in items for s in i["scores"]], dtype=float)
    documents = np.array([max(i["scores"]) for i in items], dtype=float)
    return passages, documents


def choose_threshold(scored_human, target=0.01):
    """Lowest threshold whose observed passage AND document false-alarm rates are both <= target.

    Use on validation only. Flagged means score >= threshold.
    """
    passages, documents = _units(scored_human)
    if not len(passages):
        raise ValueError("No scored human passages")
    candidates = np.unique(np.concatenate([[0.0], np.nextafter(passages, np.inf)]))
    sp, sd = np.sort(passages), np.sort(documents)
    fp_passage = len(sp) - np.searchsorted(sp, candidates, side="left")
    fp_document = len(sd) - np.searchsorted(sd, candidates, side="left")
    ok = (fp_passage <= target * len(sp)) & (fp_document <= target * len(sd))
    return float(candidates[int(np.argmax(ok))])


def _rate(values, threshold):
    k, n = int(np.sum(values >= threshold)), int(len(values))
    return {"n": n, "count": k, "rate": k / n if n else None, "upper_95": upper_95(k, n), "interval_95": interval_95(k, n)}


def summarise(items, threshold):
    passages, documents = _units(items)
    return {"passages": _rate(passages, threshold), "documents": _rate(documents, threshold),
            "documents_without_eligible_passage": sum(1 for i in items if not i["scores"])}


def breakdown(items, key, threshold):
    groups = collections.defaultdict(list)
    for item in items:
        groups[key(item)].append(item)
    return {name: summarise(group, threshold) for name, group in sorted(groups.items())}


def auroc(scored):
    from sklearn.metrics import roc_auc_score
    labels = [i["label"] for i in scored for _ in i["scores"]]
    values = [s for i in scored for s in i["scores"]]
    return float(roc_auc_score(labels, values)) if len(set(labels)) == 2 else None


def evaluate(scored, threshold, target=0.01):
    human = [i for i in scored if i["label"] == 0]
    ai = [i for i in scored if i["label"] == 1]
    false_alarms = summarise(human, threshold)
    report = {
        "threshold": threshold, "flag_rule": "score >= threshold", "target_false_alarm_rate": target,
        "units": "passage = eligible 60+ word passage; document flagged if any passage is flagged",
        "human_false_alarms": false_alarms,
        "human_by_source": breakdown(human, lambda i: i["source"] or "?", threshold),
        "human_by_area": breakdown(human, lambda i: i["area"] or "?", threshold),
        "human_by_split_reason": breakdown(human, lambda i: i["split_reason"] or "?", threshold),
        "students_by_tools": breakdown([i for i in human if i["source"] == "student"],
                                       lambda i: i.get("tools") or "?", threshold),
        "students_by_written": breakdown([i for i in human if i["source"] == "student"],
                                         lambda i: i.get("written") or "?", threshold),
        "persuade_by_ell": breakdown([i for i in human if i["source"] == "persuade"],
                                     lambda i: "learner" if i.get("ell") == "yes" else "non_learner", threshold),
        "recall_by_family": breakdown(ai, lambda i: i["family"], threshold),
        "recall_by_family_and_variant": breakdown(ai, lambda i: f"{i['family']}/{i['variant']}", threshold),
        "recall_by_split_reason": breakdown(ai, lambda i: i["split_reason"] or "?", threshold),
        "passage_auroc": auroc(scored),
        "counts": {"human_documents": len(human), "ai_documents": len(ai)},
    }
    p, d = false_alarms["passages"], false_alarms["documents"]
    subgroups = {f"source:{k}": v["documents"] for k, v in report["human_by_source"].items()}
    persuade_rows = [i for i in human if i["source"] == "persuade"]
    if persuade_rows:
        subgroups["persuade:learner"] = summarise([i for i in persuade_rows if i.get("ell") == "yes"], threshold)["documents"]
        subgroups["persuade:non_learner"] = summarise([i for i in persuade_rows if i.get("ell") != "yes"], threshold)["documents"]
    report["gate"] = {
        "false_alarm_point_estimate_ok": bool(p["n"] and d["n"] and p["rate"] <= target and d["rate"] <= target),
        "false_alarm_upper_95_ok": bool(p["n"] and d["n"] and p["upper_95"] <= target and d["upper_95"] <= target),
        # The pooled rate can hide one group that is much worse, so every group must also meet the target.
        "every_subgroup_point_estimate_ok": all(v["n"] == 0 or v["rate"] <= target for v in subgroups.values()),
        "subgroup_documents": subgroups,
    }
    report["ai_groups"] = len({i.get("group") for i in ai})
    report["interval_note"] = ("Intervals treat documents as independent. AI variants of one topic share a source, "
                               "so pooled AI intervals are optimistic; read recall per family and variant.")
    persuade = [i for i in human if i["source"] == "persuade"]
    if persuade:
        report["gate"]["persuade_learner_vs_non_learner_documents"] = {
            "learner": summarise([i for i in persuade if i.get("ell") == "yes"], threshold)["documents"],
            "non_learner": summarise([i for i in persuade if i.get("ell") != "yes"], threshold)["documents"],
            "note": "PERSUADE writers are US school students in grades 6-12, not university students."}
    students = [i for i in human if i["source"] == "student"]
    academic = [i for i in human if i["source"] not in ("student", "persuade")]
    if students:
        ps, pa = summarise(students, threshold)["documents"], summarise(academic, threshold)["documents"]
        # The plan asks for at least 300 consented student documents before the gate counts as measured.
        report["gate"]["students_measured"] = ps["n"] >= MIN_STUDENT_DOCUMENTS
        report["gate"]["student_documents"] = ps["n"]
        report["gate"]["student_vs_academic_documents"] = {"student": ps, "academic": pa}
        report["gate"]["note"] = ("If the student false-alarm rate is clearly higher than for academic text, "
                                  "the detector does not ship (docs/DETECTOR-PLAN.md).")
    else:
        report["gate"]["students_measured"] = False
        report["gate"]["note"] = "Non-native student English is not measured yet; the plan requires it before shipping."
    return report
