import io
import re
from pathlib import Path
from . import about
from .config import MAX_BYTES, MAX_WORDS
from .text import tokens, sha

class ContentError(ValueError):
    pass

PAGE_CONTENT_LIMIT = 4 * 1024 * 1024  # decoded bytes of drawing commands on one PDF page

SENTENCE_END = re.compile(r"[.!?:][\"'\u201d\u2019)\]]*(?:\s*\[\d+\])?$")

def hard_wrapped(lines):
    """True when line breaks sit in the middle of sentences, as in text copied from a PDF."""
    lengths = [len(x.strip()) for x in lines if len(x.strip()) > 40]
    full = [x.strip() for x in lines if len(x.strip()) > 40]
    return len(full) >= 4 and sorted(lengths)[len(lengths) * 9 // 10] <= 130 and sum(not SENTENCE_END.search(x) for x in full) > len(full) / 2

def join_lines(lines):
    """Put lines that were broken by the page width back together as paragraphs."""
    usual = sorted(len(x.strip()) for x in lines if x.strip())
    usual = usual[len(usual) * 8 // 10] if usual else 0
    everything = " ".join(x.strip() for x in lines).casefold()
    paragraphs, current, last = [], "", ""
    tidy = [" ".join(raw.split()) for raw in lines]
    for index, line in enumerate(tidy):
        if not line:
            if current:
                paragraphs.append(current)
            current = last = ""
            continue
        if current:
            short = len(last) < .8 * usual
            new_start = re.match(r"[\"'\u201c\u2018(\[]?[A-Z0-9\u2022\u2013-]", line)
            following = tidy[index + 1] if index + 1 < len(tidy) else ""
            # A short line without a full stop between two sentences is a heading.
            heading = len(line) < .7 * usual and not SENTENCE_END.search(line) and SENTENCE_END.search(last) and re.match(r"[A-Z0-9\"\u201c]", following)
            if new_start and (heading or short and (SENTENCE_END.search(last) or len(last) < .6 * usual)):
                paragraphs.append(current)
                current = ""
        if not current:
            current = line
        elif current.endswith("-") and len(current) > 1 and current[-2].isalpha() and line[0].islower():
            # Keep a real hyphen ("long-term"); drop it only when the joined word is used elsewhere in the text.
            joined = (re.search(r"[^\W\d_]+-$", current).group()[:-1] + re.match(r"[^\W\d_]+", line).group()).casefold()
            current = (current[:-1] if re.search(r"\b" + re.escape(joined) + r"\b", everything) else current) + line
        else:
            current += " " + line
        last = line
    return paragraphs + ([current] if current else [])

def without_page_marks(pages):
    """Drop page numbers, and lines that repeat at the top or bottom of most pages (running headers and footers)."""
    edges = {}
    shape = lambda line: re.sub(r"\d+", "#", " ".join(line.split()))
    filled = [[x for x in page if x.strip()] for page in pages]
    for page in filled:
        for line in {shape(x) for x in page[:2] + page[-2:]}:
            edges[line] = edges.get(line, 0) + 1
    everywhere = [shape(x) for page in filled for x in page]
    # A running header is short, sits on most pages and never appears inside the text.
    repeated = {x for x, n in edges.items() if len(pages) >= 3 and n >= max(3, .6 * len(pages)) and len(x.split()) <= 15 and everywhere.count(x) <= n}
    dropped = False
    for number, page in enumerate(filled, 1):
        for end in (0, -1, 0, -1):
            if page and (shape(page[end]) in repeated or re.fullmatch(r"(?:page\s+)?%d(?:\s*(?:of|/)\s*\d+)?" % number, page[end].strip(), re.I)):
                page.pop(end)
                dropped = True
    return filled, dropped

def pdf_paragraphs(pages):
    """(parts, breaks): breaks are (part, character in it, page) for every place where a page starts."""
    parts, breaks = [], []
    for number, lines in enumerate(pages, 1):
        for index, value in enumerate(join_lines(lines)):
            # A sentence that runs over the page break belongs to one paragraph.
            if not index and parts and not SENTENCE_END.search(parts[-1][1]) and value[:1].islower():
                location, before, kind = parts[-1]
                breaks.append((len(parts) - 1, len(before) + 1, number))
                parts[-1] = (location, before + " " + value, kind)
            else:
                if not index or breaks[-1][2] != number:
                    breaks.append((len(parts), 0, number))
                parts.append((f"page {number}", value, "prose"))
    return parts, breaks

def extract(data: bytes, filename: str):
    if len(data) > MAX_BYTES:
        raise ContentError("FILE_TOO_LARGE: Maximum upload is 10 MB.")
    suffix = Path(filename).suffix.lower()
    parts, warnings, breaks, meta, top, first_page = [], [], [], {}, [], None
    if suffix == ".txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ContentError("ENCODING_UNSUPPORTED: Save TXT as UTF-8.") from exc
        if "\x00" in text:
            raise ContentError("BINARY_CONTENT: TXT contains binary data.")
        lines = text.splitlines()
        if hard_wrapped(lines):
            parts = [("paragraph " + str(i + 1), value, "prose") for i, value in enumerate(join_lines(lines))]
        else:
            parts = [("line " + str(i + 1), line, "prose") for i, line in enumerate(lines) if line.strip()]
    elif suffix == ".docx":
        from . import word
        try:
            parts, warnings = word.read(data)
        except word.WordError as exc:
            raise ContentError(str(exc)) from exc
        except Exception as exc:
            raise ContentError("INVALID_DOCX: File is damaged, unsafe, or not DOCX.") from exc
    elif suffix == ".pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise ContentError("ENCRYPTED_FILE: Password-protected PDFs are unsupported.")
            if len(reader.pages) > 100:
                raise ContentError("PAGE_LIMIT: Maximum PDF length is 100 pages.")
            total, pages = 0, []
            for i, page in enumerate(reader.pages):
                # Text extraction time grows with a page's drawing commands; a small file can inflate
                # into megabytes of them. Real text pages are far below this.
                contents = page.get_contents()
                if contents is not None and len(contents.get_data()) > PAGE_CONTENT_LIMIT:
                    raise ContentError(f"PAGE_TOO_COMPLEX: Page {i + 1} has more drawing data than this beta can read.")
                text = page.extract_text() or ""
                words = len(tokens(text))
                if not words:
                    warnings.append(f"Page {i + 1} has no extractable text; OCR may be needed.")
                total += words
                if total > MAX_WORDS:
                    raise ContentError(f"WORD_LIMIT: More than {MAX_WORDS} words extracted; maximum is {MAX_WORDS}.")
                pages.append(text.splitlines())
            top, first_page = about.first_lines(pages[0] if pages else []), about.printed_pages(pages)
            info = reader.metadata or {}
            meta = {"title": str(info.get("/Title") or "")[:300], "author": str(info.get("/Author") or "")[:300]}
            pages, repeated = without_page_marks(pages)
            if repeated:
                warnings.append("Page numbers and lines repeated on every page are left out.")
            parts, breaks = pdf_paragraphs(pages)
            warnings.append("A PDF does not say where paragraphs or tables start. Check the order of the text.")
        except ContentError:
            raise
        except Exception as exc:
            raise ContentError("INVALID_PDF: Cannot safely extract this PDF.") from exc
    else:
        raise ContentError("UNSUPPORTED_FORMAT: Use TXT, DOCX or a text-based PDF.")
    out = build(parts, warnings, sha(data))
    # What the file says about itself, for a citation when it is used as a source.
    out["about"] = about.safely(about.from_lines, top or [p[1] for p in parts[:12]], meta, filename)
    if first_page:
        out["pages"] = [[out["blocks"][part]["start"] + at, first_page + number - 1] for part, at, number in breaks]
    return out

def build(parts, warnings, file_sha):
    """Parts are (location, text, kind), optionally followed by a heading level and an italic phrase."""
    text, blocks = "", []
    for location, value, kind, *more in parts:
        value = value.strip()
        if not value:
            continue
        if text:
            text += "\n\n"
        start = len(text)
        text += value
        blocks.append({"id": str(len(blocks)), "location": location, "kind": kind,
                       "start": start, "end": len(text), "words": len(tokens(value))}
                      | ({"heading": more[0]} if more and more[0] else {}) | ({"italic": more[1]} if len(more) > 1 and more[1] else {}))
    count = len(tokens(text))
    if not count:
        raise ContentError("EMPTY_EXTRACTION: No words found. Scanned documents require OCR.")
    if count > MAX_WORDS:
        raise ContentError(f"WORD_LIMIT: {count} words extracted; maximum is {MAX_WORDS}.")
    return {"text": text, "blocks": blocks, "word_count": count, "warnings": list(dict.fromkeys(warnings)),
            "extractor": "writinglab-extract-v2", "text_sha256": sha(text), "file_sha256": file_sha,
            "eligibility": "All extracted words count for exact similarity; only prose blocks count for detection/revision.",
            "review_required": True}
