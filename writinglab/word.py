"""Read, change and write Word files.

One walker finds every piece of visible text in word/document.xml together with its exact place in the file.
Reading and editing both use it, so a change goes to the same words the student saw. An edit replaces only the
bytes of the affected text; everything else in the file (styles, pictures, notes, fields) is kept as it was.
"""
import difflib
import io
import re
import zipfile
from html import escape as escape_all
from xml.parsers import expat
from defusedxml import ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
TAG = re.compile(rb"<[^\s<>/]+(?:\s+[^\s=<>/]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*\s*/?>")
# Text inside these is not part of the final reading text of a paragraph.
HIDDEN = {"del", "moveFrom", "txbxContent", "instrText", "delText"}
BREAKS = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}


def escape(text):
    return escape_all(text, quote=False)


class WordError(ValueError):
    """The message is safe to show."""


def open_archive(data):
    archive = zipfile.ZipFile(io.BytesIO(data))
    infos = archive.infolist()
    if len(infos) > 2000 or sum(i.file_size for i in infos) > 40 * 1024 * 1024:
        raise WordError("ARCHIVE_LIMIT: DOCX expands beyond safe limits.")
    if any(i.file_size > 10 * 1024 * 1024 or i.file_size > 200 * max(i.compress_size, 1) for i in infos):
        raise WordError("ARCHIVE_LIMIT: Suspicious DOCX compression ratio.")
    return archive


def main_part(archive):
    """Usually word/document.xml; files saved by Word online can use another name."""
    if "_rels/.rels" in archive.namelist():
        for rel in ET.fromstring(archive.read("_rels/.rels")).iter(RELS):
            target = rel.get("Target", "").lstrip("/")
            if rel.get("Type", "").endswith("/officeDocument") and target in archive.namelist():
                return target
    return "word/document.xml"


def walk(xml):
    """Top-level paragraphs and table cells of a document part, in reading order.

    Each item: kind, location, style, text, pieces [(text, start byte, end byte, editable)], span (bytes of the
    paragraph) and ppr (bytes of its properties). Also returns the set of element names seen and the body end."""
    items, seen, stack = [], set(), []
    state = {"item": None, "hidden": 0, "table": 0, "row": 0, "cell": 0, "number": 0, "toc": 0, "body_end": None,
             "last_sect": None, "open_text": None, "paragraphs": 0}
    parser = expat.ParserCreate(namespace_separator=" ")

    def refuse(*_):
        raise WordError("INVALID_DOCX: File is damaged, unsafe, or not DOCX.")
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse

    def name_of(name):
        space, _, local = name.rpartition(" ")
        return local if space == W else "other:" + local

    def start(name, attributes):
        local, here = name_of(name), parser.CurrentByteIndex
        seen.add(local)
        item = state["item"]
        value = attributes.get(W + " val", "")
        if local in HIDDEN:
            state["hidden"] += 1
        elif local == "docPartGallery" and "Table of Contents" in value:
            state["toc"] = next((i + 1 for i in range(len(stack) - 1, -1, -1) if stack[i][0] == "sdt"), 0)
        elif local == "sectPr" and stack and stack[-1][0] == "body":
            state["last_sect"] = here
        if not item and not state["table"] and stack:
            level = [s[0] for s in stack]
            if level[:1] == ["document"] and "body" in level:
                if local == "p":
                    state["number"] += 1
                    state["item"] = {"kind": "prose", "location": f"paragraph {state['number']}", "style": "", "pieces": [],
                                     "span": [here, None], "ppr": None, "toc": bool(state["toc"]), "depth": len(stack)}
                elif local == "tbl":
                    state["number"] += 1
                    state.update(table=len(stack) + 1, row=0, cell=0)
        elif state["table"] and not item:
            if local == "tr" and "tc" not in [s[0] for s in stack]:
                state.update(row=state["row"] + 1, cell=0)
            elif local == "tc":
                state.update(cell=state["cell"] + 1, paragraphs=0)
                state["item"] = {"kind": "table", "location": f"table {state['number']}, row {state['row']}, cell {state['cell']}",
                                 "style": "", "pieces": [], "span": [here, None], "ppr": None, "toc": False, "depth": len(stack)}
        item = state["item"]
        if item and not state["hidden"]:
            if local == "pStyle" and not item["style"]:
                item["style"] = value
            elif local == "pPr" and item["kind"] == "prose" and item["ppr"] is None:
                item["ppr"] = [here, None]
            elif local == "p" and item["kind"] == "table":
                state["paragraphs"] += 1
                if state["paragraphs"] > 1:
                    item["pieces"].append(["\n", here, here, False])
            elif local in BREAKS and stack[-1][0] == "r":  # a <w:tab> inside paragraph properties is a tab stop, not text
                item["pieces"].append([BREAKS[local], here, here, False])
            elif local == "t":
                tag = TAG.match(xml, here)
                if not tag:
                    refuse()
                state["open_text"] = ["", here, tag.end(), not tag.group().endswith(b"/>")]
        stack.append((local, here))

    def characters(value):
        if state["open_text"] is not None:
            state["open_text"][0] += value

    def end(name):
        local, here = name_of(name), parser.CurrentByteIndex
        stack.pop()
        if local in HIDDEN:
            state["hidden"] -= 1
        item = state["item"]
        if local == "t" and state["open_text"] is not None:
            value, tag, inside, editable = state["open_text"]
            # (text, start of the <w:t> tag, end of its text, editable)
            item["pieces"].append([value, tag, here if editable else tag, editable])
            state["open_text"] = None
        if local == "pPr" and item and item["ppr"] and item["ppr"][1] is None:
            item["ppr"][1] = xml.index(b">", here) + 1
        if item and len(stack) == item["depth"]:
            item["span"][1] = xml.index(b">", here) + 1
            item["text"] = "".join(p[0] for p in item["pieces"])
            items.append(item)
            state["item"] = None
        if state["table"] and len(stack) == state["table"] - 1:
            state["table"] = 0
        if local == "sdt" and state["toc"] and len(stack) < state["toc"]:
            state["toc"] = 0
        if local == "body":
            state["body_end"] = here

    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = start, end, characters
    parser.buffer_text = True
    try:
        parser.Parse(xml, True)
    except expat.ExpatError:
        refuse()
    if state["body_end"] is None:
        raise WordError("EMPTY_EXTRACTION: No document body.")
    return items, seen, state["last_sect"] if state["last_sect"] is not None else state["body_end"]


def heading_styles(archive):
    """Style ids that mean a heading or title, whatever language Word was in."""
    found = {}
    if "word/styles.xml" in archive.namelist():
        for style in ET.fromstring(archive.read("word/styles.xml")).iter("{%s}style" % W):
            name = style.find("{%s}name" % W)
            label = (name.get("{%s}val" % W, "") if name is not None else "").lower()
            match = re.fullmatch(r"heading ([1-9])", label)
            if match or label == "title":
                found[style.get("{%s}styleId" % W, "")] = int(match.group(1)) if match else 1
            elif re.match(r"toc \d|table of figures", label):
                found[style.get("{%s}styleId" % W, "")] = -1
    return found


def read(data):
    """(parts, warnings): parts are (location, text, kind, heading level or 0)."""
    with open_archive(data) as archive:
        names = archive.namelist()
        items, seen, _ = walk(archive.read(main_part(archive)))
        styles = heading_styles(archive)
    warnings = []
    for tags, message in ((("txbxContent",), "Text boxes are not read."),
                          (("ins", "moveTo"), "Tracked changes detected; accept changes in Word first."),
                          (("del", "moveFrom"), "Tracked deletions detected; the deleted words are left out."),
                          (("drawing", "pict"), "Pictures and drawings are not read."),
                          (("object",), "Embedded objects are not read."),
                          (("other:oMath",), "Equations are not read.")):
        if seen & set(tags):
            warnings.append(message)
    if any(s in name for name in names for s in ("footnotes.xml", "endnotes.xml", "comments.xml", "header", "footer")):
        warnings.append("Notes, comments, headers and footers are not read.")
    parts, contents = [], False
    for item in items:
        level = styles.get(item["style"], 0)
        if item["toc"] or level < 0:
            contents = contents or bool(item["text"].strip())
            continue
        parts.append((item["location"], item["text"], item["kind"], level if item["kind"] == "prose" else 0))
    if contents:
        warnings.append("The table of contents is left out.")
    return parts, warnings


WORDS = re.compile(r"\s+|[^\W_]+(?:['’][^\W_]+)*|.", re.S)


def small_changes(old, new):
    """The smallest word-level replacements that turn old into new: [(start, end, text)]. Any white space equals any other."""
    a, b = WORDS.findall(old), WORDS.findall(new)
    key = lambda x: " " if x.isspace() else x.casefold()
    at = [0]
    for word in a:
        at.append(at[-1] + len(word))
    out = []
    for tag, i, j, k, l in difflib.SequenceMatcher(None, [key(x) for x in a], [key(x) for x in b], autojunk=False).get_opcodes():
        if tag != "equal":
            out.append((at[i], at[j], "".join(b[k:l])))
        else:  # the same word with another capital letter is changed in its own place, so it keeps its formatting
            out += [(at[i + n], at[i + n + 1], b[k + n]) for n in range(j - i) if a[i + n] != b[k + n] and not a[i + n].isspace()]
    return out


def change_item(item, changes):
    """Apply [(start, end, text)] (offsets in item['text']) to the pieces. Returns the indexes of changed pieces."""
    pieces, touched = item["pieces"], set()
    for start, end, text in sorted(changes, reverse=True):
        place, position, left = None, 0, text
        spans = []
        for index, piece in enumerate(pieces):
            spans.append((position, position + len(piece[0])))
            position += len(piece[0])
        for index, (a, b) in enumerate(spans):
            if not pieces[index][3]:
                continue
            # A replacement goes into the first piece it touches, an insertion after the character before it.
            if (start < end and a < end and start < b) or (start == end and (a < start <= b)):
                place = index
                break
        if place is None:
            place = next((i for i, (a, b) in enumerate(spans) if pieces[i][3] and a >= start), None)
            if place is None:
                place = next((i for i in range(len(pieces) - 1, -1, -1) if pieces[i][3]), None)
            if place is None:
                raise WordError("WORD_EDIT: This paragraph cannot be changed in place.")
        for index, (a, b) in enumerate(spans):
            value = pieces[index][0]
            if index == place:
                low, high = max(start, a) - a, max(min(end, b), max(start, a)) - a
                low, high = min(low, len(value)), min(high, len(value))
                pieces[index][0] = value[:low] + left + value[high:]
                touched.add(index)
            elif pieces[index][3] and start < end and a < end and start < b:
                pieces[index][0] = value[:max(start, a) - a] + value[min(end, b) - a:]
                touched.add(index)
    return touched


def run(prefix, properties, text, italic=False):
    w = prefix
    rpr = properties + (f"<{w}i/>" if italic else "")
    return f"<{w}r>" + (f"<{w}rPr>{rpr}</{w}rPr>" if rpr else "") + f'<{w}t xml:space="preserve">{escape(text)}</{w}t></{w}r>'


def new_paragraph(prefix, ppr, text, italic="", rpr=""):
    """A paragraph with one optional italic part (the title of a source)."""
    before, found, after = text.partition(italic) if italic else (text, "", "")
    runs = run(prefix, rpr, before) + (run(prefix, rpr, found, True) + (run(prefix, rpr, after) if after else "") if found else "")
    return f"<{prefix}p>{ppr}{runs}</{prefix}p>"


def edit(data, changes, inserts=()):
    """Return the file with changes {location: [(start, end, text)]} and new paragraphs.

    Offsets count from the first visible character of the paragraph (surrounding white space is not counted, as in
    the extracted text). inserts: [{"after": location or None for the end, "text", "italic", "like": location, "heading": bool}]."""
    with open_archive(data) as archive:
        part = main_part(archive)
        xml = archive.read(part)
        entries = [(info, archive.read(info)) for info in archive.infolist() if not info.is_dir()]
        styles = heading_styles(archive)
    if xml[:2] in (b"\xff\xfe", b"\xfe\xff") or re.match(rb"<\?xml[^>]*encoding=[\"'](?!utf-8)", xml[:200], re.I):
        raise WordError("WORD_EDIT: This Word file uses an unusual text encoding. Save it again in Word and add it once more.")
    items, _, end_of_body = walk(xml)
    by_location = {item["location"]: item for item in items}
    splices = []  # (start byte, end byte, new bytes)
    for location, wanted in changes.items():
        item = by_location.get(location)
        if item is None:
            raise WordError("WORD_EDIT: The place of a change was not found. Nothing was saved.")
        offset = len(item["text"]) - len(item["text"].lstrip())
        for index in change_item(item, [(a + offset, b + offset, text) for a, b, text in wanted]):
            value, tag_start, text_end, _ = item["pieces"][index]
            tag = TAG.match(xml, tag_start).group()
            if b"xml:space" not in tag:
                tag = tag[:-1] + b' xml:space="preserve">'
            splices.append((tag_start, text_end, tag + escape(value).encode()))
    heading = next((key for key, level in sorted(styles.items(), key=lambda x: (x[1], x[0])) if level == 1 and key.lower() != "title"), None)
    for order, extra in enumerate(inserts):
        like = by_location.get(extra.get("like") or "")
        after = by_location.get(extra["after"]) if extra.get("after") else None
        if extra.get("after") and after is None:
            raise WordError("WORD_EDIT: The place of a new paragraph was not found. Nothing was saved.")
        model = like or after or next((i for i in items if i["kind"] == "prose" and i["text"].strip()), None)
        prefix = re.match(rb"<([^\s:<>/]+:)?", xml[model["span"][0]:model["span"][0] + 40]).group(1) if model else b"w:"
        prefix = (prefix or b"").decode()
        ppr = rpr = ""
        if extra.get("heading") and heading and not like:
            ppr = f'<{prefix}pPr><{prefix}pStyle {prefix or "w:"}val="{escape_all(heading)}"/></{prefix}pPr>'
        elif extra.get("heading") and not like:
            rpr = f"<{prefix}b/>"
        elif model and model["ppr"]:
            ppr = xml[model["ppr"][0]:model["ppr"][1]].decode()
            if "sectPr" in ppr:
                ppr = ""
        if model and not rpr and not (extra.get("heading") and heading and not like):
            rpr = font_of(xml, model)
        place = after["span"][1] if after else end_of_body
        splices.append((place, place, new_paragraph(prefix, ppr, extra["text"], extra.get("italic", ""), rpr).encode()))
    # From the end of the file to the start, so earlier offsets stay valid; insertions at one place keep their order.
    for _, (start, stop, value) in sorted(enumerate(splices), key=lambda x: (x[1][0], x[0]), reverse=True):
        xml = xml[:start] + value + xml[stop:]
    walk(xml)  # refuse to hand out a file that no longer parses
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info, value in entries:
            copy = zipfile.ZipInfo(info.filename, info.date_time)
            copy.compress_type, copy.external_attr = zipfile.ZIP_DEFLATED, info.external_attr
            target.writestr(copy, xml if info.filename == part else value)
    return out.getvalue()


def font_of(xml, item):
    """Font and size of the paragraph's first run, without bold, italics, colour, links or language marks."""
    first = next((p for p in item["pieces"] if p[3]), None)
    if not first:
        return ""
    runs = list(re.finditer(rb"<(?:\w+:)?r[ >]", xml[item["span"][0]:first[1]]))
    chunk = xml[item["span"][0] + runs[-1].start():first[1]].decode("utf-8", "ignore") if runs else ""
    return "".join(m.group() for name in ("rFonts", "sz", "szCs") for m in [re.search(r"<(?:\w+:)?%s\b[^>]*/>" % name, chunk)] if m)


STYLES = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman" w:cs="Times New Roman"/><w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="360" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:spacing w:after="240" w:line="276" w:lineRule="auto"/></w:pPr><w:rPr><w:b/><w:sz w:val="34"/><w:szCs w:val="34"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="120" w:line="276" w:lineRule="auto"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:customStyle="1" w:styleId="Reference"><w:name w:val="Reference"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="720" w:hanging="720"/></w:pPr></w:style></w:styles>"""


def create(blocks):
    """A new, simple Word file. blocks: [{"text", "style": Title|Heading1|Reference|"", "italic"}]."""
    body = []
    for block in blocks:
        ppr = f'<w:pPr><w:pStyle w:val="{block["style"]}"/></w:pPr>' if block.get("style") else ""
        # Characters XML does not allow are dropped; pasted text can contain them.
        text = re.sub(r"[^\t\n\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", block["text"])
        text = " ".join(text.split("\n"))
        body.append(new_paragraph("w:", ppr, text, block.get("italic", "")))
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="{W}"><w:body>{"".join(body)}'
                '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>')
    package = "http://schemas.openxmlformats.org/package/2006/"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    kind = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    files = {
        "[Content_Types].xml": head + f'<Types xmlns="{package}content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{kind}document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{kind}styles+xml"/></Types>',
        "_rels/.rels": head + f'<Relationships xmlns="{package}relationships"><Relationship Id="rId1" Type="{office}officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": head + f'<Relationships xmlns="{package}relationships"><Relationship Id="rId1" Type="{office}styles" Target="styles.xml"/></Relationships>',
        "word/document.xml": document, "word/styles.xml": STYLES}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name, value in files.items():
            target.writestr(name, value)
    return out.getvalue()
