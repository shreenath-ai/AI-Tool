"""Find a real paper for each sentence that needs a source, so the student only has to accept the citation.

1. wanted() picks sentences that claim something and carry no citation.
2. Only key words of such a sentence go to open databases of research papers (OpenAlex, Europe PMC, Crossref);
   never the sentence, the document or anything about the student.
3. On this computer, the sentence of each abstract closest in meaning is found, and the local model must say that it
   supports the claim. Rules in front of it refuse aims, open questions, rejected ideas and other numbers.
4. Author, year, title and journal come from the publisher's record at Crossref. Without that record there is no suggestion.

Everything fails closed: no model, no record or no clear support means no suggestion.
"""
import concurrent.futures
import datetime
import html
import json
import math
import re
import threading
import time
import unicodedata
from urllib.parse import urlsplit
import httpx
from . import config, db, meaning
from .phrases import QUOTED, sentences
from .similarity import (NARRATIVE_CITATION, NUMERIC_CITATION, PAREN_CITATION, STOPWORDS, find_quotations, find_reference_list, stem)
from .text import sha, tokens

FINDER_VERSION = "find-papers-v1"
MAX_CLAIMS = 16        # sentences looked up in one document
BUDGET = 170           # seconds for all of them; the worker stops the job at 240 s
SHORTLIST = 24         # abstract sentences compared in meaning, per claim
JUDGED = 4             # abstract sentences the local model reads, per claim
OFFERED = 2            # papers offered for one sentence
CLOSE = .72            # least closeness in meaning
SUPPORT = .85          # least confidence of the local model that the finding supports the claim
HOSTS = ("api.openalex.org", "www.ebi.ac.uk", "api.crossref.org")
MAX_REPLY = 4 * 1024 * 1024
KINDS = ("journal-article", "proceedings-article", "book-chapter", "book", "monograph", "edited-book", "reference-entry", "report")


# --- which sentences need a source ----------------------------------------------------------------

OWN = re.compile(r"\b(?:I|me|my|we|us|our|ours|you|your)\b|\b(?:this|the present|the following) (?:essay|paper|report|assignment|dissertation|thesis|section|chapter|study|review|paragraph)\b|\bin conclusion\b", re.I)
BACK = re.compile(r"^(?:(?:however|therefore|thus|also|moreover|furthermore|as a result|for example|for instance|in addition|consequently|hence),? )?(?:this|these|those|they|he|she|such|both|his|her|their|its|it(?! (?:is|has been) (?:well |widely |often )?(?:known|shown|estimated|found|reported|argued|believed|accepted)))\b", re.I)
# A reader asks "who says so?" at once.
STRONG = re.compile(r"\b(?:stud(?:y|ies)|research(?:ers)?|evidence|surveys?|experts|scientists|scholars|statistics|literature|data) (?:\w+ ){0,2}(?:shows?|shown|suggests?|suggested|finds?|found|indicates?|reveals?|proves?|demonstrates?|argues?|reports?|agrees?)\b"
                    r"|\b(?:has|have) been (?:\w+ )?(?:shown|found|proven|linked|reported|estimated|demonstrated)\b|\bit is (?:\w+ )?(?:known|estimated|believed|accepted)\b"
                    r"|\d[\d.,]*\s?(?:%|per ?cent|percent|million|billion|trillion)|\b(?:half|third|quarter|majority|most) of\b|\b(?:doubled|tripled|halved)\b", re.I)
CLAIM = re.compile(r"\b(?:associat|correlat|linked|relat(?:ed|ion)|affect|effect|influenc|impact|caus|lead|led|result(?:s|ed)? in|contribut|increas|decreas|reduc|rais|lower|improv|worsen|harm|damag|threaten|prevent|protect|risk|benefit|depend|determin|predict|"
                   r"more|less|fewer|higher|better|worse|greater|larger|smaller|most|least|major|main|largest|common|often|tend|likely|unlikely|rarely|rapid|widespread|important source|key factor)", re.I)
NUMBERS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())} | {
    "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90", "half": "half", "third": "third", "quarter": "quarter"}


def cited(text):
    return bool(PAREN_CITATION.search(text) or NUMERIC_CITATION.search(text) or NARRATIVE_CITATION.search(text) or re.search(r"\([^()]*\b[A-Z][\w'’-]+(?: et al\.)?,? \d{1,4}[^()]*\)", text))


def wanted(ex, limit=MAX_CLAIMS):
    """[{"start", "end", "strong"}] in the order of the text: the clearest claims without a citation, at most `limit`."""
    text, listed, quotes, found = ex["text"], find_reference_list(ex["text"]), find_quotations(ex["text"]), []
    for block in ex["blocks"]:
        if block["kind"] != "prose" or block.get("heading") or listed and block["start"] >= listed["start"]:
            continue
        value = text[block["start"]:block["end"]]
        before = False  # the sentence before carries a citation
        for a, b in sentences(value):
            one, was, before = value[a:b], before, cited(value[a:b])
            count = len(tokens(one))
            if before or not 6 <= count <= 60 or one[-1] not in ".”\"’)" or OWN.search(QUOTED.sub(" ", one)) or BACK.match(one):
                continue
            if any(q["start"] < block["start"] + b and block["start"] + a < q["end"] for q in quotes) or len(keywords(one)) < 3:
                continue
            strong = bool(STRONG.search(one))
            score = 3 * strong + min(3, len(CLAIM.findall(one))) - .5 * was
            if score >= 1:
                found.append((score, block["start"] + a, block["start"] + b, strong))
    best = sorted(found, key=lambda f: (-f[0], f[1]))[:limit]
    return [{"start": a, "end": b, "strong": strong} for _, a, b, strong in sorted(best, key=lambda f: f[1])], len(found)


EMPTY = STOPWORDS | set("""studies study research researchers evidence survey surveys experts scientists scholars statistics literature data show shows shown showed suggest suggests
find finds found indicate indicates reveal reveals prove proven demonstrate report reports reported argue estimated known believed accepted according often sometimes always usually generally
however therefore thus also moreover furthermore tend tends tended get gets got lead leads led make makes made major main important key people way ways thing things lot many much several various
example instance addition result results may might can could well widely within around almost nearly""".split())


def keywords(sentence, private=()):
    """Up to ten content words in their order. No numbers, no words the student protected, no addresses."""
    hidden, out = {w["value"] for p in private for w in tokens(p)}, []
    plain = re.sub(r"\S*(?:@|://|www\.)\S*", " ", sentence)
    for word in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", plain):
        low = word.casefold()
        if len(low) > 2 and low not in EMPTY and low not in hidden and low not in out:
            out.append(low)
    return out[:10]


# --- asking the databases -------------------------------------------------------------------------

class Services:
    """Requests to the three fixed databases, within their limits. `down` names those that did not answer."""

    def __init__(self):
        self.client = httpx.Client(timeout=15, trust_env=False, headers={"User-Agent": "Submitoo/0.1 (finding sources)"})
        self.down, self.slot, self.last = set(), threading.Lock(), 0.0

    def get(self, url, params=None):
        host = urlsplit(url).hostname
        if host not in HOSTS:
            raise ValueError("SOURCE_HOST: Only the fixed databases are asked.")
        with self.client.stream("GET", url, params=params) as reply:
            reply.raise_for_status()
            body = b""
            for part in reply.iter_bytes():
                body += part
                if len(body) > MAX_REPLY:
                    raise ValueError("SOURCE_SIZE: The answer is too large.")
        return json.loads(body)

    def crossref(self, path, params=None):
        """Crossref allows one request a second without a key."""
        with self.slot:
            time.sleep(max(0, 1.05 - (time.monotonic() - self.last)))
            try:
                return self.get("https://api.crossref.org/works" + path, params)
            finally:
                self.last = time.monotonic()

    def ask(self, name, words):
        """Papers from one database, or [] when it is down. Two failures in a row are enough to stop asking."""
        if name in self.down:
            return []
        try:
            return [p for p in globals()["from_" + name](self, words) if p["doi"] and p["title"] and len(p["text"]) >= 150]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
            if getattr(self, "failed_" + name, False):
                self.down.add(name)
            setattr(self, "failed_" + name, True)
            return []


def clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]{1,200}>", " ", html.unescape(text or ""))).split())


def doi_of(value):
    found = re.search(r"10\.\d{4,9}/\S+", value or "")
    return found.group().casefold() if found else None


def openalex_left():
    """OpenAlex gives about 100 free searches a day without a key, 1,000 with a free one. Counted here, so we stop in time."""
    day, most = "openalex-" + datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"), 900 if config.OPENALEX_KEY else 90
    with db.connection() as con:
        con.execute("INSERT OR IGNORE INTO quota(month,reserved) VALUES(?,0)", (day,))
        return con.execute("UPDATE quota SET reserved=reserved+1 WHERE month=? AND reserved<?", (day, most)).rowcount == 1


def from_openalex(services, words):
    if not openalex_left():
        services.down.add("openalex")
        return []
    key = {"api_key": config.OPENALEX_KEY} if config.OPENALEX_KEY else {}
    reply = services.get("https://api.openalex.org/works", {"search": " ".join(words), "per-page": 25, "filter": "has_abstract:true,has_doi:true,is_retracted:false,language:en",
                         "select": "doi,title,cited_by_count,abstract_inverted_index"} | key)
    out = []
    for work in reply["results"]:
        places = sorted((place, word) for word, at in (work["abstract_inverted_index"] or {}).items() for place in at)
        out.append({"doi": doi_of(work["doi"]), "title": clean(work["title"]), "cited": work["cited_by_count"] or 0, "text": clean(" ".join(w for _, w in places))})
    return out


def from_europepmc(services, words):
    reply = services.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search", {"query": " ".join(words) + " AND HAS_ABSTRACT:y AND LANG:eng NOT SRC:PPR", "format": "json", "resultType": "core", "pageSize": 20})
    return [{"doi": doi_of(w.get("doi")), "title": clean(w.get("title")).rstrip("."), "cited": w.get("citedByCount") or 0, "text": clean(w.get("abstractText"))} for w in reply["resultList"]["result"]]


def from_crossref(services, words):
    reply = services.crossref("", {"query.bibliographic": " ".join(words), "rows": 20, "filter": "has-abstract:1", "select": "DOI,title,abstract,is-referenced-by-count"})
    return [{"doi": doi_of(w["DOI"]), "title": clean((w.get("title") or [""])[0]), "cited": w.get("is-referenced-by-count") or 0, "text": clean(w.get("abstract"))} for w in reply["message"]["items"]]


# --- does the paper say so? -----------------------------------------------------------------------

AIM = re.compile(r"\bwhether\b|\b(?:this|the|our|present|current) (?:\w+ )?(?:paper|study|article|review|research|chapter|thesis|work|report|book) (?:\w+ )?(?:aims?|aimed|examines?|examined|investigates?|investigated|explores?|explored|discusses|discussed|reviews|reviewed|considers|analy[sz]es|analy[sz]ed|addresses|asks|seeks|sought|looks at|focuses|describes|attempts|tests|tested)\b"
                 r"|\b(?:aims?|objectives?|purposes?|goals?) (?:of|was|is|were|are)\b|\bwe (?:aim|aimed|examine|examined|investigate|investigated|explore|explored|ask|asked|test|tested|hypothesi[sz]ed?|review|reviewed|discuss|analy[sz]ed?)\b|^(?:discusses|examines|explores|investigates|reviews|to (?:examine|investigate|assess|determine|explore))\b|\?"
                 r"|\btheori[sz]ed|\bhypothes[ei]s|\bhypothesi[sz]ed|\b(?:unclear|unknown|controversial|debated|inconclusive|little is known|remains? to be|limited evidence|mixed evidence|conflicting)\b", re.I)
REJECTED = re.compile(r"\b(?:refut\w*|debunk\w*|myths?|misconceptions?|misinformation|disprov\w*|rejects?|rejected|rejecting|contrary to|despite|no evidence|no association|no effect|no significant|not significant\w*|not associated|did not|does not|do not|no link|against the|unfounded|false claim\w*|fear that|belief that|believe that)\b", re.I)
NEGATED = re.compile(r"\b(?:not|no|never|cannot|neither|nor|without|rarely|hardly|little|small|insignificant|modest)\b|n['’]t\b", re.I)
# A claim that says "more", "lower" or "better" needs a finding that says which way, not only "influences".
DIRECTION = re.compile(r"\b(?:more|less|few|low|high|great|larg|small|bett|wors|poor|strong|weak|increas|decreas|reduc|rais|rise|rising|improv|declin|enhanc|moderat|mitigat|cool|lessen|harm|damag|benefi|positiv|negativ|advers|gain|loss|lose|fall|fell|drop|prevent|protect|"
                       r"grow|grew|expan|shrink|short|long|fast|slow|risk|threat|vulnerab|boost|promot|hinder|impair|deteriorat|help|effective|alleviat|worsen|exacerbat|cut|doubl|tripl|halv|contribut|caus|lead|led)\w*", re.I)
JUDGE = """You check whether a finding from a paper supports a student's sentence. Answer with one letter.
A = the finding states the same thing as the sentence, or clearly stronger evidence for it
B = the finding says the opposite, rejects the sentence or finds no effect
C = the finding only mentions the topic, asks a question, states an aim, or is about something else"""
SHOTS = [("Coffee improves short-term memory.", "This study examines whether coffee improves short-term memory.", "C"),
         ("Coffee improves short-term memory.", "Participants who drank coffee remembered more words an hour later.", "A"),
         ("Coffee improves short-term memory.", "Claims that coffee helps memory were not confirmed.", "B")]


def key_stems(text):
    return {stem(w["value"]) for w in tokens(text) if w["value"] not in EMPTY}


def numbers(text):
    found = set(re.findall(r"\d+(?:[.,]\d+)*", text.replace(",", ""))) - set(re.findall(r"\b(?:1[5-9]|20)\d\d\b", text))
    return found | {NUMBERS[w] for w in re.findall(r"[a-z]+", text.casefold()) if w in NUMBERS and w not in ("one", "zero")}


def refused(claim, finding):
    """Findings that cannot carry the claim, whatever the model says."""
    if AIM.search(finding) or REJECTED.search(finding) and not REJECTED.search(claim):
        return True
    if re.search(r"\b(?:not|no|never|cannot)\b|n['’]t\b", claim, re.I) and not NEGATED.search(finding):
        return True
    if DIRECTION.search(claim) and not DIRECTION.search(finding):
        return True
    return not numbers(claim) <= numbers(finding)


def shortlist(claim, papers):
    """The findings closest in meaning to the claim: [(closeness, paper, finding)], best first, one per paper."""
    key, rows, seen = key_stems(claim), [], set()
    for paper in papers:
        if paper["doi"] in seen:
            continue
        seen.add(paper["doi"])
        mine = [paper["text"][a:b] for a, b in sentences(paper["text"])]
        mine = [(len(key & key_stems(s)), s) for s in mine if 6 <= len(s.split()) <= 70]
        rows += [(n, paper, re.sub(r"^(?:abstract|background|results?|conclusions?|findings?|introduction|objectives?|methods?|purpose|significance)\s*[:.]?\s+(?=(?-i:[A-Z]))", "", s, flags=re.I)) for n, s in sorted(mine, key=lambda x: -x[0])[:2] if n >= 2]
    rows = [r for r in rows if not refused(claim, r[2])]
    rows = sorted(rows, key=lambda r: -r[0])[:SHORTLIST]
    if not rows:
        return []
    close = meaning.vectors([claim] + [r[2] for r in rows])
    close = close[1:] @ close[0]
    best = {}
    for value, (_, paper, finding) in zip(close, rows):
        if value >= CLOSE and value > best.get(paper["doi"], (0,))[0]:
            best[paper["doi"]] = (float(value), paper, finding)
    # Papers others build on come first when two say the same.
    return sorted(best.values(), key=lambda b: -(b[0] + .04 * math.log10(1 + b[1]["cited"])))


def judge(claim, finding):
    """The local model's confidence, 0 to 1, that the finding supports the claim."""
    from .rewriter import ask_model
    ask = lambda a, b: {"role": "user", "content": f"Sentence: {a}\nFinding: {b}\nAnswer:"}
    messages = [{"role": "system", "content": JUDGE}]
    for a, b, answer in SHOTS:
        messages += [ask(a, b), {"role": "assistant", "content": answer}]
    body = ask_model({"messages": messages + [ask(claim[:600], finding[:800])], "temperature": 0, "max_tokens": 1, "logprobs": True, "top_logprobs": 10}, 30)
    options = body["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
    return sum(math.exp(o["logprob"]) for o in options if o["token"].strip() == "A")


# --- the publisher's record -----------------------------------------------------------------------

def plain_letters(text):
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def named(name):
    return name.title() if name.isupper() and len(name) > 1 else name


def records(services, papers):
    """{doi: details or None} for these papers, with as few requests as possible."""
    found, ask = {}, [p for p in papers if not re.search(r"[,\s]", p["doi"])]
    for at in range(0, len(ask), 20):
        part = ask[at:at + 20]
        try:
            reply = services.crossref("", {"filter": ",".join("doi:" + p["doi"] for p in part), "rows": len(part)})
            found |= {doi_of(w["DOI"]): w for w in reply["message"]["items"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            services.down.add("crossref")
    return {p["doi"]: details_of(found[p["doi"]], p) if p["doi"] in found else None for p in papers}


def details_of(work, paper):
    """Author, year, title and journal from the publisher's record, or None when the paper cannot be cited safely."""
    try:
        title, other = clean((work.get("title") or [""])[0]), key_stems(paper["title"])
        people = []
        for person in work.get("author") or []:
            family, given = clean(person.get("family")), clean(person.get("given"))
            if family:
                initials = " ".join(x[0].upper() + "." for x in re.split(r"[\s.\-]+", plain_letters(given)) if re.match(r"[A-Za-z]", x))
                people.append(named(family).replace(",", " ") + (", " + initials if initials else ""))
            elif person.get("name"):
                people.append(re.sub(r"[,;&]", " ", clean(person["name"])))
        year = next((str(work[k]["date-parts"][0][0]) for k in ("published-print", "published", "issued") if (work.get(k) or {}).get("date-parts", [[None]])[0][0]), "")
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None
    if work.get("type") not in KINDS or not people or not title or not re.fullmatch(r"(?:1[5-9]|20)\d\d", year):
        return None
    if re.match(r"(?:retracted|withdrawn|retraction|correction|erratum|expression of concern)\b", title, re.I) or any(u.get("type") in ("retraction", "withdrawal", "removal") for u in work.get("updated-by") or []):
        return None
    if other and len(key_stems(title) & other) < .5 * len(other):
        return None  # the database and the publisher do not mean the same paper
    if title.isupper():
        title = title.capitalize()
    if len(people) > 21:
        people = people[:20] + people[-1:]
    return {"author": "; ".join(people)[:2000], "year": year, "title": title.rstrip(".")[:300], "journal": clean((work.get("container-title") or [""])[0])[:200],
            "volume": clean(str(work.get("volume") or ""))[:20], "issue": clean(str(work.get("issue") or ""))[:20], "page_range": clean(str(work.get("page") or ""))[:30].replace("–", "-")}


def reference_of(paper, about):
    """A found paper in the form of any other source: its text is the abstract."""
    return {"id": "p" + sha(paper["doi"])[:15], "title": about["title"], "text": paper["text"], "kind": "found_paper", "url": "https://doi.org/" + paper["doi"], "about": about,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}


def copied(text, papers, size=8):
    """Papers whose abstract shares a run of words with the document, so the full comparison is worth it."""
    words = [w["value"] for w in tokens(text)]
    runs = {tuple(words[i:i + size]) for i in range(len(words) - size + 1)}
    out = []
    for paper in papers:
        other = [w["value"] for w in tokens(paper["text"])]
        if any(tuple(other[i:i + size]) in runs for i in range(len(other) - size + 1)):
            out.append(paper)
    return out


def find(ex, private=(), progress=lambda text: None, services=None, budget=BUDGET, trace=None):
    """{"claims": [{"start", "end", "strong", "papers": [{"id", "finding"}]}], "references": [...], ...}"""
    claims, total = wanted(ex)
    out = {"version": FINDER_VERSION, "claims": [], "references": [], "total": total, "unavailable": None, "down": []}
    if not claims:
        return out
    if not meaning.available():
        return out | {"unavailable": "MEANING_MODEL: The model for finding sources is not installed."}
    services, started, pool = services or Services(), time.monotonic(), {}
    texts = [" ".join(ex["text"][c["start"]:c["end"]].split()) for c in claims]
    with concurrent.futures.ThreadPoolExecutor(5) as threads:
        asked = [[threads.submit(services.ask, name, keywords(t, private)) for name in ("openalex", "europepmc", "crossref")] for t in texts]
        try:
            for number, (claim, text) in enumerate(zip(claims, texts)):
                progress(f"Looking for papers: sentence {number + 1} of {len(claims)}")
                if time.monotonic() - started > budget:
                    out["unavailable"] = "FIND_BUDGET: Some sentences were not looked up within the time limit."
                    break
                papers = {p["doi"]: p for job in asked[number] for p in job.result()}
                pool = papers | pool
                out["claims"].append(claim | {"papers": supporting(text, papers.values(), trace)})
        except ValueError as exc:  # the local model is not running: nothing can be confirmed
            out["unavailable"] = str(exc)
        finally:
            for jobs in asked:
                for job in jobs:
                    job.cancel()
    progress("Checking the details of the papers")
    same = copied(ex["text"], pool.values())[:5]
    about = records(services, list({p["doi"]: p for p in [pool[x["doi"]] for c in out["claims"] for x in c["papers"]] + same}.values()))
    references = {d: reference_of(pool[d], a) for d, a in about.items() if a}
    for claim in out["claims"]:
        claim["papers"] = [{"id": references[x["doi"]]["id"], "finding": x["finding"]} for x in claim["papers"] if x["doi"] in references][:OFFERED]
    used = {x["id"] for c in out["claims"] for x in c["papers"]} | {references[p["doi"]]["id"] for p in same if p["doi"] in references}
    return out | {"references": [r for r in references.values() if r["id"] in used], "down": sorted(services.down)}


def supporting(claim, papers, trace=None):
    """The papers that support the claim, best first, each with the finding that does."""
    chosen = []
    for close, paper, finding in shortlist(claim, papers)[:JUDGED]:
        sure = judge(claim, finding)
        if trace is not None:
            trace.append((claim, round(close, 2), round(sure, 3), paper["cited"], finding))
        if sure >= SUPPORT:
            chosen.append({"doi": paper["doi"], "finding": finding[:700]})
            if len(chosen) == OFFERED:
                break
    return chosen
