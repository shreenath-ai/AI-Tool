"""Sentences that might sound like AI, found with a list of stock phrases.

This is a plain word list. It never uses the AI detector, and a mark says nothing about who wrote the sentence:
people write like this too.
"""
import re

STOCK_VERSION = "stock-phrases-v1"

# Openers that can be taken off without changing what the sentence claims.
OPENERS = [
    r"it (?:is|should be) (?:important|worth|essential|crucial|interesting|necessary)(?: to)? (?:note|noting|mention|mentioning|remember|recognise|recognize|emphasise|emphasize|highlight|understand)(?:ing)? that",
    r"it (?:must|should|can) be (?:noted|mentioned|emphasised|emphasized) that",
    r"in conclusion, it can be (?:seen|said|concluded) that", r"it can be (?:seen|said|concluded) that",
    r"it goes without saying that", r"needless to say,?", r"at the end of the day,?", r"when all is said and done,?",
    r"in today['’]s (?:\w+[- ]?){1,3} (?:world|society|era|age|landscape|environment),?",
    r"in (?:an|the|this) (?:ever-evolving|ever-changing|fast-paced|rapidly (?:evolving|changing)) (?:world|society|era|landscape|environment),",
]
# One of these is enough to point at a sentence.
STRONG = [
    r"(?:rich|intricate|complex|vibrant) tapestry(?: of)?", r"(?:serves?|stands?) as a testament to", r"(?:is|are) a testament to",
    r"delv(?:e|es|ed|ing) (?:into|deeper)", r"navigat(?:e|es|ed|ing) the (?:complexities|challenges|intricacies|landscape)(?: of)?",
    r"ever-evolving", r"ever-changing landscape", r"(?:intricate|complex|delicate) interplay", r"in the realm of", r"a myriad of",
    r"play(?:s|ed|ing)? an? (?:crucial|pivotal|vital) role(?: in)?",
    r"shed(?:s|ding)? (?:new )?light on", r"pav(?:e|es|ed|ing) the way for", r"(?:harness|unlock|unleash)(?:es|ed|ing)? the (?:full )?(?:power|potential)(?: of)?",
    r"at the forefront of", r"a beacon of", r"(?:deep|deeper) dive into", r"game[- ]changer", r"cannot be overstated",
    r"underscor(?:e|es|ed|ing) the (?:importance|need|significance|necessity)(?: of| for)?", r"highlight(?:s|ed|ing)? the (?:importance|significance) of",
    r"foster(?:s|ed|ing)? a (?:sense|culture) of", r"holistic (?:approach|understanding)", r"the ever-growing",
    r"stark reminder", r"double-edged sword", r"not only\b[^.?!]{3,90}\bbut also", r"in the (?:digital|modern) age",
]
# Ordinary words. Only two or more different ones in one sentence point at it. Measured on 600 human papers from
# before ChatGPT: "a wide range of" and "an important role" are as common there as in AI text, so they belong here.
WEAK = [
    r"play(?:s|ed|ing)? an? (?:key|significant|central|important) role(?: in)?", r"a wide (?:array|range) of", r"comprehensive (?:approach|understanding)",
    r"furthermore", r"moreover", r"additionally", r"multifaceted", r"underscores?", r"holistic", r"comprehensive", r"pivotal", r"crucial",
    r"robust", r"seamless(?:ly)?", r"leverag(?:e|es|ed|ing)", r"foster(?:s|ed|ing)?", r"nuanced", r"intricate", r"meticulous(?:ly)?", r"profound(?:ly)?",
    r"transformative", r"landscape", r"paramount", r"invaluable", r"overarching", r"notably", r"ultimately", r"in conclusion", r"plethora",
    r"embark(?:s|ed|ing)?", r"empower(?:s|ed|ing)?", r"elevat(?:e|es|ing)", r"synerg(?:y|ies)", r"cutting-edge", r"vibrant", r"indelible",
]


def compiled(patterns):
    return [re.compile(r"(?<![\w-])(?:" + p + r")(?![\w-])", re.I) for p in patterns]


STRONG_RE, WEAK_RE = compiled(STRONG), compiled(WEAK)
OPENER_RE = re.compile(r"^(?:(?:furthermore|moreover|additionally|however|therefore|thus|finally|overall|ultimately), )?(?P<opener>" + "|".join(OPENERS) + r")\s*", re.I)
MIDDLE_RE = compiled(OPENERS[:3])
QUOTED = re.compile(r"[\"“][^\"”]*[\"”]")

ABBREVIATION = re.compile(r"(?:^|[\s(\[])(?:et al|e\.g|i\.e|cf|pp?|vol|vols|no|nos|eds?|fig|figs|dr|mr|mrs|ms|prof|st|vs|etc|approx|ch|sec|para|eq|[A-Z]|[A-Z]\.[A-Z])\.$", re.I)
BOUNDARY = re.compile(r"[.!?]+[\"”’')\]]*(?=\s)")


def sentences(text):
    """(start, end) of each sentence in one paragraph, without the white space between them."""
    spans, start = [], 0
    for match in BOUNDARY.finditer(text):
        rest = text[match.end():].lstrip()
        if match.group() == "." and ABBREVIATION.search(text[start:match.end()]) and not re.match(r"(?:The|This|These|It|In|However|We|They|There)\b", rest):
            continue
        if rest and not re.match(r"[\"“‘'(\[]?[A-Z0-9]", rest):
            continue
        spans.append((start, match.end()))
        start = len(text) - len(rest)
    if text[start:].strip():
        spans.append((start, len(text.rstrip())))
    return spans


def stock_phrases(sentence):
    """The phrases that make this sentence worth a look, or an empty list. Words inside quotation marks are not the student's."""
    own = QUOTED.sub(lambda m: " " * len(m.group()), sentence)
    found, taken = [], []
    def add(match, strong):
        if not any(a < match.end() and match.start() < b for a, b in taken):
            taken.append(match.span())
            found.append((match.start(), " ".join(match.group().split()).rstrip(","), strong))
    opener = OPENER_RE.match(own)
    if opener:
        taken.append(opener.span("opener"))
        found.append((opener.start("opener"), opener.group("opener").strip().rstrip(","), True))
    for pattern in MIDDLE_RE + STRONG_RE:
        for match in pattern.finditer(own):
            add(match, True)
    for pattern in WEAK_RE:
        for match in pattern.finditer(own):
            add(match, False)
    if not any(strong for _, _, strong in found) and len({phrase.lower() for _, phrase, _ in found}) < 2:
        return []
    return [phrase for _, phrase, _ in sorted(found)]


def without_opener(sentence):
    """The sentence without its empty opener, or None when it has none or too little would be left."""
    match = OPENER_RE.match(sentence)
    if not match:
        return None
    link, rest = sentence[:match.start("opener")], sentence[match.end():].lstrip(" ,")
    if len(rest.split()) < 4:
        return None
    return link + rest if link else rest[0].upper() + rest[1:]  # "However," stays


def reason(phrases):
    shown = [f"“{p}”" for p in phrases[:3]]
    listed = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
    return f"{listed} {'is a stock phrase' if len(shown) == 1 else 'are stock phrases'} that AI writing uses a lot."


# Fixed plain replacements. They change only the stock phrase, so the rest of the sentence stays word for word.
ROLE = r"play an? (?:crucial|pivotal|vital|key|significant|central|important) role in"
PLAIN = [
    (r"to shed (?:new )?light on", "to help explain"),
    (r"(?:paramount|pivotal) importance", "great importance"),
    (r"in (?:an|the) (?:ever-evolving|ever-changing) landscape of", "in"),
    (r"plays an? (?:crucial|pivotal|vital|key|significant|central|important) role in", "is important in"),
    (r"(?<=may )" + ROLE, "be important in"), (r"(?<=can )" + ROLE, "be important in"), (r"(?<=could )" + ROLE, "be important in"), (r"(?<=might )" + ROLE, "be important in"),
    (r"(?<=will )" + ROLE, "be important in"), (r"(?<=would )" + ROLE, "be important in"), (r"(?<=should )" + ROLE, "be important in"), (r"(?<=must )" + ROLE, "be important in"),
    (r"(?<=to )" + ROLE, "be important in"), (r"(?<=[a-z]s )" + ROLE, "are important in"),
    (r"(?:serves|stands) as a testament to|is a testament to", "shows"), (r"(?:serve|stand) as a testament to|are a testament to", "show"),
    (r"delves (?:into|deeper into)", "examines"), (r"delve (?:into|deeper into)", "examine"), (r"delved (?:into|deeper into)", "examined"), (r"delving (?:into|deeper into)", "examining"),
    (r"navigating the (?:complexities|challenges|intricacies) of", "dealing with"), (r"navigate the (?:complexities|challenges|intricacies) of", "deal with"),
    (r"(?:intricate|complex|delicate) interplay", "complex relationship"), (r"in the realm of", "in"), (r"(?:a myriad|a plethora|a wide (?:array|range)) of(?= (?:[\w-]+ ){0,2}[\w-]*[^\Ws]s\b)", "many"),
    (r"sheds (?:new )?light on", "helps to explain"), (r"shed (?:new )?light on", "help to explain"), (r"shedding (?:new )?light on", "helping to explain"),
    (r"paved the way for", "opened the way for"), (r"harness(?:es)? the (?:full )?(?:power|potential) of", "use"), (r"harnessing the (?:full )?(?:power|potential) of", "using"),
    (r"(?:highlights|underscores) the (importance|need|significance|necessity)", r"shows the \1"), (r"(?:highlight|underscore) the (importance|need|significance|necessity)", r"show the \1"),
    (r"(?:highlighted|underscored) the (importance|need|significance|necessity)", r"showed the \1"),
    (r"(?:comprehensive and holistic|holistic and comprehensive|holistic|comprehensive) approach", "broad approach"), (r"(?:holistic|comprehensive) understanding", "full understanding"),
    (r"(?:rich|vibrant|intricate|complex) tapestry of", "variety of"), (r"the ever-growing", "the growing"), (r"in the digital age", "today"), (r"in the modern age", "today"),
    (r"furthermore|moreover|additionally", "also"), (r"multifaceted|intricate", "complex"), (r"underscores", "shows"), (r"pivotal|paramount", "very important"),
    (r"leveraging", "using"), (r"leverages", "uses"), (r"leveraged", "used"), (r"meticulous", "careful"), (r"meticulously", "carefully"),
    (r"plethora", "large number"), (r"overarching", "main"), (r"invaluable", "very useful"),
]
PLAIN_RE = [(re.compile(r"(?<![\w-])(?P<article>an? )?(?P<old>" + old.replace("(importance", "(?P<noun>importance") + r")(?![\w-])", re.I), new.replace("\\1", r"\g<noun>")) for old, new in PLAIN]


def plain_words(sentence):
    """The sentence with its stock phrases replaced by fixed plain words, or None when that is not enough."""
    text = without_opener(sentence) or sentence
    for pattern, new in PLAIN_RE:
        quotes = [m.span() for m in QUOTED.finditer(text)]
        def swap(match):
            if any(a <= match.start() < b for a, b in quotes):
                return match.group()
            article, value = match.group("article") or "", match.expand(new)
            if article and new.startswith("many"):
                return match.group()
            if article:  # a complex, an important: only the article in front of a changed word
                article = article[0] + ("n " if value[0] in "aeio" else " ")
            return article + (value[0].upper() + value[1:] if match.group("old")[0].isupper() else value)
        text = pattern.sub(swap, text)
    if text == sentence or stock_phrases(text) or re.search(r"\bmore broad\b|\balso\b.*\balso\b|\bhelps? to help\b|\bvery important\b.*\bvery important\b|\bvery very\b|\b(a|many|the|also) \1\b|\b(\w{4,})(?: and|,) \2\b", text, re.I):
        return None
    return text
