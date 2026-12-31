"""Broader review cues for English rewrites: who, when, how much, how sure, and according to whom.

Like the rest of the preservation checks these are warnings for the student, not proof that a meaning
changed or stayed the same. Each check compares classes of words, so swapping one word for a true
synonym ("nearly" for "almost") stays quiet while crossing a class ("nearly" to "more than") does not.
"""
import re
from collections import Counter

I = re.IGNORECASE
NUMBER = (r"(?=\d|(?:a |one |two |three |four |five |six |seven |eight |nine |ten |twelve |twenty |thirty |forty |fifty |"
          r"sixty |seventy |eighty |ninety )?(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|half|"
          r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|third|quarter)\b)")

# Synonyms rewritten to one form before the older word-by-word checks run.
SYNONYMS = [(re.compile(pattern, I), value) for pattern, value in [
    (r"\b(?:every|each) day\b", "daily"), (r"\b(?:every|each) week\b", "weekly"),
    (r"\b(?:every|each) month\b", "monthly"), (r"\b(?:every|each) year\b|\bannually\b", "yearly"),
    (r"\b(?:every|each) hour\b", "hourly"),
    (r"\bprior to\b", "before"), (r"\bsubsequent to\b", "after"),
    (r"\b(?:the|a) (?:large |vast |great )?majority of\b", "most"), (r"\b(?:only|just) a few\b", "few"),
    (r"\b(?:perhaps|maybe)\b", "possibly"), (r"\bseem(s|ed)?\b", r"appear\1"),
    (r"\bcorrelate[sd]? with\b|\b(?:linked|related|tied) (?:to|with)\b|\bcorrelated with\b", "associated with"),
    (r"\b(?:almost|nearly)\b", "nearly"),
    (r"\b(?:about|around|roughly|some|circa) (?=\d)", "approximately "),
]]


def canonical(text):
    for pattern, value in SYNONYMS:
        text = pattern.sub(value, text)
    return text


def classes(**patterns):
    return {name: re.compile(pattern, I) for name, pattern in patterns.items()}


def counts(table, text):
    return Counter({name: len(pattern.findall(text)) for name, pattern in table.items()}) + Counter()


FREQUENCY = classes(hourly=r"\bhourly\b", daily=r"\bdaily\b", weekly=r"\bweekly\b", monthly=r"\bmonthly\b", yearly=r"\byearly\b")
SHARE = classes(
    double=r"\b(?:doubl(?:e|es|ed|ing)|twice|two[- ]?fold)\b", triple=r"\b(?:tripl(?:e|es|ed|ing)|threefold|three times)\b",
    half=r"\b(?:half|halv(?:e|es|ed|ing)|50 ?%|50 per ?cent)(?!\w)", quarter=r"\b(?:quarters?|25 ?%|25 per ?cent)(?!\w)",
    third=r"\b(?:(?:a|one)[- ]third|two[- ]thirds)\b")
BOUND = classes(
    minimum=r"\b(?:at least|no (?:fewer|less) than|a minimum of) " + NUMBER,
    maximum=r"\b(?:at most|up to|no more than|a maximum of) " + NUMBER,
    over=r"\b(?:over|more than|above|exceeding|in excess of) " + NUMBER,
    under=r"\b(?:under|fewer than|less than|below) " + NUMBER,
    nearly=r"\bnearly " + NUMBER, exactly=r"\b(?:exactly|precisely) " + NUMBER)
TOTAL = classes(each=r"\b(?:each|every|apiece|per)\b", total=r"\b(?:in total|altogether|combined|overall total)\b")
CAUSE = re.compile(r"\b(?:because|due to|owing to|as a result of|thanks to|therefore|consequently|hence)\b", I)
CONTRAST = re.compile(r"\b(?:although|though|even though|despite|in spite of|nevertheless|nonetheless|regardless of)\b", I)
CERTAIN = re.compile(
    r"\b(?:prov(?:e|es|ed|en|ing)|demonstrat(?:e|es|ed|ing)|clearly|certainly|definitely|undoubtedly|undeniably|obviously|"
    r"unquestionably|always|inevitably|invariably|guarantee(?:s|d)?|ensur(?:e|es|ed)|(?:is|are|was|were) known to|"
    r"establish(?:es|ed)? that|determin(?:e|es|ed)|without (?:a )?doubt)\b", I)
HEDGE = re.compile(
    r"\b(?:may|might|could|possibly|probably|likely|appear(?:s|ed)?|suggest(?:s|ed)?|indicat(?:e|es|ed)|impl(?:y|ies|ied)|"
    r"hint(?:s|ed)?|signs?|point(?:s|ed)? to|tend(?:s|ed)?|generally|usually|typically|often|sometimes|largely|mostly|partly|"
    r"argu(?:e|es|ed)|claim(?:s|ed)?|contend(?:s|ed)?|believe[sd]?|(?:is|are|was|were) (?:thought|believed|said|considered) to|"
    r"contribut(?:e|es|ed)|help(?:s|ed)?|associated|possible|possibility|potential(?:ly)?)\b", I)

STOP = set("""a an the of by in to for during on was is were are be been being and with while whereas but or than at from as it
its their there this that these those they he she we our his her had has have did do does not also then so into each every
both who which when where after before once if""".split())
FILLER = STOP | set("""very really quite rather just actually basically simply indeed however moreover furthermore additionally therefore thus
overall fact order total well currently already even still certain various own such more most same""".split())


def stem(word):
    word = word.casefold()
    for end in ("ies", "ied"):
        if word.endswith(end) and len(word) > 5:
            return word[:-3] + "y"
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 4 and not word.endswith("ss"):
            word = word[:-len(end)]
            break
    return word[:-1] if word.endswith("e") and len(word) > 4 else word


def terms(text, ignore=STOP):
    return {stem(w) for w in re.findall(r"[A-Za-z0-9][\w'-]*", text) if w.casefold() not in ignore}


def event_order(text):
    """(earlier, later) words for one simple time relation, or None."""
    opening = re.match(r"\s*(before|after|once)\b([^,]+),(.+)", text, I | re.S)
    if opening:
        word, one, two = opening.groups()
        return (terms(two), terms(one)) if word.casefold() == "before" else (terms(one), terms(two))
    found = re.findall(r"\b(before|after|once)\b|\bfirst\b[^.;]*?\b(then)\b", text, I)
    if len(found) != 1:
        return None
    if found[0][1]:
        left, right = re.split(r"\bthen\b", text, maxsplit=1, flags=I)
        return terms(left, STOP | {"first"}), terms(right, STOP | {"first"})
    word = found[0][0]
    left, right = re.split(rf"\b{word}\b", text, maxsplit=1)
    return (terms(left), terms(right)) if word.casefold() == "before" else (terms(right), terms(left))


def compare_order(before, after):
    """'same', 'swapped' or None when the two texts do not both state one simple order."""
    a, b = event_order(before), event_order(after)
    if not a or not b:
        return None
    only_a, only_b = (a[0] - a[1], a[1] - a[0]), (b[0] - b[1], b[1] - b[0])
    same = len(only_a[0] & only_b[0]) + len(only_a[1] & only_b[1])
    swapped = len(only_a[0] & only_b[1]) + len(only_a[1] & only_b[0])
    return "same" if same > swapped else "swapped" if swapped > same else None


def regrouped(before, after):
    """True when two clauses exchange a part: "A used X and B used Y" -> "A used Y and B used X"."""
    def clauses(text):
        parts = [terms(p) for p in re.split(r"\b(?:and|while|whereas|but)\b|[;,]", text, flags=I)]
        return [p for p in parts if p][:8]

    old, new = clauses(before), clauses(after)
    for i, a in enumerate(old):
        for b in old[i + 1:]:
            left, right = a - b, b - a
            for j, c in enumerate(new):
                for d in new[j + 1:]:
                    x, y = c - d, d - c
                    if left & x and left & y and right & x and right & y:
                        return True
    return False


REPORT = (r"(?:argu(?:e|es|ed)|claim(?:s|ed)?|stat(?:e|es|ed)|sa(?:y|ys|id)|believ(?:e|es|ed)|contend(?:s|ed)?|not(?:e|es|ed) that|"
          r"report(?:s|ed)?|describ(?:e|es|ed)|explain(?:s|ed)?|recommend(?:s|ed)?|conclud(?:e|es|ed)|complain(?:s|ed)?|"
          r"maintain(?:s|ed)? that|propos(?:e|es|ed)|warn(?:s|ed)?|insist(?:s|ed)?|admit(?:s|ted)?|criticis(?:e|es|ed)|criticiz(?:e|es|ed))")
SPEAKERS = [re.compile(p, I) for p in (
    r"\baccording to (?:the |a |an |some |many |most )?((?:[\w'-]+ ){0,2}?[\w'-]+)(?=[,.;]|$)",
    r"\b([\w'-]+)(?= (?:also |have |has |had )?" + REPORT + r"\b)",
    r"\b" + REPORT + r"\b[^.;,]*? by (?:the |some |many |most )?([\w'-]+)",
)]
NOT_SPEAKERS = STOP | set("""was were is are been be being will would can could may might must should that which who the a an only also not never cannot results result data
evidence findings finding figures estimates readings observations records self previously widely""".split())
WORKS = set("report paper article study text essay document publication book chapter".split())


def speakers(text):
    out = set()
    for pattern in SPEAKERS:
        for match in pattern.finditer(text):
            word = match.group(1).split()[-1].casefold()
            if word == "we":
                out.add("we")
            elif word not in NOT_SPEAKERS and not word.endswith("ly"):
                name = stem(word)
                out.add("a written work" if word in WORKS else "author" if name in ("author", "writer") else name)
    return out


FIRST = re.compile(r"\b(?:[Ww]e|[Oo]urs?|us|[Mm]y|I)\b")
INTRODUCTION = re.compile(r"\b(?:after all|above all|all in all|most importantly|all things considered|in fact|of course|"
                          r"for example|for instance|in addition|as a result|on the other hand|in other words)\b,?", I)
OTHERS = re.compile(r"\b(?:they|their|theirs|his|her|hers)\b", I)


def only_shortened(before, after):
    """Words with content that were cut while everything else stayed in place."""
    a, b = (re.findall(r"[\w'-]+", t.casefold()) for t in (before, after))
    if not b or len(b) >= len(a):
        return []
    position, lost = 0, []
    for word in a:
        if position < len(b) and word == b[position]:
            position += 1
        else:
            lost.append(word)
    if position < len(b):
        return []
    return [w for w in lost if w not in FILLER and stem(w) not in terms(after)]


def meaning_changes(before, after):
    """Yield (category, message) for one changed pair of statements."""
    # Spell out "couldn't" as "could not", so that the hedge is still seen.
    a, b = (re.sub(r"n['’]t\b", " not", re.sub(r"\b(ca)(?=n['’]t\b)", "can", canonical(t), flags=I), flags=I) for t in (before, after))
    if a.casefold().strip() == b.casefold().strip():
        return
    if compare_order(a, b) == "swapped":
        yield "order_of_events", "Check which event came first."
    elif regrouped(a, b):
        yield "possible_role_swap", "Check who or what each part belongs to."
    for category, table, message in (
        ("frequency", FREQUENCY, "Check how often this happened."),
        ("quantity", SHARE, "Check the share or multiple."),
        ("quantity", BOUND, "Check the limit, for example “at least”, “up to” or “more than”."),
    ):
        if counts(table, a) != counts(table, b):
            yield category, message
    x, y = counts(TOTAL, a), counts(TOTAL, b)
    if x["each"] and y["total"] > x["total"] or x["total"] and y["each"] > x["each"] and not y["total"]:
        yield "quantity", "Check whether the amount is for each item or in total."
    if CONTRAST.search(a) and CAUSE.search(b) and not CONTRAST.search(b) and not CAUSE.search(a) \
            or CAUSE.search(a) and CONTRAST.search(b) and not CAUSE.search(b) and not CONTRAST.search(a):
        yield "relation", "Check the change between a reason and a contrast."
    sure = len(CERTAIN.findall(b)) > len(CERTAIN.findall(a))
    old, new = speakers(a), speakers(b)
    # "Lopez argues" -> "according to Lopez" keeps the claim as someone's view.
    unhedged = bool(HEDGE.search(a)) and not HEDGE.search(b) and not new
    if sure or unhedged and not re.search(r"\b(?:not|no|never|cannot)\b", b, I):
        yield "certainty", "The suggestion may sound more certain than your text."
    if old and not new and not (FIRST.search(a) and FIRST.search(b)):
        yield "attribution", "Check that the text still says whose view this is."
    elif old and new and not old & new:
        yield "attribution", "Check who said or found this."
    elif FIRST.search(a) and not FIRST.search(b) and len(OTHERS.findall(b)) > len(OTHERS.findall(a)) \
            or FIRST.search(b) and not FIRST.search(a) and len(OTHERS.findall(a)) > len(OTHERS.findall(b)):
        yield "attribution", "Check whose work or view this is."
    lost = only_shortened(INTRODUCTION.sub(" ", a), INTRODUCTION.sub(" ", b))
    if lost:
        yield "detail_removed", "Check the removed detail: " + ", ".join(lost[:6]) + "."
