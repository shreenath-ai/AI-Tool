"""Conservative English review cues. These are warnings, not entailment judgments."""
import re
from collections import Counter

# Opposed cues must change on both sides. Dropping a comparative alone may
# simply reflect a paraphrase ("higher than" -> "exceeded").
OPPOSITES = [
    ("higher above more greater larger rose rise rises risen increased increases increase "
     "raised raises raise grew grows climbed gained improved improves exceeded exceeds",
     "lower below less fewer smaller fell falls dropped declined decreased decreases decrease "
     "lowered lowers reduced reduces reduce shrank worsened"),
    ("faster quicker sooner", "slower later"),
    ("longer", "shorter"),
    ("minimum least", "maximum most"),
    ("similar alike", "dissimilar different"),
    ("consistent compatible", "inconsistent incompatible"),
    ("able capable", "unable incapable"),
    ("positive positively", "negative negatively"),
    ("before earlier", "after later"),
    ("included include includes", "excluded exclude excludes"),
]
OPPOSITES = [(set(a.split()), set(b.split())) for a, b in OPPOSITES]

RELATION = re.compile(
    r"\b(?P<comparison>than|below|above|outperform(?:ed|s)?|outliv(?:e|ed|es)|exceed(?:ed|s)?)\b"
    r"|\b(?P<assignment>receiv(?:e|ed|es)|took|were assigned|was assigned|scored|reported)\b"
    r"|\b(?P<inverse>result(?:s|ed)? from|stem(?:s|med)? from|(?:was |were |is |are )?caused by|due to)\b"
    r"|\b(?P<cause>lead(?:s)? to|led to|result(?:s|ed)? in|caus(?:e|es|ed)|trigger(?:ed|s)?|"
    r"drives?|drove|limits?|lower(?:ed|s)?|increas(?:e|es|ed)|reduc(?:e|es|ed)|"
    r"improv(?:e|es|ed)|produc(?:e|es|ed)|affect(?:s|ed)?|predict(?:s|ed)?)\b", re.I)
IGNORE = set("the an of by in to for during on was is were are and with while than at from".split())
LABELS = {
    "comparison": "Check which group ranks higher or lower.",
    "assignment": "Check which group received or reported each outcome.",
    "cause": "Check which event is the cause and which is the outcome.",
}


def roles(sentence):
    """Use distinctive words on either side of a relation, ignoring shared ones."""
    def terms(text):
        return {w.casefold() for w in re.findall(r"\b[\w-]+\b", text)
                if w != 'a' and w.casefold() not in IGNORE}

    for i, m in enumerate(RELATION.finditer(sentence)):
        if i >= 16:
            break  # Bound pairwise work in very long sentences.
        left, right = terms(sentence[:m.start()]), terms(sentence[m.end():])
        kind = m.lastgroup
        if kind == "inverse":
            left, right, kind = right, left, "cause"
        yield kind, left - right, right - left


def risk(category, message, before, after):
    return dict(category=category, action="review", value=message, count=1,
                original=before, revised=after)


def sentence_changes(before, after):
    a, b = (Counter(re.findall(r"\b\w+\b", s.casefold())) for s in (before, after))
    removed, added = set(a-b), set(b-a)
    # An isolated, capitalized substitution in otherwise identical prose
    # often changes a surname, institution or place.
    if len(removed) == len(added) == 1:
        old, new = next(iter(removed)), next(iter(added))
        def name_match(text, word):
            return re.search(r"\b" + re.escape(word) + r"\b", text, re.I)
        x, y = name_match(before, old), name_match(after, new)
        if (x and y and x.group().istitle() and y.group().istitle()
                and before[:x.start()] == after[:y.start()]
                and before[x.end():] == after[y.end():]
                and (x.start() or re.match(r"\s+(?:[a-z]+s|et al)\b", before[x.end():]))):
            yield risk("possible_name", "Check the changed name or term.", before, after)
    for pos, neg in OPPOSITES:
        for old, new in ((pos, neg), (neg, pos)):
            if removed & old and added & new:
                x, y = min(removed & old), min(added & new)
                yield risk("direction", f"Check the change from “{x}” to “{y}”.", before, after)
                break
    # Compare explicit restrictions even when the connector survives.
    condition = r"\b(?:if|unless|provided that|as long as)\s+([^,;.!?]+)"
    clauses = [re.findall(condition, t.casefold()) for t in (before, after)]
    if all(clauses) and clauses[0] != clauses[1]:
        yield risk("conditions", "Check whether the same restriction still applies.", before, after)
    # A substitution can leave every quantity unchanged.
    substances = r"\b(?:treated with|exposed to|administered|prescribed|dosed with)\s+([\w-]+)"
    previous, current = (re.findall(substances, t.casefold()) for t in (before, after))
    if previous and current and previous != current:
        yield risk("treatment", "Check the substance or treatment used.", before, after)
    # Require movement in both directions across a comparable relation.
    # This also catches substitutions where the bag of words is unchanged.
    revised_roles = list(roles(after))
    for kind, subject, obj in roles(before):
        for other, new_subject, new_obj in revised_roles:
            if kind == other and subject & new_obj and obj & new_subject:
                yield risk("possible_role_swap", LABELS[kind], before, after)
                return


def review_changes(original, revised):
    # Avoid treating unrelated sentences as a pair after a split or merge.
    left, right = (re.split(r"(?<=[.!?])\s+", t.strip()) for t in (original, revised))
    if len(left) == len(right):
        for before, after in zip(left, right):
            if before != after:
                yield from sentence_changes(before, after)
    quantities = [re.findall(r"\b\d+(?:[.,]\d+)*\b", s) for s in (original, revised)]
    dates = [re.findall(r"\b(?:19|20)\d{2}\b", s) for s in (original, revised)]
    if dates[0] != dates[1] and Counter(dates[0]) == Counter(dates[1]):
        yield risk("date_order", "Check the order of the years.", *map(", ".join, dates))
    elif quantities[0] != quantities[1] and Counter(quantities[0]) == Counter(quantities[1]):
        yield risk("quantity_order", "Check which value belongs to each item.", *map(", ".join, quantities))
