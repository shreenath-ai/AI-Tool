import io
import zipfile
from pathlib import Path
from defusedxml import ElementTree as ET
from .config import MAX_BYTES, MAX_WORDS
from .text import tokens, sha

class ContentError(ValueError):
    pass

NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PAGE_CONTENT_LIMIT = 4 * 1024 * 1024  # decoded bytes of drawing commands on one PDF page

def extract(data: bytes, filename: str):
    if len(data) > MAX_BYTES:
        raise ContentError("FILE_TOO_LARGE: Maximum upload is 10 MB.")
    suffix = Path(filename).suffix.lower()
    parts, warnings = [], []
    if suffix == ".txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ContentError("ENCODING_UNSUPPORTED: Save TXT as UTF-8.") from exc
        if "\x00" in text:
            raise ContentError("BINARY_CONTENT: TXT contains binary data.")
        parts = [("line " + str(i + 1), line, "prose") for i, line in enumerate(text.splitlines()) if line.strip()]
    elif suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                infos = archive.infolist()
                if len(infos) > 2000 or sum(i.file_size for i in infos) > 40 * 1024 * 1024:
                    raise ContentError("ARCHIVE_LIMIT: DOCX expands beyond safe limits.")
                if any(i.file_size > 10 * 1024 * 1024 or i.file_size > 200 * max(i.compress_size, 1) for i in infos):
                    raise ContentError("ARCHIVE_LIMIT: Suspicious DOCX compression ratio.")
                root = ET.fromstring(archive.read("word/document.xml"))
                body = root.find(NS + "body")
                if body is None:
                    raise ContentError("EMPTY_EXTRACTION: No document body.")
                for tag, message in [("txbxContent", "Text boxes are unsupported; review extraction."),
                                     ("ins", "Tracked changes detected; accept changes in Word first."),
                                     ("del", "Tracked deletions detected; final reading needs review."),
                                     ("drawing", "Images/drawings are excluded."),
                                     ("object", "Embedded objects are excluded.")]:
                    if root.find(".//" + NS + tag) is not None:
                        warnings.append(message)
                for name in archive.namelist():
                    if any(s in name for s in ["footnotes.xml", "endnotes.xml", "comments.xml", "header", "footer"]):
                        warnings.append("Notes, comments, headers and footers are excluded.")
                        break
                def paragraph(node):
                    return "".join((n.text or "") if n.tag == NS + "t" else "\t" if n.tag == NS + "tab" else "\n" for n in node.iter() if n.tag in {NS + "t", NS + "tab", NS + "br"})
                for i, node in enumerate(body):
                    if node.tag == NS + "p":
                        # Do not silently flatten text boxes into surrounding prose.
                        if node.find(".//" + NS + "txbxContent") is None:
                            parts.append((f"paragraph {i + 1}", paragraph(node), "prose"))
                    elif node.tag == NS + "tbl":
                        for row_i, row in enumerate(node.findall(NS + "tr")):
                            for col_i, cell in enumerate(row.findall(NS + "tc")):
                                parts.append((f"table {i + 1}, row {row_i + 1}, cell {col_i + 1}", paragraph(cell), "table"))
        except ContentError:
            raise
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
            total = 0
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
                parts.append((f"page {i + 1}", text, "prose"))
            warnings.append("PDF reading order and table structure need visual confirmation. Locations use pages and text offsets.")
            warnings.append("PDF tables are not automatically classified; table-heavy PDFs are unsuitable for prose detection/revision in this build.")
        except ContentError:
            raise
        except Exception as exc:
            raise ContentError("INVALID_PDF: Cannot safely extract this PDF.") from exc
    else:
        raise ContentError("UNSUPPORTED_FORMAT: Use TXT, DOCX or a text-based PDF.")
    text, blocks = "", []
    for location, value, kind in parts:
        value = value.strip()
        if not value:
            continue
        if text:
            text += "\n\n"
        start = len(text)
        text += value
        blocks.append({"id": str(len(blocks)), "location": location, "kind": kind,
                       "start": start, "end": len(text), "words": len(tokens(value))})
    count = len(tokens(text))
    if not count:
        raise ContentError("EMPTY_EXTRACTION: No words found. Scanned documents require OCR.")
    if count > MAX_WORDS:
        raise ContentError(f"WORD_LIMIT: {count} words extracted; maximum is {MAX_WORDS}.")
    return {"text": text, "blocks": blocks, "word_count": count, "warnings": list(dict.fromkeys(warnings)),
            "extractor": "writinglab-extract-v1", "text_sha256": sha(text), "file_sha256": sha(data),
            "eligibility": "All extracted words count for exact similarity; only prose blocks count for detection/revision.",
            "review_required": True}
