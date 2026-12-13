import re
from collections import Counter
from .revision_risks import review_changes

PATTERNS = {
    "signed_amounts": r"(?<!\w)[+−-]?[$€£¥]?[+−-]?\d+(?:[.,]\d+)*(?:%|kg|mg|km|cm|mm|ml|°[cf])?",
    "acronyms": r"\b[A-Z]{2,}\b",
    "contractions": r"\b[a-z]+n['’]t\b",
    "numbers_and_dates": r"\b\d+(?:[.,:/-]\d+)*(?:\s*%)?",
    "written_numbers": r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine|hundred|thousand|million|billion))*\b",
    "conditions": r"\b(?:if|unless|only|when|whenever|before|after|until|provided that|except|subject to|as long as|in (?:this|our|the) (?:sample|cohort|population|study))\b",
    "scope": r"\b(?:all|some|most|none|every|few|several)\b",
    "calendar": r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|spring|summer|autumn|winter)\b",
    "volume": r"(?<=\d)\s*(?:ml|dl|l|litres?|liters?)\b",
    "months": r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b",
    "units": r"\b(?:kg|mg|km|cm|mm|metres?|meters?|watts?|watt-hours|euros?|dollars?|hours?|minutes?|seconds?|degrees(?: Celsius| Fahrenheit)?|percent)\b",
    "citations": r"\[[\d,; –-]+\]|\([^()]*\b(?:19|20)\d{2}[a-z]?[^()]*\)",
    "urls": r"https?://[^\s<>\"']+",
    "quotations": r'“[^”]+”|"[^"\n]+"',
    "negations": r"\b(?:not able to|not|no|never|neither|nor|without|failed to|cannot|can't|didn't|doesn't|isn't|wasn't|won't)\b",
    "qualifiers": r"\b(?:may|might|could|should|must|will|likely|unlikely|possibly|probably|approximately|appears? to|suggests?|points? to|it is possible that|associated|correlated|significant(?:ly)?)\b",
    "named_items": r"\b[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){1,4}\b",
}

def items(kind, pattern, text):
    flags = 0 if kind in {"named_items", "acronyms"} else re.IGNORECASE
    for match in re.finditer(pattern, text, flags):
        value = match.group()
        if kind == "named_items" and re.fullmatch(
                r"(?:In|During|By|Before|After|Since|Until|From)\s+" + PATTERNS["months"], value):
            continue
        if kind in {"months", "qualifiers"} and value.lower() == "may":
            # A date cue helps disambiguate the month from modal "may".
            calendar = bool(re.search(r"\b(?:in|during|by|since|from|until|of|through|\d{1,2})\s+$",
                                      text[:match.start()], re.I)
                            or re.match(r"\s+(?:\d{1,4}\b|and June\b)", text[match.end():], re.I)
                            or (value == "May" and text[:match.start()].strip()
                                and text[:match.start()].rstrip()[-1] not in ".!?"))
            if calendar != (kind == "months"):
                continue
        if kind in {"written_numbers", "conditions", "calendar", "scope", "months",
                    "units", "qualifiers", "volume", "negations"}:
            value = value.strip().casefold()
        yield value


def differences(old, new, kind):
    removed, added = old-new, new-old
    equivalents = {
        "negations": [("cannot", "not able to")],
        "qualifiers": [("suggest", "point to"), ("suggests", "points to")],
    }
    for a, b in equivalents.get(kind, []):
        for x, y in ((a, b), (b, a)):
            amount = min(removed[x], added[y])
            if amount:
                removed[x] -= amount
                added[y] -= amount
    return +removed, +added


def check(original, revised, protected=None):
    changes = []
    for kind, pattern in PATTERNS.items():
        # Named items are a deterministic heuristic, not a complete NER system.
        old = Counter(items(kind, pattern, original))
        new = Counter(items(kind, pattern, revised))
        if kind == "signed_amounts":
            for counter in (old, new):
                for value in list(counter):
                    if re.fullmatch(r"\d+(?:[.,]\d+)*%?", value):
                        del counter[value]
        removed, added = differences(old, new, kind)
        for value, count in removed.items():
            changes.append({"category": kind, "action": "removed", "value": value, "count": count})
        for value, count in added.items():
            changes.append({"category": kind, "action": "added", "value": value, "count": count})
    for warning in review_changes(original, revised):
        if warning["category"] == "possible_name" and any(
                re.findall(PATTERNS[k], warning["original"], re.I)
                != re.findall(PATTERNS[k], warning["revised"], re.I)
                for k in ("months", "calendar")):
            continue
        changes.append(warning)
    for value in protected or []:
        delta = revised.count(value) - original.count(value)
        if delta:
            changes.append({"category": "protected_text", "action": "added" if delta > 0 else "removed",
                            "value": value, "count": abs(delta)})
    return {"version": "preservation-v3", "changes": changes, "needs_review": True,
            "automatic_acceptance_allowed": False,
            "note": "Heuristic checks can miss changes in meaning. Review the full comparison before saving."}
