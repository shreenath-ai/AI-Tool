from collections import defaultdict
from .text import tokens, sha, TOKENIZER_VERSION, NORMALIZER_VERSION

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
    for source in references:
        other = tokens(source["text"])
        prepared.append(other)
        k = len(prepared) - 1
        for j in range(len(other) - n + 1):
            seq = tuple(w["value"] for w in other[j:j + n])
            index[hash(seq)].append((k, j, seq))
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
    merged = merge_spans(intervals)
    matched = sum(b - a for a, b in merged)
    return {"coverage": 100 * matched / len(words) if words else None, "matched_words": matched,
            "eligible_words": len(words), "state": "assessed" if words else "not_assessable",
            "matches": found, "spans": [{"start": words[a]["start"], "end": words[b - 1]["end"]} for a, b in merged],
            "sources": [{k: v for k, v in r.items() if k != "text"} | {"text_sha256": sha(r["text"])} for r in references],
            "configuration": {"n": n, "minimum": minimum, "tokenizer": TOKENIZER_VERSION, "normalizer": NORMALIZER_VERSION},
            "label": "Exact matching-text coverage against supplied/retrieved sources"}
