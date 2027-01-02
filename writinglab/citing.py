"""Citations and reference entries, built only from details found in the source or typed by the student (and the link they added)."""
import re
import time

STYLES = ("APA", "Harvard", "MLA", "Chicago")
MONTHS = "January February March April May June July August September October November December".split()


def authors(text):
    """[(surname or organisation, initials)] from 'Hart, J. & Smith, B.' or 'World Health Organization'."""
    text = " ".join(text.split()).strip(" .;,") + ("." if re.search(r"\b[A-Z]\.?$", text.strip()) else "")
    pairs = re.findall(r"([^\W\d_][^,;&]*?),\s*((?:[A-Z]\.?[\s-]*)+)(?=$|[,;&]|and\b)", text)
    if pairs and len("".join(a + b for a, b in pairs)) > .6 * len(text):
        return [(re.sub(r"^and\s+", "", a.strip()), " ".join(x + "." for x in re.findall(r"[A-Z]", b))) for a, b in pairs]
    people = []
    for name in re.split(r"\s*;\s*|\s*&\s*", text):
        turned = re.fullmatch(r"((?:[A-Z]\.\s*)+)([^\W\d_][\w'’-]+)\.?", name.strip())
        surname, comma, given = name.partition(",")
        plain = re.fullmatch(r"([^\W\d_][\w'’-]+) ([A-Z]{1,3})\.?", name.strip())
        if plain:
            people.append((plain.group(1), " ".join(x + "." for x in plain.group(2))))
        elif turned:
            people.append((turned.group(2), " ".join(turned.group(1).split())))
        elif comma and given.strip():
            people.append((surname.strip(), given.strip()))
        elif name.strip(" ."):
            people.append((name.strip(" ."), ""))
    return people


def joined(names, style):
    """Names as they stand inside a citation."""
    most = {"APA": 2, "Harvard": 3, "MLA": 2, "Chicago": 3}[style]
    word = "&" if style == "APA" else "and"
    if len(names) > most:
        return names[0] + " et al."
    if len(names) == 3:
        return f"{names[0]}, {names[1]}{',' if style == 'Chicago' else ''} {word} {names[2]}"
    return f" {word} ".join(names)


def short_title(details):
    """A source without an author is cited by its title, shortened when it is long."""
    words = re.sub(r"[()\[\]“”\"]", "", details["title"]).split()
    return (" ".join(words) if len(words) <= 6 else " ".join(words[:4])).strip(" .,:;?!–-")


def citation(style, details, page=True):
    names = joined(surnames(details), style) if authors(details["author"]) else f"“{short_title(details)}”"
    number = str(details.get("page") or "").strip() if page else ""
    number = re.sub(r"^(?:pp?\.?)\s*", "", number)
    if style == "MLA":
        return f"({names}{' ' + number if number else ''})"
    if style == "Chicago":
        return f"({names} {details['year']}{', ' + number if number else ''})"
    return f"({names}, {details['year']}{(', pp. ' if re.search('[-–,]', number) else ', p. ') + number if number else ''})"


def article(style, details, url):
    """An article in a journal, from the publisher's record: {"text", "italic"} with the journal in italics."""
    people, title, journal = authors(details["author"]), details["title"].strip().rstrip("."), details["journal"]
    full = [f"{a}, {b}" if b else a for a, b in people]
    volume, issue, pages, year = details.get("volume"), details.get("issue"), details.get("page_range") or "", details["year"]
    stop = "" if title[-1:] in "?!" else "."
    if style == "APA":
        names = full[0] if len(full) == 1 else ", ".join(full[:-1]) + ", & " + full[-1]
        if len(full) > 20:
            names = ", ".join(full[:19]) + ", . . . " + full[-1]
        place = journal + (f", {volume}" if volume else "") + (f"({issue})" if volume and issue else "") + (f", {pages}" if pages else "")
        return {"text": f"{names}{'' if names.endswith('.') else '.'} ({year}). {title}{stop} {place}. {url}", "italic": journal}
    if style == "Harvard":
        names = full[0] if len(full) == 1 else full[0] + " et al." if len(full) > 3 else ", ".join(full[:-1]) + " and " + full[-1]
        place = journal + (f", {volume}" if volume else "") + (f"({issue})" if volume and issue else "") + (f", {'pp. ' if '-' in pages else 'p. '}{pages}" if pages else "")
        return {"text": f"{names} ({year}) ‘{title}’, {place}. Available at: {url}.", "italic": journal}
    rest = [f"{b} {a}".strip() for a, b in people[1:]]
    if style == "MLA":
        names = full[0] if not rest else f"{full[0]}, et al" if len(rest) > 1 else f"{full[0]}, and {rest[0]}"
        place = ", ".join(x for x in (journal, volume and f"vol. {volume}", issue and f"no. {issue}", year, pages and f"{'pp.' if '-' in pages else 'p.'} {pages}") if x)
        return {"text": f"{names.rstrip('.')}. “{title}{stop}” {place}, {url}.", "italic": journal}
    if len(rest) > 9:
        names = ", ".join([full[0]] + rest[:6]) + ", et al"
    else:
        names = full[0] if not rest else ", ".join([full[0]] + rest[:-1]) + ", and " + rest[-1]
    place = journal + (f" {volume}" if volume else "") + (f" ({issue})" if volume and issue else "") + (f": {pages}" if pages and volume else f", {pages}" if pages else "")
    return {"text": f"{names.rstrip('.')}. {year}. “{title}{stop}” {place}. {url}.", "italic": journal}


def reference(style, details, url=None, seen=None):
    """{"text", "italic"} for the reference list. Nothing is filled in that is not in the details."""
    if details.get("journal") and details["author"] and url:
        return article(style, details, url)
    people, title = authors(details["author"]), details["title"].strip().rstrip(".")
    full = [f"{a}, {b}" if b else a for a, b in people]
    day = time.localtime(seen or time.time())
    stop = "" if title[-1:] in "?!" else "."
    if not people:
        link = f" Available at: {url} (Accessed: {day.tm_mday} {MONTHS[day.tm_mon - 1]} {day.tm_year})." if style == "Harvard" else f" {re.sub('^https?://', '', url or '')}." if style == "MLA" else f" {url}" + ("." if style == "Chicago" else "")
        when = {"APA": f"({details['year']}).", "Harvard": f"({details['year']})" + ("" if url else ".")}.get(style, details["year"].rstrip(".") + ".")
        return {"text": title + ("" if style == "Harvard" else stop) + " " + when + (link if url else ""), "italic": title}
    if style == "APA":
        names = full[0] if len(full) == 1 else ", ".join(full[:-1]) + ", & " + full[-1]
        if len(full) > 20:
            names = ", ".join(full[:19]) + ", . . . " + full[-1]
        names += "" if names.endswith(".") else "."
        text = f"{names} ({details['year']}). {title}{stop}" + (f" {url}" if url else "")
    elif style == "Harvard":
        names = full[0] if len(full) == 1 else ", ".join(full[:-1]) + " and " + full[-1]
        text = f"{names} ({details['year']}) {title}{stop}" + (f" Available at: {url} (Accessed: {day.tm_mday} {MONTHS[day.tm_mon - 1]} {day.tm_year})." if url else "")
    else:
        rest = [f"{b} {a}".strip() for a, b in people[1:]]
        names = full[0] if not rest else f"{full[0]}, et al" if style == "MLA" and len(rest) > 1 else ", ".join([full[0]] + rest[:-1]) + ", and " + rest[-1]
        names = names.rstrip(".") + "."
        text = f"{names} {title}{stop} {details['year'].rstrip('.')}." if style == "MLA" else f"{names} {details['year'].rstrip('.')}. {title}{stop}"
        text += f" {re.sub('^https?://', '', url) if style == 'MLA' else url}." if url else ""
    return {"text": text, "italic": title}


def surnames(details):
    """The names a citation of this source can carry: the authors, or the short title when there is none."""
    return [a for a, _ in authors(details["author"])] or [short_title(details)]
