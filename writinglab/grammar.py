"""Grammar and spelling suggestions from LanguageTool, run as a separate process on this machine.

Student text goes only to a LanguageTool server on 127.0.0.1 (never the public LanguageTool service,
never a proxy). The server is LGPL-2.1 open-source software started next to the app (start.ps1 on
Windows, the writinglab-grammar service on Linux). Suggestions are never applied here: the student
accepts each one in the browser, and main.py saves the accepted ones as a new version.

LanguageTool reports offsets in UTF-16 code units (Java strings). The rest of the app uses Python
code points, so every offset is converted before it leaves this module.
"""
import ipaddress
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

GRAMMAR_VERSION = "languagetool-academic-v1"
URL = os.environ.get("WRITINGLAB_GRAMMAR_URL", "http://127.0.0.1:8082")
CHUNK_CHARACTERS = 20_000  # one request per chunk of whole prose blocks
TIMEOUT = 90  # seconds for one chunk; the worker stops the whole job at 240 s
MAX_ISSUES = 1500
MAX_REPLACEMENTS = 5

# The student picks the spelling standard; LanguageTool marks the other one's spellings as errors.
VARIANTS = {
    "en-GB": "British English (UK, India and most of the EU)",
    "en-US": "American English",
    "en-CA": "Canadian English",
    "en-AU": "Australian English",
}

# Rules that suit academic English badly. Each was checked on published academic text
# (scripts/eval_grammar.py, docs/GRAMMAR.md) and gives mostly false or unhelpful alarms there.
DISABLED_RULES = {
    "EN_QUOTES": "asks for curly quotation marks; straight quotes are fine in academic writing",
    "DASH_RULE": "asks for en or em dashes instead of hyphens; a typesetting choice, not an error",
    "WHITESPACE_RULE": "repeated spaces usually come from PDF or Word extraction, not from the student",
    "ENGLISH_WORD_REPEAT_BEGINNING_RULE": "flags sentences that start with the same word; normal in methods and results",
    "EN_UNPAIRED_BRACKETS": "breaks on citations, numbered lists and text split across lines",
    "UPPERCASE_SENTENCE_START": "misreads lines that start with a symbol, a variable or a gene name",
    "COMMA_PARENTHESIS_WHITESPACE": "flags spacing inside citations, units and formulas such as (p < 0.05)",
}
DISABLED_CATEGORIES = {
    "CASUAL": "casual-style advice, written for chat and email, not essays",
    "CREATIVE_WRITING": "advice for fiction",
    "TEXT_ANALYSIS": "statistics about the text, not errors",
    "WIKIPEDIA": "rules for Wikipedia articles",
    "PLAIN_ENGLISH": "replaces accepted academic words (for example 'utilise', 'facilitate') with everyday ones",
}

# Plain-English labels for the kinds of issue the student sees.
KINDS = {"TYPOS": "spelling", "CASING": "capital_letters", "GRAMMAR": "grammar", "PUNCTUATION": "punctuation",
         "TYPOGRAPHY": "punctuation", "CONFUSED_WORDS": "word_choice", "COLLOCATIONS": "word_choice",
         "SEMANTICS": "word_choice", "REDUNDANCY": "style", "STYLE": "style", "MISC": "grammar",
         "COMPOUNDING": "spelling", "AMERICAN_ENGLISH_STYLE": "spelling", "BRITISH_ENGLISH": "spelling"}
ISSUE_TYPES = {"misspelling": "spelling", "grammar": "grammar", "typographical": "punctuation",
               "style": "style", "duplication": "style", "locale-violation": "spelling"}
TAG = re.compile(r"</?suggestion>")


class GrammarUnavailable(ValueError):
    """The local checker is not running or answered badly. The message is safe to show."""


def check_url(url=None):
    """Refuse any checker address that is not this machine, so student text cannot leave the server."""
    parts = urllib.parse.urlsplit(url or URL)
    host = (parts.hostname or "").lower()
    try:
        local = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = False
    if parts.scheme != "http" or not local or parts.username or parts.password:
        raise RuntimeError("WRITINGLAB_GRAMMAR_URL must be http://127.0.0.1:<port> (a LanguageTool server on this machine).")
    return f"http://{parts.netloc}"


# No proxy, even if the environment sets one: the request must go straight to 127.0.0.1.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(text, language, url=None):
    form = {"text": text, "language": language, "level": "default",
            "disabledRules": ",".join(DISABLED_RULES), "disabledCategories": ",".join(DISABLED_CATEGORIES)}
    request = urllib.request.Request(check_url(url) + "/v2/check", data=urllib.parse.urlencode(form).encode(),
                                     headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            return json.loads(response.read(32 * 1024 * 1024))
    except (urllib.error.URLError, OSError, ValueError):
        # Never include the request or the server's reply: either may contain the student's text.
        raise GrammarUnavailable("GRAMMAR_UNAVAILABLE: The grammar checker is not running. Try again later.") from None


def utf16_index(text):
    """Map each UTF-16 offset (as LanguageTool counts) to a code-point offset (as Python counts)."""
    table = []
    for position, character in enumerate(text):
        table.append(position)
        if ord(character) > 0xFFFF:
            table.append(position)  # second half of a surrogate pair
    table.append(len(text))
    return table


def chunks(extraction):
    """Whole prose blocks, joined with blank lines, about CHUNK_CHARACTERS at a time. Tables are skipped."""
    text, current = extraction["text"], []
    for block in extraction["blocks"]:
        if block["kind"] != "prose":
            continue
        if current and block["end"] - current[0]["start"] > CHUNK_CHARACTERS:
            yield current
            current = []
        current.append(block)
    if current:
        yield current


def kind_of(rule):
    category = (rule.get("category") or {}).get("id", "")
    return KINDS.get(category) or ISSUE_TYPES.get(rule.get("issueType", ""), "grammar")


def message_of(match):
    message = TAG.sub("", match.get("message") or match.get("shortMessage") or "Possible problem.")
    return " ".join(message.split())[:300]


def check(extraction, language="en-GB", url=None, reference_list_start=None):
    """Issues for the prose blocks of one extraction, with code-point offsets into extraction['text']."""
    if language not in VARIANTS:
        raise ValueError("GRAMMAR_LANGUAGE: Choose British, American, Canadian or Australian English.")
    text = extraction["text"]
    issues, software, checked = [], None, 0
    for group in chunks(extraction):
        # Join the blocks with blank lines so each stays its own paragraph; remember where each starts.
        pieces, starts, position = [], [], 0
        for block in group:
            starts.append((position, block["start"], block["end"] - block["start"]))
            pieces.append(text[block["start"]:block["end"]])
            position += block["end"] - block["start"] + 2
        joined = "\n\n".join(pieces)
        checked += len(joined.split())
        reply = ask(joined, language, url)
        software = software or reply.get("software", {})
        table = utf16_index(joined)
        for match in reply.get("matches", []):
            try:
                a = table[match["offset"]]
                b = table[match["offset"] + match["length"]]
            except (KeyError, IndexError, TypeError):
                continue
            # Find the block this issue is in; skip anything that crosses the joins.
            for local, start, length in starts:
                if local <= a and b <= local + length:
                    break
            else:
                continue
            start, end = start + a - local, start + b - local
            if end <= start or (reference_list_start is not None and start >= reference_list_start):
                continue
            rule = match.get("rule") or {}
            replacements = []
            for item in match.get("replacements", [])[:MAX_REPLACEMENTS]:
                value = item.get("value")
                if isinstance(value, str) and len(value) <= 200 and value != text[start:end]:
                    replacements.append(value)
            issues.append({"id": f"g{len(issues) + 1}", "start": start, "end": end, "original": text[start:end],
                           "message": message_of(match), "kind": kind_of(rule), "rule": str(rule.get("id", ""))[:80],
                           "replacements": replacements})
            if len(issues) >= MAX_ISSUES:
                raise ValueError(f"GRAMMAR_LIMIT: More than {MAX_ISSUES} possible problems. Check a shorter document.")
    return {"version": GRAMMAR_VERSION, "language": language, "variant_label": VARIANTS[language],
            "checker": {"name": (software or {}).get("name", "LanguageTool"), "version": (software or {}).get("version")},
            "checked_words": checked, "issues": issues,
            "disabled_rules": DISABLED_RULES, "disabled_categories": DISABLED_CATEGORIES,
            "reference_list_skipped": reference_list_start is not None}


def apply(text, issues, choices):
    """Apply the fixes the student accepted. choices: {issue id: chosen replacement}.

    Every chosen replacement must be one of the issue's suggestions, the original words must still be
    there, and accepted fixes must not overlap. Returns the new text."""
    by_id = {issue["id"]: issue for issue in issues}
    chosen = []
    for identifier, replacement in choices.items():
        issue = by_id.get(identifier)
        if not issue:
            raise ValueError("GRAMMAR_FIX_UNKNOWN: A chosen fix is not in this check.")
        if replacement not in issue["replacements"]:
            raise ValueError("GRAMMAR_FIX_INVALID: Choose one of the listed suggestions.")
        if text[issue["start"]:issue["end"]] != issue["original"]:
            raise ValueError("GRAMMAR_FIX_STALE: The text changed since the check. Run the check again.")
        chosen.append((issue["start"], issue["end"], replacement))
    chosen.sort()
    for (a_start, a_end, _), (b_start, _, _) in zip(chosen, chosen[1:]):
        if b_start < a_end:
            raise ValueError("GRAMMAR_FIX_OVERLAP: Two chosen fixes change the same words. Keep one of them.")
    for start, end, replacement in reversed(chosen):
        text = text[:start] + replacement + text[end:]
    return text
