"""What a source says about itself: author, year, title and page numbers.

Everything returned here stands in the source (or in the student's own reference list). A detail that is not
clearly there stays empty, and the student is told. Nothing is looked up anywhere else.
"""
import html.parser
import json
import re

THIS = re.compile(r"\b(?:1[89]\d\d|20\d\d)\b")
PARTICLES = {"van", "von", "de", "der", "den", "del", "della", "di", "da", "dos", "du", "la", "le", "bin", "ibn", "al", "el", "ter", "ten"}
# Words that stand in titles, headings and addresses, never in the name of a person.
NOT_NAMES = set("""a abstract academic access analysis and approach article assessment author authors available between business campus case center centre
chapter city climate college community conference data department development digital director early economics editorial education effect effects
engagement engineering environment evidence faculty for from global group health higher how impact in institute international introduction
issue journal keywords language learning library literature management media methods model national new of on online open original page paper
performance policy practice press professor psychology public published quality report research results review role school science sciences
social society state states students student studies study supervisor support sustainable systems teachers teaching technology the theory
time to transport university urban using volume what why with work working world
agency association bank board bureau commission company contributors council desk editor editors foundation ministry nations network news office
organisation organization projects service services site staff team trust united website wikipedia writers""".split())
ORGANISATION = re.compile(r"\b(?:organi[sz]ation|nations|ministry|association|council|agency|office|foundation|commission|bank|bureau|service|trust)\b", re.I)
ROBOT_CHECK = re.compile(r"^\W*(?:client challenge|just a moment|attention required|access denied|are you a (?:robot|human)|security check|checking your browser|verify(?:ing)? you are|robot check|captcha|pardon our interruption)", re.I)
SIGN = r"[\d\s*†‡§¶#,|∗⁎¹²³⁰-⁹]+"
ADDRESS = re.compile(r"\b(?:university|department|school of|faculty|institute|college|universität|hochschule|orcid|hospital)\b|@", re.I)
JUNK_TITLE = re.compile(r"^(?:microsoft|untitled|document\d*|layout|slide|powerpoint|presentation|title|paper|full ?text|pii|doi|article|main|print|home|index)\b|\.(?:docx?|pdf|tex|indd|qxd|dvi|rtf)\b|^\W*$|^[\w-]*\d[\w-]*$", re.I)
NOT_TITLE = re.compile(r"\b(?:vol(?:ume)?|issue|no)\b\.? ?\d|issn|isbn|doi\b|https?:|www\.|©|copyright|\bjournal (?:of|for|homepage)\b|^(?:original|research|review|open access|short|full)?\s*(?:article|paper|open access|research article|communication|report)s?$|"
                       r"^(?:abstract|keywords?|contents|introduction|received|accepted|published|available online|downloaded|page)\b|@", re.I)


def squash(text):
    return " ".join(str(text or "").split())


def plain(text):
    return " ".join(re.findall(r"\w+", str(text).casefold()))


def person(name):
    """'Jane van Hart', 'Hart, Jane' or 'J. Hart' as 'Hart, J.'; None when this is not clearly the name of one person."""
    name = re.sub(r"^(?:by|dr|prof|professor|mr|mrs|ms)\b\.?\s+|,?\s+(?:ph\.?\s?d|m\.?sc|m\.?a|b\.?a|m\.?d|jr)\.?$", "", squash(re.sub(SIGN + r"$|^" + SIGN, "", squash(name))), flags=re.I)
    surname, comma, given = (x.strip() for x in name.partition(","))
    if not comma:
        words = name.split()
        at = next((i for i, w in enumerate(words) if i and w.casefold() in PARTICLES), len(words) - 1)
        if len(words) > 2 and re.fullmatch(r"[A-Z]{1,3}", words[-1]) and words[0].istitle():
            at = 0  # 'Hart JB'
            words, given = words[:-1], " ".join(words[-1])
        else:
            given = " ".join(words[:at])
        surname = " ".join(words[at:])
    first, last = re.findall(r"[^\W\d_][\w'’.-]*", given), surname.split()
    if not first or not last or len(first) > 4 or len(last) > 4 or not re.fullmatch(r"[^\W\d_][\w'’ -]+", surname):
        return None
    if any(w.casefold().strip(".") in NOT_NAMES for w in first + last) or not last[-1][0].isupper() or not all(w[0].isupper() or w.casefold() in PARTICLES for w in first):
        return None
    letters = [x[0].upper() for w in first for x in (w.split("-") if not re.fullmatch(r"(?:[A-Z]\.)+[A-Z]?\.?", w) else re.findall("[A-Z]", w)) if x]
    if surname.isupper() and len(surname) > 3:
        surname = " ".join(w.casefold() if w.casefold() in PARTICLES else w.title() for w in last)
    return f"{surname}, {' '.join(x + '.' for x in letters)}"


def people(names):
    """'Hart, J.; Smith, B.' or None when one of the names is unclear."""
    done = [person(n) for n in names if squash(n)]
    return "; ".join(dict.fromkeys(done)) if done and all(done) else None


def byline(line):
    """The names in a line like 'Jane Hart1, Bob K. Smith2 and Li Wei*'."""
    line = re.sub(r"^by\s+", "", squash(line), flags=re.I)
    line = re.sub(r"(?<=[^\W\d_])[\d*†‡§¶#∗⁎¹²³⁰-⁹](?:[\d*†‡§¶#∗⁎¹²³⁰-⁹, ]*[\d*†‡§¶#∗⁎¹²³⁰-⁹])?(?=\s|,|;|&|$)", " ", line)
    line = re.sub(r"(?<=\s)[a-z](?:\s*,\s*[a-z∗*⁎\d])*(?=\s*(?:,|;|&|\band\b|$))", " ", line)  # 'Jane Hart a, Bob Smith b,*'
    line = re.sub(r"(?<![\w.])[*†‡§¶#∗⁎\d]+", " ", line)
    parts = [x for x in re.split(r"\s*(?:,|;|&|·|•|\||\band\b)\s*", line) if x.strip(" .")]
    return people(parts) if parts and len(line) < 400 else None


def entry(text):
    """Author, year and title of one reference entry: 'Hart, J. and Smith, B. (2021). Getting there. Press.'"""
    got = re.match(r"\s*([^()\n]{2,300}?)\s*\(((?:1[5-9]|20)\d\d[a-z]?|n\.d\.)[^()]{0,30}\)\s*[.,:]?\s*(.{3,400})", squash(text))
    if not got:
        return None
    title = re.match(r"[“\"‘']?(.+?)(?:[”\"’'](?=[,.\s]|$)|[.?!](?=\s|$)|,\s*(?=\d)|$)", got.group(3))
    if re.match(r",\s*\d", got.group(3)[title.end(1):]):  # '..., Transport Quarterly, 4(2)': the journal is not the title
        title = re.match(r"(.+?)(?:,\s+[A-Z][^,]*)?$", title.group(1))
    title = (title.group(1) + ("?" if got.group(3)[title.end(1):title.end(1) + 1] == "?" else "")).strip(" ,")
    author = re.sub(r",?\s+(?:&|and)\s+", "; ", got.group(1).strip(" ,"))
    return {"author": author if author.endswith(".") else author.rstrip(",;"), "year": got.group(2), "title": title} if len(title) > 2 else None


def same_title(a, b):
    a, b = plain(a), plain(b)
    return len(a) > 8 and len(b) > 8 and (a == b or min(len(a), len(b)) > 20 and (a.startswith(b) or b.startswith(a)))


# --- files ---------------------------------------------------------------------------------------

def first_lines(lines):
    return [squash(x)[:240] for x in lines if squash(x)][:30]


def printed_pages(pages):
    """The printed number of the first page, when the numbers at the page edges count up with the pages; otherwise None."""
    votes = {}
    for number, lines in enumerate(pages):
        filled = [squash(x) for x in lines if squash(x)]
        seen = set()
        for line in filled[:2] + filled[-2:]:
            got = re.fullmatch(r"(?:page\s*)?[-–\s|]*(\d{1,4})[-–\s|]*(?:(?:of|/)\s*\d+)?", line, re.I) or len(line) < 120 and (re.match(r"(\d{1,4})\s+\D", line) or re.search(r"\D\s(\d{1,4})$", line))
            if got:
                seen.add(int(got.group(1)) - number)
        for first in seen:
            votes[first] = votes.get(first, 0) + 1
    best = max(votes, key=votes.get, default=None)
    if best is None or best < 1 or votes[best] < 2 or votes[best] * 2 < len(pages):
        return None
    return best


def safely(read, *args):
    """A strange title page must never stop the file or page from being read."""
    try:
        return read(*args)
    except Exception:
        return None


def from_lines(lines, meta=None, filename=""):
    """Details from the first lines of a file, with the file's own properties as support."""
    meta, lines = meta or {}, first_lines(lines)
    top, found = "\n".join(lines), {"author": "", "year": "", "title": ""}
    how = re.search(r"(?:to cite|cite this|how to cite|cite as|citation|suggested citation)[^:\n]{0,60}:\s*(.{20,500})", top.replace("\n", " "), re.I)
    cited = entry(how.group(1)) if how else None
    if cited and all(person(a) or len(a.split()) > 1 for a in cited["author"].split(";")):
        return cited
    title, after = squash(meta.get("title")), 0
    joined = plain(top)
    if JUNK_TITLE.search(title) or len(title.split()) < 2 or not (plain(title) in joined or len(title.split()) >= 4):
        title = ""
    if title:
        for index in range(len(lines)):  # where the title ends on the page
            if plain(title) in plain(" ".join(lines[:index + 1])):
                after = index + 1
                break
    else:
        for index, line in enumerate(lines[:12]):
            if NOT_TITLE.search(line) or len(line.split()) < 2 or sum(c.isdigit() for c in line) > len(line) / 5 or index and index + 1 < len(lines) and byline(line) and ADDRESS.search(lines[index + 1]):
                continue
            if ORGANISATION.search(line) and len(line.split()) < 9 and re.search(r"(?:©|\(c\)|copyright)\W*(?:\d{4}\W*)?" + re.escape(line), top, re.I):
                found["author"] = line  # an organisation that also holds the copyright
                continue
            if ADDRESS.search(line) and len(line.split()) < 7:
                continue
            if len(line.split()) > 30 or line.endswith((".", ",", ";")):
                break  # the text has started: this file shows no title
            title, after = line, index + 1
            body = " ".join(lines[index:index + 4])
            if index + 1 < len(lines) and len(line.split()) > 9 and len(lines[index + 1].split()) > 9 and re.search(r"[a-z]{2}[.;] [A-Z]|\.$", body):
                title = ""  # running text, not a title
                break
            while after < min(len(lines), index + 4) and not signed(lines, after, meta) and not NOT_TITLE.search(lines[after]) and not ADDRESS.search(lines[after]) \
                    and len(title) < 200 and (re.search(r"(?:[:,-]|\b(?:a|an|the|of|in|on|and|for|to|with|from|by|at|or))$", title) or lines[after][:1].islower()):
                title, after = title + " " + lines[after], after + 1
            break
    found["title"] = title.rstrip(" .*∗")
    for index in range(after, min(len(lines), after + 4) if title and not found["author"] else 0):
        if signed(lines, index, meta):
            found["author"] = byline(lines[index])
            more = index + 1
            while found["author"] and lines[more - 1].rstrip().endswith((",", "&", " and")) and more < len(lines) and byline(lines[more]):
                found["author"], more = found["author"] + "; " + byline(lines[more]), more + 1
            break
    if title and not found["author"]:
        names = people(re.split(r"\s*(?:;|&|\band\b)\s*", squash(meta.get("author")))) or byline(squash(meta.get("author")))
        # File properties often name the person who typed or exported the file, so the name must stand on the first page too.
        if names and all(re.search(r"\b" + re.escape(plain(n.split(",")[0])) + r"\b", joined) for n in names.split(";")):
            found["author"] = names
    found["year"] = year_in(lines) or next(iter(THIS.findall(re.sub(r"[_-]", " ", filename))), "")
    return found


def signed(lines, index, meta):
    """Is this line the authors' line? It must read as names and something beside it must say so too."""
    line = lines[index]
    names = byline(line)
    if not names:
        return False
    surnames = [plain(n.split(",")[0]) for n in names.split(";")]
    near = " ".join(lines[index + 1:index + 6])
    return bool(re.match(r"by\s", line, re.I) or re.search(r"[^\W\d_][\d*†‡§¶∗⁎¹²³⁰-⁹]|\b[A-Z]\.\s", line) or ADDRESS.search(near)
                or any(s in plain(meta.get("author", "")) for s in surnames) or any(s.replace(" ", "") + "" in near.casefold() and "@" in near for s in surnames))


def year_in(lines):
    """The year of publication on the first page; empty when several years could be meant."""
    top = "\n".join(lines)
    for pattern in (r"(?:published|first published|publication date|available online|accepted)\D{0,15}(?:\d{1,2}\D{1,3})?(?:[A-Z][a-z]+\.?\s*)?(?:\d{1,2},?\s*)?((?:19|20)\d\d)\b",
                    r"(?:©|\(c\)|copyright)\D{0,30}((?:19|20)\d\d)\b", r"\bvol(?:ume)?\b.{0,40}?\b((?:19|20)\d\d)\b", r"\b\d{1,4}\s?\(((?:19|20)\d\d)\)"):
        got = re.search(pattern, top, re.I)
        if got:
            return got.group(1)
    alone = {y for line in lines[:12] for y in THIS.findall(line) if len(line.split()) <= 8}
    return alone.pop() if len(alone) == 1 else ""


# --- web pages -----------------------------------------------------------------------------------

class Page(html.parser.HTMLParser):
    """Only what the page's head and its JSON-LD say: names, dates, titles and the name of the site."""
    def __init__(self):
        super().__init__()
        self.meta, self.data, self.inside, self.title, self.h1 = {}, [], None, "", ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "meta":
            key = (a.get("name") or a.get("property") or a.get("itemprop") or "").casefold()
            if key and len(self.meta.get(key, [])) < 50:
                self.meta.setdefault(key, []).append(squash(a.get("content"))[:400])
        elif tag == "script":
            self.inside = "json" if a.get("type") == "application/ld+json" else None
            if self.inside:
                self.data.append("")
        elif tag == "title" and not self.title or tag == "h1" and not self.h1:
            self.inside = tag

    def handle_endtag(self, tag):
        if tag in ("script", "title", "h1"):
            self.inside = None

    def handle_data(self, text):
        if self.inside == "json":
            self.data[-1] += text
        elif self.inside == "title":
            self.title += text
        elif self.inside == "h1":
            self.h1 += text


def from_page(markup, host=""):
    page = Page()
    page.feed(markup)
    first = lambda *keys: next((v for k in keys for v in page.meta.get(k, []) if v), "")
    things = []
    for text in page.data[:20]:
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            continue
        stack = value if isinstance(value, list) else [value]
        for item in stack[:50]:
            if isinstance(item, dict):
                things += [item] + [x for x in (item.get("@graph") if isinstance(item.get("@graph"), list) else [])[:50] if isinstance(x, dict)]
    article = next((t for t in things if re.search(r"article|posting|report|webpage|book", str(t.get("@type")), re.I) and (t.get("author") or t.get("datePublished"))), {})
    told = article.get("author") or []
    told = [x.get("name") if isinstance(x, dict) else x for x in (told if isinstance(told, list) else [told])]
    site = first("og:site_name", "citation_publisher", "dc.publisher", "application-name")
    if not site:  # 'Student engagement - Wikipedia' on en.wikipedia.org
        last = re.split(r"\s[|–—·-]\s", squash(page.title))[-1]
        site = last if plain(last).replace(" ", "") in host and len(last) > 2 else ""
    author = ""
    for names in (page.meta.get("citation_author"), page.meta.get("dc.creator"), [x for x in told if isinstance(x, str)], page.meta.get("author"), page.meta.get("article:author")):
        names = [n for n in names or [] if n and "://" not in n]
        if len(names) == 1 and plain(names[0]) == plain(site):
            break
        if len(names) == 1:
            names = re.split(r"\s*;\s*|\s+(?:and|&)\s+", names[0])
            if len(names) == 1 and names[0].count(",") > 1:
                names = names[0].split(",")
        author = people(names) or ""
        if author:
            break
        if len(names) == 1 and 1 < len(names[0].split()) < 9 and (ORGANISATION.search(names[0]) or re.search(r"\b(?:university|institute|department|centre|center)\b", names[0], re.I)):
            author = names[0]  # an organisation that signs its own page
            break
    date = first("citation_publication_date", "citation_date", "citation_online_date", "dc.date", "dcterms.issued", "article:published_time", "date", "datepublished", "parsely-pub-date") or str(article.get("datePublished") or "")
    year, changed = THIS.search(date), THIS.search(first("article:modified_time", "og:updated_time", "datemodified") or str(article.get("dateModified") or ""))
    if year and changed and changed.group() != year.group() and not first("citation_publication_date", "citation_date"):
        year = None  # first put online in one year and changed in another: the student decides
    title = first("citation_title", "dc.title") or squash(page.h1) or first("og:title") or squash(page.title)
    if site:
        title = re.sub(r"\s*[|–—·-]\s*" + re.escape(site) + r"\s*$", "", title, flags=re.I)
    if len(title) < 3:
        title = ""
    # A page without a named author is cited under the organisation that runs the site.
    return {"author": author or site[:120], "year": year.group() if year else "", "title": title[:300], "by_site": bool(not author and site)}
