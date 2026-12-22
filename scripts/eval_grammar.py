"""Measure the grammar checker before trusting it. Needs a LanguageTool server on 127.0.0.1.

Two measurements, each with a tuning half ("dev") and a held-out half ("test"):

1. Real errors: tests/fixtures/grammar_errors.jsonl, sentences written for this project with one typical
   student error each, plus correct sentences. Reports errors caught, errors where a listed suggestion
   gives the corrected sentence, and correct sentences wrongly marked.
2. False alarms on published human text: arXiv abstracts (CC0) and PubMed Central paragraphs (CC BY and
   similar) from the detector's *training* split (never its sealed test set). Published text is proofread,
   so most marks there are false alarms; a sample is judged by hand (docs/GRAMMAR.md). Evaluation only.

Rules were switched off using the dev halves only. Report the test halves.

    .venv\\Scripts\\python.exe scripts\\eval_grammar.py --human D:\\Codex\\WritingLab\\datasets\\detector-v2\\train\\human.jsonl
"""
import argparse
import collections
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab import grammar  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "grammar_errors.jsonl"


def as_extraction(text):
    blocks, at = [], 0
    for line in text.split("\n"):
        if line.strip():
            blocks.append({"start": at, "end": at + len(line), "kind": "prose", "location": "line"})
        at += len(line) + 1
    return {"text": text, "blocks": blocks}


def errors_report(rows, language, url, splits):
    out = {}
    for split in splits:
        part = [r for r in rows if r["split"] == split]
        caught = fixed = errors = flagged = correct = 0
        missed, alarms, by_category = [], [], collections.defaultdict(lambda: [0, 0])
        for row in part:
            issues = grammar.check(as_extraction(row["text"]), language, url)["issues"]
            if row["kind"] == "error":
                errors += 1
                a = row["text"].index(row["wrong"])
                b = a + len(row["wrong"])
                near = [i for i in issues if i["start"] < b and a < i["end"]]
                hit = bool(near)
                good = any(row["text"][:i["start"]] + r + row["text"][i["end"]:] == row["fixed"] for i in near for r in i["replacements"])
                caught += hit
                fixed += good
                by_category[row["category"]][0] += hit
                by_category[row["category"]][1] += 1
                if not hit:
                    missed.append(row["id"] + ": " + row["text"])
            else:
                correct += 1
                if issues:
                    flagged += 1
                    alarms.append({"id": row["id"], "text": row["text"], "marks": [(i["original"], i["rule"], i["message"]) for i in issues]})
        out[split] = {"errors": errors, "caught": caught, "right_fix_offered": fixed, "correct_sentences": correct,
                      "correct_sentences_marked": flagged, "missed": missed, "false_alarms": alarms,
                      "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_category.items())}}
    return out


def half(identifier):
    return "dev" if int(hashlib.sha256(identifier.encode()).hexdigest(), 16) % 2 == 0 else "test"


def human_report(path, per_source, language, url, splits):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    rows.sort(key=lambda r: hashlib.sha256(r["id"].encode()).hexdigest())
    out = {}
    other = {"en-GB": "en-US", "en-US": "en-GB", "en-CA": "en-GB", "en-AU": "en-US"}[language]
    for split in splits:
        chosen, taken = [], collections.Counter()
        for row in rows:
            if half(row["id"]) == split and taken[row["source"]] < per_source:
                chosen.append(row)
                taken[row["source"]] += 1
        words, marks, rules, kinds, samples, seconds = 0, 0, collections.Counter(), collections.Counter(), [], 0.0
        documents_marked = hidden = 0
        for row in chosen:
            started = time.perf_counter()
            result = grammar.check(as_extraction(row["text"]), language, url)
            seconds += time.perf_counter() - started
            words += result["checked_words"]
            marks += len(result["issues"])
            documents_marked += bool(result["issues"])
            hidden += result["hidden_spelling_terms"]
            for issue in result["issues"]:
                rules[issue["rule"]] += 1
                kinds[issue["kind"]] += 1
                a, b = issue["start"], issue["end"]
                samples.append({"id": row["id"], "licence": row["licence"], "rule": issue["rule"], "kind": issue["kind"],
                                "marked": issue["original"], "message": issue["message"], "suggestions": issue["replacements"][:3],
                                "context": row["text"][max(0, a - 60):b + 60]})
        # A spelling mark that disappears in the other variant is a British/American difference, not a typo.
        variant_words = {}
        for item in samples:
            if grammar.SPELLING_RULE.search(item["rule"]) and item["marked"] not in variant_words:
                variant_words[item["marked"]] = not grammar.ask(item["marked"], other, url)["matches"]
        for item in samples:
            item["other_variant_spelling"] = bool(variant_words.get(item["marked"]))
        variant = sum(item["other_variant_spelling"] for item in samples)
        out[split] = {"other_variant_spelling_marks": variant, "hidden_spelling_terms": hidden,
                      "marks_per_1000_words_without_variant": round(1000 * (marks - variant) / max(words, 1), 2),
                      "documents": len(chosen), "sources": dict(taken), "words": words, "marks": marks,
                      "marks_per_1000_words": round(1000 * marks / max(words, 1), 2),
                      "documents_with_any_mark": documents_marked, "by_kind": dict(kinds.most_common()),
                      "by_rule": dict(rules.most_common()), "seconds": round(seconds, 1),
                      "words_per_second": round(words / max(seconds, 1e-9)), "samples": samples}
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--human", help="detector-v2 train/human.jsonl (arXiv and PMC)")
    parser.add_argument("--per-source", type=int, default=75, help="documents per source in each half")
    parser.add_argument("--language", default="en-GB")
    parser.add_argument("--url", default=None)
    parser.add_argument("--split", choices=["dev", "test", "both"], default="dev",
                        help="which half to print; tune on dev, print test once at the end")
    parser.add_argument("--out", default=str(ROOT / "runtime" / "verification" / "grammar-eval.json"))
    args = parser.parse_args()
    splits = ("dev", "test") if args.split == "both" else (args.split,)
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]
    report = {"grammar_version": grammar.GRAMMAR_VERSION, "language": args.language,
              "disabled_rules": list(grammar.DISABLED_RULES), "disabled_categories": list(grammar.DISABLED_CATEGORIES),
              "created": time.strftime("%Y-%m-%d %H:%M"), "errors": errors_report(rows, args.language, args.url, splits)}
    if args.human:
        report["human"] = human_report(args.human, args.per_source, args.language, args.url, splits)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    for split in splits:
        e = report["errors"][split]
        print(f"[{split}] errors caught {e['caught']}/{e['errors']}, right fix offered {e['right_fix_offered']}/{e['errors']}, "
              f"correct sentences marked {e['correct_sentences_marked']}/{e['correct_sentences']}")
        if args.human:
            h = report["human"][split]
            print(f"[{split}] published text: {h['marks']} marks in {h['words']} words "
                  f"({h['marks_per_1000_words']} per 1,000; {h['marks_per_1000_words_without_variant']} without British/American differences), {h['documents_with_any_mark']}/{h['documents']} documents marked, "
                  f"{h['words_per_second']} words/s; top rules {list(h['by_rule'].items())[:8]}")
    print("Full report:", args.out)


if __name__ == "__main__":
    main()
