"""Code-point offsets, fixed eligibility and reversible Unicode normalisation."""
import re
import unicodedata

TOKENIZER_VERSION = "unicode-word-v1"
NORMALIZER_VERSION = "nfkc-casefold-apostrophe-v1"
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)

def tokens(text):
    # Match first, normalise each token second: original code-point spans stay intact.
    return [{"value": unicodedata.normalize("NFKC", m.group()).casefold().replace("’", "'"),
             "start": m.start(), "end": m.end()} for m in WORD.finditer(text)]

def passages(text, target=200, minimum=60):
    words = tokens(text)
    spans = []
    start = 0
    while start < len(words):
        end = min(start + target, len(words))
        if len(words) - end < minimum:
            end = len(words)
        spans.append({"start": words[start]["start"], "end": words[end - 1]["end"],
                      "words": end - start, "eligible": end - start >= minimum})
        start = end
    return spans

def sha(data):
    import hashlib
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()
