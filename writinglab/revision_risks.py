"""Conservative English review cues. These are warnings, not entailment judgments."""
import re
from collections import Counter
from .meaning_cues import canonical, compare_order, meaning_changes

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
    ("supports supported support confirms confirmed confirm",
     "contradicts contradicted contradict refutes refuted refute"),
    ("before earlier", "after later"),
    ("included include includes", "excluded exclude excludes"),
    ("encourage encourages encouraged", "discourage discourages discouraged"),
    ("slight slightly small minor modest marginal marginally", "sharp sharply large major substantial substantially dramatic dramatically steep huge"),
    ("few rarely seldom", "many often frequently"),
    ("critics opponents", "supporters advocates"),
    ("advantage advantages benefit benefits", "disadvantage disadvantages drawback drawbacks"),
    ("agree agrees agreed", "disagree disagrees disagreed"),
]
OPPOSITES = [(set(a.split()), set(b.split())) for a, b in OPPOSITES]

RELATION = re.compile(
    r"\b(?P<comparison>than|below|above|outperform(?:ed|s)?|outliv(?:e|ed|es)|exceed(?:ed|s)?)\b"
    r"|\b(?P<assignment>receiv(?:e|ed|es)|took|were assigned|was assigned|scored|reported)\b"
    r"|\b(?P<inverse>(?:improved|worsened) (?:with|by)|result(?:s|ed)? from|stem(?:s|med)? from|(?:was |were |is |are )?caused by|due to)\b"
    r"|\b(?P<cause>lead(?:s)? to|led to|result(?:s|ed)? in|caus(?:e|es|ed)|trigger(?:ed|s)?|"
    r"drives?|drove|limits?|lower(?:ed|s)?|increas(?:e|es|ed)|reduc(?:e|es|ed)|"
    r"improv(?:e|es|ed)|worsen(?:s|ed)?|produc(?:e|es|ed)|affect(?:s|ed)?|predict(?:s|ed)?)\b"
    r"|\b(?P<direction>to|from)\b", re.I)
IGNORE = set("the an of by in to for during on was is were are and with while than at from".split())
# Words capitalised only because they open a sentence. Swapping one for another
# ("However" -> "Moreover", "This" -> "Our") is wording, not a changed name.
SENTENCE_OPENERS = set("""
a an the this that these those our their its his her my your we they it there here
however moreover furthermore additionally also thus therefore hence consequently
nevertheless nonetheless meanwhile overall finally first firstly second secondly third
lastly next then similarly likewise instead still yet besides indeed notably
importantly specifically generally typically in on at for as while although though
because since when after before during despite unlike like such many most some
several each every both all one nearly almost about around roughly few
""".split())
# A single capital letter usually names a group, arm or condition.
LABEL = re.compile(r"[A-Z]")
LABELS = {
    "comparison": "Check which group ranks higher or lower.",
    "assignment": "Check which group received or reported each outcome.",
    "cause": "Check which event is the cause and which is the outcome.",
    "direction": "Check who or what is on each side.",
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
        if kind == "direction":  # The order of years and values has its own check.
            left, right = ({w for w in side if not w.isdigit()} for side in (left, right))
        yield kind, left - right, right - left


def risk(category, message, before, after):
    return dict(category=category, action="review", value=message, count=1,
                original=before, revised=after)


# Compare the order as well as counts. Decisions can exchange objects
# without changing either word count ("approved X but rejected Y").
DECISION = re.compile(
    r"\b(?:(?P<yes>approv(?:e|es|ed|ing|al)|accept(?:s|ed|ing|ance)?|"
    r"upheld|uphold(?:s|ing)?|permit(?:s|ted|ting)?|allow(?:s|ed|ing)?|grant(?:s|ed|ing)?|authori[sz](?:e|es|ed|ing))"
    r"|overturn(?:s|ed|ing)?|revoke(?:s|d)?|reject(?:s|ed|ing|ion)?|den(?:y|ies|ied|ying|ial)|declin(?:e|es|ed|ing)|"
    r"prohibit(?:s|ed|ing)?|refus(?:e|es|ed|ing|al)|ban(?:s|ned|ning)?)\b", re.I
)


def decision_change(before, after):
    left, right = (list(DECISION.finditer(t)) for t in (before, after))
    for a, b in zip(left, right):
        if bool(a["yes"]) != bool(b["yes"]):
            return risk("decision", f"Check the change from “{a[0]}” to “{b[0]}”.", before, after)


def negated_clauses(text):
    clauses = re.split(r"\b(?:but|whereas|while|yet)\b|;", text, flags=re.I)
    return [bool(re.search(r"\b(?:not|no|never|cannot|failed to)\b|n['’]t\b", c, re.I))
            for c in clauses]


def sentence_changes(before, after):
    a, b = (Counter(re.findall(r"\b\w+\b", s.casefold())) for s in (before, after))
    removed, added = set(a-b), set(b-a)
    decision = decision_change(before, after)
    if decision:
        yield decision
    old, new = negated_clauses(before), negated_clauses(after)
    if len(old) == len(new) and old != new and sum(old) == sum(new):
        yield risk("negations", "Check which clause is negated.", before, after)
    # An isolated, capitalized substitution in otherwise identical prose
    # often changes a surname, institution or place.
    if len(removed) == len(added) == 1:
        old, new = next(iter(removed)), next(iter(added))
        def name_match(text, word):
            return re.search(r"\b" + re.escape(word) + r"\b", text, re.I)
        x, y = name_match(before, old), name_match(after, new)
        if (x and y and x.group().istitle() and y.group().istitle()
                and before[:x.start()] == after[:y.start()]
                and before[x.end():] == after[y.end():]):
            opening = not before[:x.start()].strip() or before[:x.start()].rstrip()[-1] in ".!?:;\"“("
            if opening and old in SENTENCE_OPENERS and new in SENTENCE_OPENERS:
                pass
            elif LABEL.fullmatch(x.group()) and LABEL.fullmatch(y.group()):
                yield risk("possible_label", "Check which group or condition is meant.", before, after)
            else:
                yield risk("possible_name", "Check the changed name or term.", before, after)
    same_order = compare_order(canonical(before), canonical(after)) == "same"
    for pos, neg in OPPOSITES:
        if same_order and "before" in pos:
            continue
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
    for category, message in meaning_changes(before, after):
        yield risk(category, message, before, after)
    revised_roles = list(roles(after))
    for kind, subject, obj in roles(before):
        for other, new_subject, new_obj in revised_roles:
            if kind == other and subject & new_obj and obj & new_subject:
                yield risk("possible_role_swap", LABELS[kind], before, after)
                return


def changed_text(original, revised):
    """Cancel unchanged sentences one occurrence at a time, even after reordering.

    Keep changed runs together across splits and merges. Avoid comparing
    unrelated sentences solely because they appeared at the same index.
    """
    left, right = (re.split(r"(?<=[.!?])\s+", t.strip()) for t in (original, revised))
    common = Counter(left) & Counter(right)

    def remaining(sentences):
        matched = common.copy()
        for sentence in sentences:
            if matched[sentence]:
                matched[sentence] -= 1
            else:
                yield sentence

    a, b = list(remaining(left)), list(remaining(right))
    return a, b


def changed_pairs(a, b):
    if not a and not b:
        return
    if min(len(a), len(b)) <= 1:
        yield " ".join(a), " ".join(b)
        return

    # In a many-to-many edit use shared words as anchors. Assign each
    # sentence to its strongest counterpart, allowing several per group.
    def words(sentence):
        return set(re.findall(r"\w+", sentence.casefold())) - IGNORE

    short, long = (a, b) if len(a) <= len(b) else (b, a)
    keys = [words(s) for s in short]
    groups = [[] for _ in short]
    for index, sentence in enumerate(long):
        query = words(sentence)
        def similarity(i):
            hits = len(keys[i] & query)
            return (hits / max(1, len(keys[i]) + len(query)), -abs(i-index))
        groups[max(range(len(keys)), key=similarity)].append(sentence)
    for sentence, group in zip(short, groups):
        pair = sentence, " ".join(group)
        yield pair if short is a else pair[::-1]


def review_changes(pairs, residual):
    for before, after in pairs:
        yield from sentence_changes(before, after)
    # Only compare the residual text. Moving an intact sentence with its
    # dates and quantities has no effect on the remaining sequences.
    for category, message, years in (
        ("date_order", "Check the order of the years.", True),
        ("quantity_order", "Check which value belongs to each item.", False),
    ):
        values = [[n for n in re.findall(r"\b\d+(?:[.,]\d+)*\b", text)
                   if bool(re.fullmatch(r"(?:19|20)\d{2}", n)) == years]
                  for text in residual]
        if values[0] != values[1] and Counter(values[0]) == Counter(values[1]):
            yield risk(category, message, *map(", ".join, values))
