"""Source similarity: exact runs, close rewording, and quotation/reference-list handling.

`coverage` keeps its original meaning (exact runs, every word counted). `match_coverage` adds close
rewording and leaves out cited quotations and the reference list; those exclusions are always reported.
"""
import re
from bisect import bisect_left
from collections import defaultdict
from difflib import SequenceMatcher
from .text import tokens, sha, TOKENIZER_VERSION, NORMALIZER_VERSION

NEAR_VERSION = "near-match-v4"
QUOTE_VERSION = "quote-citation-v1"
SEED = 2            # words in a seed sequence (each seed needs a content word)
GAP = 4             # unmatched words allowed between seeds
INDEL = 3           # words inserted or deleted between seeds
DENSITY = 0.6       # identical words / words in the passage
MIN_CONTENT = 6     # identical non-stopwords in the passage
COMMON_SEED = 20    # a seed repeated more often in one source carries no evidence
PIECE = 4           # identical words in a moved piece (joined pieces must still pass the passage rules)
PIECE_CONTENT = 3   # identical non-stopwords in a moved piece
JOIN_GAP = 8        # unmatched document words allowed between joined pieces
MOVED_EXTRA = 4     # joined moved pieces need this many identical words more than one passage does
WINDOW = 2.0        # source stretch used by joined pieces, as a multiple of the joined document passage
HALF_DENSITY = 0.45 # identical-word share allowed for skip-pair passages, which need twice the evidence

STOPWORDS = frozenset("""a an the and or but if then than so of in on at to for from by with without about into over
under between among through during before after above below up down out off again further once is are was were be been
being am do does did doing have has had having it its this that these those there here which who whom whose what when
where why how as not no nor only own same such too very can could may might must shall should will would i me my we our
you your he him his she her they them their also each other some any all both more most few many much one""".split())


def stem(word):
    """Light, symmetric suffix folding so 'studies'/'study' and 'showed'/'shows' align."""
    if len(word) <= 4 or word in STOPWORDS:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    for suffix in ("ing", "ed", "es", "ly", "s"):
        if word.endswith(suffix) and not word.endswith("ss") and len(word) - len(suffix) >= 3:
            return word[:-len(suffix)]
    return word

def merge_spans(spans):
    out = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out

def compare(document, references, n=5, minimum=12):
    if not 2 <= n <= 20 or not n <= minimum <= 100:
        raise ValueError("Invalid matching configuration")
    words = tokens(document)
    index = defaultdict(list)
    prepared = []
    doc_sequences = {tuple(w["value"] for w in words[i:i+n]) for i in range(len(words)-n+1)}
    evidence = []
    for source in references:
        other = tokens(source["text"])
        prepared.append(other)
        sequences = set()
        k = len(prepared) - 1
        for j in range(len(other) - n + 1):
            seq = tuple(w["value"] for w in other[j:j + n])
            index[hash(seq)].append((k, j, seq))
            sequences.add(seq)
        shared = len(doc_sequences & sequences)
        union = len(doc_sequences) + len(sequences) - shared
        evidence.append({key: value for key, value in source.items() if key != "text"} |
                        {"text_sha256": sha(source["text"]), "shared_sequences": shared,
                         "union_sequences": union, "jaccard": shared / union if union else None})
    found, intervals = [], []
    seen = set()
    for i in range(len(words) - n + 1):
        seq = tuple(w["value"] for w in words[i:i + n])
        for k, j, actual in index.get(hash(seq), []):
            if seq != actual:
                continue  # Verify after hashing; hashes never constitute evidence.
            other = prepared[k]
            if i and j and words[i - 1]["value"] == other[j - 1]["value"]:
                continue  # Only extend maximal left boundaries.
            length = n
            while i + length < len(words) and j + length < len(other) and words[i + length]["value"] == other[j + length]["value"]:
                length += 1
            key = (i, i + length, k, j)
            if length < minimum or key in seen:
                continue
            seen.add(key)
            a, b = words[i]["start"], words[i + length - 1]["end"]
            c, d = other[j]["start"], other[j + length - 1]["end"]
            intervals.append((i, i + length))
            found.append({"start": a, "end": b, "source_start": c, "source_end": d,
                          "words": length, "source_id": references[k]["id"],
                          "excerpt": document[a:b], "source_excerpt": references[k]["text"][c:d]})
            if len(found) > 3000:
                raise ValueError("MATCH_LIMIT: Too many matches; reduce the reference collection.")
    exact_by_source = defaultdict(list)
    for match_interval, match in zip(intervals, found):
        exact_by_source[match["source_id"]].append(match_interval)
    stems = [stem(w["value"]) for w in words]
    for k, other in enumerate(prepared):
        for match in near_matches(stems, [stem(w["value"]) for w in other], minimum):
            i, end, j, source_end, identical, reordered = match
            if any(a <= i and end <= b for a, b in exact_by_source[references[k]["id"]]):
                continue  # Already reported as one exact run.
            a, b = words[i]["start"], words[end - 1]["end"]
            c, d = other[j]["start"], other[source_end - 1]["end"]
            found.append({"start": a, "end": b, "source_start": c, "source_end": d, "words": end - i,
                          "identical_words": identical, "kind": "near", "reordered": reordered, "source_id": references[k]["id"],
                          "excerpt": document[a:b], "source_excerpt": references[k]["text"][c:d], "_interval": (i, end)})
            if len(found) > 3000:
                raise ValueError("MATCH_LIMIT: Too many matches; reduce the reference collection.")
    for match_interval, match in zip(intervals, found):
        match.update(kind="exact", identical_words=match["words"], _interval=match_interval)
    merged = merge_spans(intervals)
    matched = sum(b - a for a, b in merged)
    annotated = annotate(document, words, found)
    return {"coverage": 100 * matched / len(words) if words and evidence else None, "matched_words": matched,
            "eligible_words": len(words), "state": "not_assessable" if not words else ("assessed" if evidence else "sources_unavailable"),
            "matches": found, "spans": [{"start": words[a]["start"], "end": words[b - 1]["end"]} for a, b in merged],
            "sources": evidence,
            "match_coverage": 100 * annotated["counted"] / len(words) if words and evidence else None,
            "breakdown": annotated["breakdown"], "highlight_spans": annotated["spans"],
            "quotations": annotated["quotations"], "reference_list": annotated["reference_list"],
            "configuration": {"version": "exact-jaccard-v2", "n": n, "minimum": minimum, "tokenizer": TOKENIZER_VERSION, "normalizer": NORMALIZER_VERSION,
                              "near": {"version": NEAR_VERSION, "seed": SEED, "gap": GAP, "indel": INDEL, "density": DENSITY,
                                       "min_content_words": MIN_CONTENT, "minimum": minimum, "piece": PIECE,
                                       "piece_content_words": PIECE_CONTENT, "join_gap": JOIN_GAP, "join_window": WINDOW,
                                       "moved_minimum": minimum + MOVED_EXTRA, "skip_pair_minimum": 2 * minimum,
                                       "skip_pair_content_words": 2 * MIN_CONTENT, "skip_pair_density": HALF_DENSITY},
                              "quotations": QUOTE_VERSION},
            "label": "Matching text against supplied/retrieved sources: exact runs and close rewording"}


def near_matches(document, source, minimum):
    """Chain short shared word sequences into reworded passages, then join moved pieces.

    A passage needs at least `minimum` identical words, as an exact run does, so short stock phrases and shared
    title terms do not count. Returns (start, end, source_start, source_end, identical_words, reordered) in word
    positions. Changing up to every third word, swapping neighbouring words every few words, and small insertions
    and deletions are found. Copied pieces shorter than `minimum` whose order was changed (moved clauses or
    sentences) are joined when they sit next to each other in the document and all come from one short stretch
    of the source; together they need `minimum + MOVED_EXTRA` identical words and pass the other passage rules,
    because a stock phrase next to a shared title term can look like two moved pieces. A copy with every second
    word changed shares no neighbouring word pairs, so it is chained from pairs one word apart ("skip pairs");
    such a passage may have only 45% identical words but needs twice the evidence (2 x `minimum` identical words,
    2 x MIN_CONTENT content words). Synonym-heavy paraphrase is not found.
    """
    pieces = []
    for start, end, source_start, source_end, identical in chain_pieces(document, source, shortest=PIECE):
        content = sum(document[x] not in STOPWORDS for x in identical)
        if len(identical) / (end - start) < DENSITY:
            continue
        if len(identical) >= minimum and content >= MIN_CONTENT or (len(identical) >= PIECE and content >= PIECE_CONTENT):
            pieces.append((start, end, source_start, source_end, identical, content))
    results = [(a, b, c, d, len(same), False) for a, b, c, d, same, content in pieces
               if len(same) >= minimum and content >= MIN_CONTENT]
    for group in join_moved_pieces(pieces):
        if len(group) < 2 or not any_reordered(group):
            continue
        start, end = group[0][0], max(piece[1] for piece in group)
        identical = sum(len(piece[4]) for piece in group)
        content = sum(piece[5] for piece in group)
        if identical >= minimum + MOVED_EXTRA and content >= MIN_CONTENT and identical / (end - start) >= DENSITY:
            results.append((start, end, min(p[2] for p in group), max(p[3] for p in group), identical, True))
    for start, end, source_start, source_end, identical in chain_pieces(document, source, step=2, shortest=2 * minimum):
        content = sum(document[x] not in STOPWORDS for x in identical)
        if len(identical) >= 2 * minimum and content >= 2 * MIN_CONTENT and len(identical) / (end - start) >= HALF_DENSITY:
            results.append((start, end, source_start, source_end, len(identical), False))
    kept = []
    for match in sorted(results, key=lambda m: (m[0] - m[1], m[0])):
        if not any(k[0] <= match[0] and match[1] <= k[1] for k in kept):
            kept.append(match)  # A passage inside a longer reported passage is not reported twice.
    return sorted(kept)


def chain_pieces(document, source, step=SEED - 1, shortest=1):
    """Runs of shared word pairs that keep their order: (start, end, source_start, source_end, identical positions).

    step=1 pairs neighbouring words; step=2 pairs each word with the word after next (skip pairs). Runs shorter
    than `shortest` words cannot hold enough identical words and are skipped.
    """
    index = defaultdict(list)
    for j in range(len(source) - step):
        seq = (source[j], source[j + step])
        if not all(word in STOPWORDS for word in seq):
            index[seq].append(j)
    chains, active = [], []
    reach = SEED + GAP
    for i in range(len(document) - step):
        positions = index.get((document[i], document[i + step]), ())
        if len(positions) > COMMON_SEED:
            continue
        active = [chain for chain in active if i - chain[-1][0] <= reach]
        for j in positions:
            best = None
            for chain in active:
                last_i, last_j = chain[-1]
                di, dj = i - last_i, j - last_j
                if 0 < di <= reach and 0 < dj <= reach and abs(di - dj) <= INDEL:
                    score = (abs(di - dj), di)
                    if best is None or score < best[0]:
                        best = (score, chain)
            if best:
                best[1].append((i, j))
            else:
                chain = [(i, j)]
                chains.append(chain)
                active.append(chain)
    for chain in chains:
        start, end = chain[0][0], chain[-1][0] + step + 1
        source_start = min(j for _, j in chain)
        source_end = max(j for _, j in chain) + step + 1
        if end - start < shortest or source_end - source_start > 1.5 * (end - start) + INDEL:
            continue
        blocks = SequenceMatcher(None, document[start:end], source[source_start:source_end], autojunk=False).get_matching_blocks()
        yield start, end, source_start, source_end, [start + a + x for a, _, size in blocks for x in range(size)]


def any_reordered(group):
    return any(b[2] < a[3] for a, b in zip(group, group[1:]))


def join_moved_pieces(pieces):
    """Group pieces that follow each other closely in the document and come from one short stretch of the source.

    Each document word and each source word belongs to at most one piece of a group, and the stretch of source
    used may be at most WINDOW times as long as the joined document passage (plus INDEL words), in any order.
    """
    chosen, taken = [], set()
    for piece in sorted(pieces, key=lambda p: (-len(p[4]), p[0])):
        if not taken.intersection(range(piece[0], piece[1])):
            chosen.append(piece)
            taken.update(range(piece[0], piece[1]))
    chosen.sort()
    groups = []
    for piece in chosen:
        best = None
        for group in groups:
            end = max(p[1] for p in group)
            if piece[0] - end > JOIN_GAP:
                continue
            source_start = min([piece[2]] + [p[2] for p in group])
            source_end = max([piece[3]] + [p[3] for p in group])
            overlaps = any(piece[2] < p[3] and p[2] < piece[3] for p in group)
            if not overlaps and source_end - source_start <= WINDOW * (piece[1] - group[0][0]) + INDEL:
                size = sum(len(p[4]) for p in group)
                if best is None or size > best[0]:
                    best = (size, group)
        if best:
            best[1].append(piece)  # A piece that fits no open group starts its own; the others stay open.
        else:
            groups.append([piece])
    return groups


YEAR = r"(?:1[6-9]|20)\d{2}[a-z]?|n\.d\."
PAREN_CITATION = re.compile(r"\((?=[^()]{0,120}\b(?:" + YEAR + r"))[^()]{1,160}\)|\((?:p|pp|para)\.\s*\d[^()]{0,30}\)")
NUMERIC_CITATION = re.compile(r"\[\s*\d+(?:\s*[,\u2013-]\s*\d+)*\s*\]")
NARRATIVE_CITATION = re.compile(r"\b[A-Z][\w'\u2019-]+(?:\s+(?:et al\.|and|&)(?:\s+[A-Z][\w'\u2019-]+)?)?\s*\((?:" + YEAR + r")[^()]{0,30}\)")
QUOTE = re.compile(r'"((?:[^"\n]|\n(?!\s*\n)){1,4000})"|\u201c((?:[^\u201d\n]|\n(?!\s*\n)){1,4000})\u201d')
REFERENCE_HEADING = re.compile(r"(?im)^[ \t]*(?:references|reference list|bibliography|works cited|literature cited|sources)[ \t]*:?[ \t]*$")


ABBREVIATIONS = ("et al.", "e.g.", "i.e.", "cf.", "p.", "pp.", "vol.", "no.", "ed.", "eds.")


def same_sentence_before(text, position, window=200):
    """Text from the start of the sentence (or line) up to position, not cut at 'et al.' or 'e.g.'."""
    before = text[max(0, position - window):position].rsplit("\n", 1)[-1]
    cut = 0
    for boundary in re.finditer(r"[.!?]\s", before):
        if not before[:boundary.start() + 1].lower().endswith(ABBREVIATIONS):
            cut = boundary.end()
    return before[cut:]


def find_quotations(text):
    """Double-quoted passages, each marked cited when a citation sits in the same sentence next to it."""
    found = []
    for match in QUOTE.finditer(text):
        start, end = match.span()
        after = text[end:end + 160].split("\n", 1)[0]
        before = same_sentence_before(text, start)
        cited = bool(re.match(r"\s*[,.;:]?\s*(?:" + PAREN_CITATION.pattern + "|" + NUMERIC_CITATION.pattern + ")", after)
                     or NARRATIVE_CITATION.search(before) or NUMERIC_CITATION.search(before[-40:]))
        found.append({"start": start, "end": end, "cited": cited})
    return found


def find_reference_list(text):
    """Text after a reference-list heading in the later part of the document."""
    headings = [m for m in REFERENCE_HEADING.finditer(text) if m.start() >= 0.3 * len(text)]
    return {"start": headings[-1].start(), "end": len(text)} if headings else None


def annotate(text, words, matches):
    quotations, reference_list = find_quotations(text), find_reference_list(text)
    label = [None] * len(words)
    word_ranges = [match.pop("_interval") for match in matches]
    for match, (a, b) in zip(matches, word_ranges):
        for x in range(a, b):
            if label[x] != "exact":
                label[x] = match["kind"]
    quote_of = [None] * len(words)
    starts = [w["start"] for w in words]
    for q in quotations:
        for x in range(bisect_left(starts, q["start"]), bisect_left(starts, q["end"])):
            quote_of[x] = "cited" if q["cited"] else "uncited"
    in_references = [bool(reference_list) and w["start"] >= reference_list["start"] for w in words]
    kinds = []
    breakdown = dict(exact_words=0, near_words=0, cited_quotation_words=0, reference_list_words=0, uncited_quotation_words=0)
    for x, kind in enumerate(label):
        if kind is None:
            kinds.append(None)
        elif in_references[x]:
            breakdown["reference_list_words"] += 1
            kinds.append("reference_list")
        elif quote_of[x] == "cited":
            breakdown["cited_quotation_words"] += 1
            kinds.append("cited_quotation")
        else:
            breakdown[kind + "_words"] += 1
            breakdown["uncited_quotation_words"] += quote_of[x] == "uncited"
            kinds.append(kind)
    for match, (a, b) in zip(matches, word_ranges):
        inside = range(a, b)
        quoted = [quote_of[x] for x in inside if quote_of[x]]
        match["quotation"] = max(set(quoted), key=quoted.count) if len(quoted) * 2 >= len(inside) else None
        match["in_reference_list"] = bool(inside) and all(in_references[x] for x in inside)
        match["counted"] = any(kinds[x] in ("exact", "near") for x in inside)
    spans = []
    for x, kind in enumerate(kinds):
        if kind and spans and spans[-1]["kind"] == kind and spans[-1]["_last"] == x - 1:
            spans[-1].update(end=words[x]["end"], _last=x)
        elif kind:
            spans.append({"start": words[x]["start"], "end": words[x]["end"], "kind": kind, "_last": x})
    for span in spans:
        del span["_last"]
    return {"counted": breakdown["exact_words"] + breakdown["near_words"], "breakdown": breakdown, "spans": spans,
            "quotations": quotations, "reference_list": reference_list}
