import re
from collections import Counter
from .meaning_cues import canonical, compare_order
from .revision_risks import changed_text, changed_pairs, review_changes

PATTERNS = {
    "signed_amounts": r"(?<!\w)[+−-]?[$€£¥]?[+−-]?\d+(?:[.,]\d+)*(?:%|kg|mg|km|cm|mm|ml|°[cf])?",
    "acronyms": r"\b[A-Z]{2,}\b",
    "contractions": r"\b[a-z]+n['’]t\b",
    "numbers_and_dates": r"\b\d+(?:[.,:/-]\d+)*(?:\s*%)?",
    "written_numbers": r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine|hundred|thousand|million|billion))*\b",
    "conditions": r"\b(?:if|unless|only|when|whenever|before|after|until|provided that|except|(?:with|without) conditions?|conditionally|subject to|as long as|in (?:this|our|the) (?:sample|cohort|population|study))\b",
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
    if kind in {"scope", "conditions"}:
        # Strip discourse markers only for scope analysis.
        text = re.sub(r"\b(?:after all(?=\s*[,.;!])|above all(?=\s*[,.;!])|all in all|most importantly|"
                      r"when it comes to|all things considered)\b", "", text, flags=re.I)
    flags = 0 if kind in {"named_items", "acronyms"} else re.IGNORECASE
    for match in re.finditer(pattern, text, flags):
        value = match.group()
        if kind == "named_items" and re.fullmatch(
                r"(?:In|During|By|Before|After|Since|Until|From)\s+" + PATTERNS["months"], value):
            continue
        if kind in {"months", "qualifiers"} and value.lower() == "may":
            # A date cue helps disambiguate the month from modal "may".
            prefix, suffix = text[:match.start()], text[match.end():]
            calendar = (re.search(r"\b(?:in|during|by|since|from|until|of|through)\s+$", prefix, re.I)
                        or re.match(r"\s+(?:\d{1,4}\b|and June\b)", suffix, re.I)
                        or value == "May" and re.search(r"\b(?:[12]?\d|3[01])\s+$", prefix))
            if kind == "months" and not calendar:
                continue
            if kind == "qualifiers" and (calendar or value == "May" and prefix.strip()
                                         and prefix.rstrip()[-1] not in ".!?"):
                continue
        if kind in {"written_numbers", "conditions", "calendar", "scope", "months",
                    "units", "qualifiers", "volume", "negations"}:
            value = value.strip().casefold()
        yield value


# Match whole aligned statements. A shared hedge or negative item count
# alone provides no evidence that the underlying claim was preserved.
NEGATIVE_FORMS = {
    "can't": "cannot", "won't": "will not", "shan't": "shall not",
    **{verb + "n't": verb + " not" for verb in
       "could would should must do does did have has had was were is are".split()},
}
OBSERVATION = re.compile(
    r"\b(?:did not|failed to) (?=(?:detect|identify|measure|observe|find|establish|"
    r"replicate|demonstrate|confirm|verify|locate) (?!whether\b))"
)
EVIDENCE = re.compile(
    r"\b(data|evidence|readings?|observations?|findings?|results?|estimates?|figures?|"
    r"measurements?|analys[ie]s|reports?|records?|studies|study|samples?) "
    r"((?:(?:may|might|could) )?)(?:suggests?|points? to(?: the possibility)?)\b"
)
PAST_POSSIBILITY = re.compile(
    r"it is possible that ([\w '-]+?) (?:was|were) ([\w '-]+)([.!?]?)"
)
MODAL_PAST = re.compile(r"([\w '-]+?) (?:may|might) have been ([\w '-]+)([.!?]?)")


def normalize_claim(text):
    """Narrow equivalences for English prose, never for verbatim checks."""
    text = text.casefold().strip().replace("’", "'")
    text = re.sub(r"\b[a-z]+n't\b", lambda m: NEGATIVE_FORMS.get(m[0], m[0]), text)
    text = re.sub(r"\b(?:(?:is |are |am )?not able to|can not)\b", "cannot", text)
    text = OBSERVATION.sub("did not ", text)
    text = EVIDENCE.sub(r"\1 \2suggest", text)
    # Restrict tense changes to a single past-state clause. A bare "may"
    # could instead give permission, and "must" must never be equivalent.
    if not re.search(r"\b(?:and|or|but|if|unless|because|while)\b", text):
        match = PAST_POSSIBILITY.fullmatch(text) or MODAL_PAST.fullmatch(text)
        if match:
            return ("possible past", *match.groups())
    return text


def local_differences(before, after, kind, pattern):
    before, after = canonical(before), canonical(after)
    if kind == "conditions" and compare_order(before, after) == "same":
        # "A before B" and "B after A" state the same order.
        before, after = (re.sub(r"\b(?:before|after|once)\b", " ", t, flags=re.I) for t in (before, after))
    if kind == "scope":
        def plural(text):
            return re.sub(r"\b(?:each|every)\s+([a-z]+)\b", r"all \1s", text.casefold())
        if plural(before) == plural(after):
            return Counter(), Counter()
    old = Counter(items(kind, pattern, before))
    new = Counter(items(kind, pattern, after))
    return old-new, new-old


def check(original, revised, protected=None):
    changes = []
    left, right = changed_text(original, revised)
    pairs = list(changed_pairs(left, right))
    changed_claims = [(a, b) for a, b in pairs if normalize_claim(a) != normalize_claim(b)]
    residual = (" ".join(left), " ".join(right))
    for kind, pattern in PATTERNS.items():
        # Named items are a deterministic heuristic, not a complete NER system.
        removed, added = Counter(), Counter()
        inputs = [(original, revised)]
        if kind in {"negations", "qualifiers", "contractions"}:
            inputs = changed_claims
        elif kind in {"scope", "conditions"}:
            inputs = pairs
        for before, after in inputs:
            lost, gained = local_differences(before, after, kind, pattern)
            removed.update(lost)
            added.update(gained)
        if kind == "signed_amounts":
            for counter in (removed, added):
                for value in list(counter):
                    if re.fullmatch(r"\d+(?:[.,]\d+)*%?", value):
                        del counter[value]
        for value, count in removed.items():
            changes.append({"category": kind, "action": "removed", "value": value, "count": count})
        for value, count in added.items():
            changes.append({"category": kind, "action": "added", "value": value, "count": count})
    for warning in review_changes(pairs, residual):
        if warning["category"] in ("possible_name", "possible_label") and any(
                list(items(k, PATTERNS[k], warning["original"]))
                != list(items(k, PATTERNS[k], warning["revised"]))
                for k in ("months", "calendar")):
            continue
        changes.append(warning)
    for value in protected or []:
        delta = revised.count(value) - original.count(value)
        if delta:
            changes.append({"category": "protected_text", "action": "added" if delta > 0 else "removed",
                            "value": value, "count": abs(delta)})
    return {"version": "preservation-v6", "changes": changes, "needs_review": True,
            "automatic_acceptance_allowed": False,
            "note": "Heuristic checks can miss changes in meaning. Review the full comparison before saving."}
