import re
from collections import Counter

PATTERNS = {
    "signed_amounts": r"(?<!\w)[+−-]?[$€£¥]?[+−-]?\d+(?:[.,]\d+)*(?:%|kg|mg|km|cm|mm|ml|°[cf])?",
    "acronyms": r"\b[A-Z]{2,}\b",
    "contractions": r"\b[a-z]+n['’]t\b",
    "numbers_and_dates": r"\b\d+(?:[.,:/-]\d+)*(?:\s*%)?",
    "written_numbers": r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine|hundred|thousand|million|billion))*\b",
    "months": r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b",
    "units": r"\b(?:kg|mg|km|cm|mm|metres?|meters?|watts?|watt-hours|euros?|dollars?|hours?|minutes?|seconds?|degrees(?: Celsius| Fahrenheit)?|percent)\b",
    "citations": r"\[[\d,; –-]+\]|\([^()]*\b(?:19|20)\d{2}[a-z]?[^()]*\)",
    "urls": r"https?://[^\s<>\"']+",
    "quotations": r'“[^”]+”|"[^"\n]+"',
    "negations": r"\b(?:not|no|never|neither|nor|without|cannot|can't|didn't|doesn't|isn't|wasn't|won't)\b",
    "qualifiers": r"\b(?:may|might|could|should|must|will|likely|unlikely|possibly|probably|approximately|suggests?|associated|correlated|significant(?:ly)?)\b",
    "named_items": r"\b[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){1,4}\b",
}

def check(original, revised, protected=None):
    changes = []
    for kind, pattern in PATTERNS.items():
        # Named items are a deterministic heuristic, not a complete NER system.
        flags = 0 if kind in {"named_items", "acronyms"} else re.IGNORECASE
        old = Counter(re.findall(pattern, original, flags))
        new = Counter(re.findall(pattern, revised, flags))
        if kind == "signed_amounts":
            for counter in (old, new):
                for value in list(counter):
                    if re.fullmatch(r"\d+(?:[.,]\d+)*%?", value):
                        del counter[value]
        for value, count in (old - new).items():
            changes.append({"category": kind, "action": "removed", "value": value, "count": count})
        for value, count in (new - old).items():
            changes.append({"category": kind, "action": "added", "value": value, "count": count})
    for value in protected or []:
        delta = revised.count(value) - original.count(value)
        if delta:
            changes.append({"category": "protected_text", "action": "added" if delta > 0 else "removed",
                            "value": value, "count": abs(delta)})
    return {"version": "preservation-v2", "changes": changes, "needs_review": True,
            "automatic_acceptance_allowed": False,
            "note": "Item comparisons cannot prove semantic equivalence. Named-item matching is heuristic; inspect the full diff."}
