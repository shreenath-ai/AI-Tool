"""One document through the steps: reading, checking, saving, and getting the Word file back."""
import io
import re
import zipfile
import pytest
from writinglab import about, citing, config, db, flow, phrases, task, word
from writinglab.extract import extract

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
SOURCE = "Across the sites we visited, access to reliable transport is closely linked to how much time students spend on campus, above all in the evening."
P = lambda *runs, ppr="": f"<w:p>{ppr}" + "".join(f"<w:r>{'<w:rPr>' + f + '</w:rPr>' if f else ''}<w:t xml:space=\"preserve\">{t}</w:t></w:r>" for f, t in runs) + "</w:p>"


def docx(body, name="word/document.xml", extra=()):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="%s"/></Relationships>' % name)
        z.writestr(name, f'<?xml version="1.0" encoding="UTF-8"?><w:document {W} xmlns:x="urn:other" x:keep="yes"><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>')
        z.writestr("word/media/picture.png", b"\x89PNG not really")
        for key, value in extra:
            z.writestr(key, value)
    return out.getvalue()


ESSAY = docx(
    P(("", "Transport and engagement"), ppr='<w:pPr><w:jc w:val="center"/></w:pPr>')
    # One sentence in bold and another split over three runs, as Word does.
    + P(("", "It is important to note that transport plays a crucial role in "), ("<w:b/>", "student life"), ("", ". Access to reliable trans"), ("", "port is closely linked to how much time "), ("<w:i/>", "students"), ("", " spend on campus. Costs &amp; fares matter."))
    + "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Group</w:t></w:r></w:p><w:p><w:r><w:t>Size 42</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    + P(("", "Each of the studies were small."), ("", " The sample was 😀 small too."))
    + P(("", "References"))
    + P(("", "Adams, A. (2018). "), ("<w:i/>", "Buses"), ("", ". Press."), ppr='<w:pPr><w:ind w:left="720" w:hanging="720"/></w:pPr>')
    + P(("", "Osei, K. (2019). Time to travel. Press."), ppr='<w:pPr><w:ind w:left="720" w:hanging="720"/></w:pPr>'))


def document_xml(data, name="word/document.xml"):
    return zipfile.ZipFile(io.BytesIO(data)).read(name).decode()


def work(client, job):
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
    task.run(job)
    out = client.get("/api/jobs/" + job).json()
    assert out["state"] in ("succeeded", "partial"), out["error"]
    return out


def add(client, name, data, **form):
    response = client.post("/api/documents", files={"file": (name, data)}, data=form)
    assert response.status_code == 202, response.text
    work(client, response.json()["job_id"])
    return response.json()


def ready(client, name="essay.docx", data=ESSAY):
    info = add(client, name, data)
    assert client.post(f"/api/versions/{info['version_id']}/confirm", json={"reviewed": True, "english": True}).status_code == 200
    return info["document_id"]


def get(client, doc):
    return client.get("/api/flow/" + doc).json()


def run_step(client, doc, step):
    response = client.post(f"/api/flow/{doc}/{step}/start", json={})
    assert response.status_code == 202, response.text
    work(client, response.json()["job_id"])
    return get(client, doc)


def save(client, doc, step, choices, reviewed=True, version=None):
    return client.post(f"/api/flow/{doc}/{step}/save", json={"reviewed": reviewed, "version_id": version or get(client, doc)["version"], "choices": choices})


def fake_grammar(monkeypatch, *pairs):
    def check(ex, language, **_):
        issues = []
        for number, (old, new) in enumerate(pairs, 1):
            at = ex["text"].index(old)
            issues.append({"id": f"g{number}", "start": at, "end": at + len(old), "original": old, "message": "Check this.", "kind": "grammar", "rule": "X", "replacements": new})
        return {"issues": issues, "language": language}
    monkeypatch.setattr("writinglab.grammar.check", check)


# --- Word files ---------------------------------------------------------------------------------

def test_word_reading_covers_the_whole_file():
    body = (P(("", "First.")) + f'<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr><w:sdtContent>{P(("", "Contents 1"))}</w:sdtContent></w:sdt>'
            + f"<w:sdt><w:sdtContent>{P(('', 'References'))}{P(('', 'Inside a content control.'))}</w:sdtContent></w:sdt>"
            + '<w:p><w:r><w:t>self</w:t><w:noBreakHyphen/><w:t>esteem</w:t><w:br/><w:t>next</w:t></w:r><w:del><w:r><w:delText>gone</w:delText></w:r></w:del>'
              '<w:moveFrom><w:r><w:t>moved away</w:t></w:r></w:moveFrom><w:r><w:txbxContent><w:p><w:r><w:t>box</w:t></w:r></w:p></w:txbxContent></w:r><w:ins><w:r><w:t> added</w:t></w:r></w:ins></w:p>')
    got = extract(docx(body, "word/document2.xml"), "a.docx")
    assert got["text"] == "First.\n\nReferences\n\nInside a content control.\n\nself-esteem\nnext added"
    assert any("Text boxes" in w for w in got["warnings"]) and any("Tracked" in w for w in got["warnings"]) and any("contents" in w for w in got["warnings"])


def test_word_edit_changes_only_the_chosen_words():
    before = extract(ESSAY, "a.docx")
    block = next(b for b in before["blocks"] if "crucial" in before["text"][b["start"]:b["end"]])
    text = before["text"][block["start"]:block["end"]]
    new = text.replace("plays a crucial role in", "is important in").replace("transport is closely", "<transport> is closely").replace("Costs & fares", "Costs")
    data = word.edit(ESSAY, {block["location"]: word.small_changes(text, new)})
    assert extract(data, "a.docx")["text"] == before["text"].replace(text, new)
    xml = document_xml(data)
    assert '<w:b/></w:rPr><w:t xml:space="preserve">student life</w:t>' in xml and '<w:i/></w:rPr><w:t xml:space="preserve">students</w:t>' in xml
    assert 'x:keep="yes"' in xml and "&lt;" in xml and "&amp;" not in xml
    assert zipfile.ZipFile(io.BytesIO(data)).read("word/media/picture.png") == b"\x89PNG not really"


def test_word_edit_keeps_formatting_when_only_a_capital_changes():
    data = docx(P(("", "It can be seen that "), ("<w:b/>", "timetables"), ("", " matter.")))
    got = word.edit(data, {"paragraph 1": word.small_changes("It can be seen that timetables matter.", "Timetables matter.")})
    assert '<w:b/></w:rPr><w:t xml:space="preserve">Timetables</w:t>' in document_xml(got)


def test_new_reference_takes_the_font_of_the_list():
    font = '<w:rFonts w:ascii="Georgia"/><w:b/><w:sz w:val="22"/>'
    got = word.edit(docx(P(("", "References")) + P((font, "Adams, A. (2018). Buses."))), {}, [{"after": "paragraph 2", "like": "paragraph 2", "text": "Hart, J. (2021). Getting there.", "italic": "Getting there"}])
    assert document_xml(got).count('<w:rFonts w:ascii="Georgia"/>') == 4 and document_xml(got).count("<w:b/>") == 1


def test_word_edit_matches_plain_editing_everywhere():
    """Replace, delete and insert at every word of every paragraph; the file must always read back as expected."""
    before = extract(ESSAY, "a.docx")
    tried = 0
    for block in before["blocks"]:
        text = before["text"][block["start"]:block["end"]]
        if block["kind"] != "prose":
            continue
        for match in list(re.finditer(r"\S+", text)):
            for value in ("NEW", "two words", match.group() + " more"):
                new = text[:match.start()] + value + text[match.end():]
                data = word.edit(ESSAY, {block["location"]: word.small_changes(text, new)})
                assert extract(data, "a.docx")["text"].split() == before["text"].replace(text, new).split()
                tried += 1
    assert tried > 100


def test_unsafe_word_files_are_refused():
    with pytest.raises(word.WordError):
        word.walk(b'<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>')


def test_new_word_file_reads_back():
    data = word.create([{"text": "A <title> & more", "style": "Title"}, {"text": "Body\x07 text\nsame paragraph."}, {"text": "Hart, J. (2021). Getting there.", "style": "Reference", "italic": "Getting there"}])
    got = extract(data, "new.docx")
    assert got["text"] == "A <title> & more\n\nBody text same paragraph.\n\nHart, J. (2021). Getting there."
    assert got["blocks"][0]["heading"] == 1 and "<w:i/>" in document_xml(data)


def test_broken_lines_become_paragraphs_again():
    pasted = ("Engagement is widely understood as the time and effort that students\ngive to their studies. Access to reliable long-\nterm transport is closely linked to how much\n"
              "time students spend on campus and in the library.\n\nA second paragraph starts here and runs over the end of this line\nbefore it stops in the middle of the next one.")
    got = extract(pasted.encode(), "paste.txt")
    assert len(got["blocks"]) == 2 and "long-term transport" in got["text"] and "students give" in got["text"]
    # Ordinary paragraphs, one per line, are left alone.
    assert len(extract(b"One short paragraph.\nAnother one here.\nReferences\nHart, J. (2021). Title.", "p.txt")["blocks"]) == 4


# --- sentences, phrases and citations -----------------------------------------------------------

def test_sentences_are_not_cut_at_abbreviations():
    text = "Smith et al. (2020) found a 3.5% rise, e.g. in Leeds. “It works,” said J. Hart (p. 4). See Fig. 2. Does it? Yes!"
    assert [text[a:b] for a, b in phrases.sentences(text)] == ["Smith et al. (2020) found a 3.5% rise, e.g. in Leeds.", "“It works,” said J. Hart (p. 4).", "See Fig. 2.", "Does it?", "Yes!"]


@pytest.mark.parametrize("text", ["Furthermore, costs rose in 2019.", "Distributionally robust models are robust here.", "Buses play an important role in a town.", "The results were significant (p < .05).", "Students walked to campus every day.",
                                  "The author calls it “a rich tapestry of voices” in chapter two.", "This study used a robust regression model."])
def test_ordinary_sentences_are_not_pointed_at(text):
    assert phrases.stock_phrases(text) == []


@pytest.mark.parametrize("old, new", [
    ("It is important to note that transport plays a crucial role in student life.", "Transport is important in student life."),
    ("Plugs may play a crucial role in this.", "Plugs may be important in this."),
    ("Buses play a crucial role in this.", "Buses are important in this."),
    ("However, it should be noted that the sample was small.", "However, the sample was small."),
    ("We hope to shed light on this.", "We hope to help explain this."),
    ("It is of paramount importance and, moreover, of value.", "It is of great importance and, also, of value."),
    ("A more holistic approach is needed.", None),
    ("This essay delves into the causes of inflation.", "This essay examines the causes of inflation."),
    ("A multifaceted and holistic approach may help.", "A complex and broad approach may help."),
    ("In conclusion, it can be seen that timetables matter as much as fares.", "Timetables matter as much as fares."),
    ("This is an intricate interplay of an hour and a European law.", "This is a complex relationship of an hour and a European law."),
])
def test_plain_words(old, new):
    assert phrases.stock_phrases(old)
    assert phrases.plain_words(old) == new


def test_citations_use_only_the_given_details():
    details = {"author": "Hart, J. & Smith, B.", "year": "2021", "title": "Getting to campus", "page": "4-5"}
    assert [citing.citation(s, details) for s in citing.STYLES] == ["(Hart & Smith, 2021, pp. 4-5)", "(Hart and Smith, 2021, pp. 4-5)", "(Hart and Smith 4-5)", "(Hart and Smith 2021, 4-5)"]
    assert citing.reference("APA", details)["text"] == "Hart, J., & Smith, B. (2021). Getting to campus."
    assert citing.citation("APA", details | {"page": ""}) == "(Hart & Smith, 2021)"
    assert citing.reference("APA", details | {"author": "World Health Organization"})["text"] == "World Health Organization. (2021). Getting to campus."


def test_a_source_without_an_author_is_cited_by_its_title():
    details = {"author": "", "year": "n.d.", "title": "Getting to campus", "page": "4"}
    assert citing.citation("APA", details) == "(“Getting to campus”, n.d., p. 4)" and citing.citation("MLA", details) == "(“Getting to campus” 4)"
    assert citing.reference("APA", details)["text"] == "Getting to campus. (n.d.)."
    assert citing.reference("APA", details, "https://example.org/a")["text"] == "Getting to campus. (n.d.). https://example.org/a"
    assert citing.reference("MLA", details, "https://example.org/a")["text"] == "Getting to campus. n.d. example.org/a."
    assert flow.is_cited("As shown (“Getting to campus” 4).", citing.surnames(details))


# --- what a source says about itself ------------------------------------------------------------

@pytest.mark.parametrize("name,expected", [("Jane van Hart", "van Hart, J."), ("Hart, Jane B.", "Hart, J. B."), ("J.-P. O’Neill", "O’Neill, J. P."), ("LINDQVIST, MARIA", "Lindqvist, M."),
                                           ("United Nations", None), ("Student Engagement", None), ("admin", None), ("University of Leeds", None)])
def test_names(name, expected):
    assert about.person(name) == expected


@pytest.mark.parametrize("lines,meta,expected", [
    (["Journal of Campus Studies, Vol. 12, No. 3, 2021", "Getting to campus: transport and the", "evening student", "Jane Hart1, Bob K. Smith2*", "1 University of Leeds"], {}, ("Hart, J.; Smith, B. K.", "2021", "Getting to campus: transport and the evening student")),
    (["Time to travel", "To cite this article: Osei, K. and Mensah, A. (2019) Time to travel: a review, Transport Quarterly, 4(2), 11-20"], {}, ("Osei, K.; Mensah, A.", "2019", "Time to travel: a review")),
    (["World Health Organization", "Mental health of students in Europe", "© World Health Organization 2022"], {}, ("World Health Organization", "2022", "Mental health of students in Europe")),
    # The person who exported the file is not the author, and a capitalised line is not a name.
    (["Getting To Campus", "Student Engagement Report"], {"title": "Microsoft Word - final2.docx", "author": "Tom Typist"}, ("", "", "Getting To Campus")),
    # Running text has no title: nothing is made up.
    ([SOURCE], {}, ("", "", "")),
])
def test_details_from_a_first_page(lines, meta, expected):
    got = about.from_lines(lines, meta)
    assert (got["author"], got["year"], got["title"]) == expected


def test_details_from_a_web_page():
    got = about.from_page('<title>x</title><meta name="citation_author" content="Jane Hart"><meta name="citation_author" content="Smith, Bob"><meta name="citation_title" content="Getting to campus"><meta name="citation_publication_date" content="2021/05/03">')
    assert (got["author"], got["year"], got["title"], got["by_site"]) == ("Hart, J.; Smith, B.", "2021", "Getting to campus", False)
    got = about.from_page('<title>Buses - Campus News</title><meta property="og:site_name" content="Campus News"><script type="application/ld+json">{"@type":"Article","datePublished":"2007-01-01","dateModified":"2026-01-01","author":{"name":"Campus News"}}</script><h1>Buses</h1>')
    assert (got["author"], got["year"], got["title"], got["by_site"]) == ("Campus News", "", "Buses", True)
    for broken in ('<script type="application/ld+json">{{{</script>', '<script type="application/ld+json">[1,{"@graph":5,"author":[3]}]</script>', ""):
        assert about.from_page(broken)["author"] == ""


def test_page_numbers_need_to_count_up():
    assert about.printed_pages([["text", str(n)] for n in (145, 146, 147)]) == 145
    assert about.printed_pages([["Hart et al. 2021", "text here"]] * 3) is None and about.printed_pages([["7", "text"]]) is None


def source_pdf(pages):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    for lines in pages:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 9 Tf 14 TL 40 750 Td " + b" ".join(b"(" + line.encode() + b") Tj T*" for line in lines) + b" ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# --- the whole flow -----------------------------------------------------------------------------

def test_document_goes_through_every_step(owner, monkeypatch):
    monkeypatch.setattr("writinglab.rewriter.rewrite_sentence", lambda *a, **k: None)
    doc = ready(owner)
    assert get(owner, doc)["steps"] == {s: {"state": "new"} for s in flow.STEPS}
    assert owner.post(f"/api/flow/{doc}/sim/start", json={}).status_code == 409  # nothing to compare with
    source = add(owner, "hart-2021.txt", SOURCE.encode(), source_for=doc)["version_id"]
    assert [d["id"] for d in owner.get("/api/documents").json()] == [doc]  # a source is not one of the student's documents

    found = run_step(owner, doc, "sim")["steps"]["sim"]
    (item,) = found["items"]
    assert item["kind"] == "quote" and item["needs"] == "source" and item["to"] is None and item["source_name"] == "hart-2021.txt"
    assert round(found["share"]) == 24 and found["share"] == pytest.approx(100 * item["words"] / get(owner, doc)["words"])
    assert save(owner, doc, "sim", {"s1": {}}).status_code == 422
    assert owner.post(f"/api/flow/{doc}/details", json={"source": source, "author": "Hart, J.", "year": "2021", "title": "Getting to campus", "page": "4"}).status_code == 200
    (item,) = get(owner, doc)["steps"]["sim"]["items"]
    assert item["to"] == "“Access to reliable transport is closely linked to how much time students spend on campus” (Hart, 2021, p. 4)."
    assert save(owner, doc, "sim", {"s1": {}}, reviewed=False).status_code == 422
    assert get(owner, doc)["versions"] == 1  # nothing saved without the tick
    assert save(owner, doc, "sim", {"s1": {}}).status_code == 200
    now = get(owner, doc)
    assert now["versions"] == 2 and now["steps"]["sim"]["state"] == "done" and item["to"] in now["text"]
    assert now["text"].split("References\n\n")[1].split("\n\n") == ["Adams, A. (2018). Buses. Press.", "Hart, J. (2021). Getting to campus.", "Osei, K. (2019). Time to travel. Press."]

    (item,) = run_step(owner, doc, "hum")["steps"]["hum"]["items"]
    assert item["to"] == "Transport is important in student life."
    assert save(owner, doc, "hum", {"h1": {}}).status_code == 200

    fake_grammar(monkeypatch, ("were", ["was"]), ("small too", []))
    items = run_step(owner, doc, "gram")["steps"]["gram"]["items"]
    assert [i["to"] for i in items] == ["was", None]
    assert save(owner, doc, "gram", {"g2": {}}).status_code == 422
    assert save(owner, doc, "gram", {"g1": {"pick": "was"}, "g2": {"own": "also small"}}).status_code == 200

    now = run_step(owner, doc, "final")
    assert now["final"] == {"state": "succeeded", "share": 0} and now["versions"] == 4
    assert owner.get("/api/documents").json()[0]["next"] == "fin"
    response = owner.get(f"/api/documents/{doc}/word")
    assert "essay.docx" in response.headers["content-disposition"]
    text = extract(response.content, "a.docx")["text"]
    assert text.startswith("Transport and engagement\n\nTransport is important in student life. “Access to reliable transport")
    assert "Each of the studies was small. The sample was 😀 also small." in text and "Costs & fares matter." in text
    xml = document_xml(response.content)
    assert "<w:b/></w:rPr><w:t xml:space=\"preserve\">student life</w:t>" in xml and xml.count('w:hanging="720"') == 3
    assert owner.get(f"/api/documents/{'0' * 32}/word").status_code == 404


def test_reworded_text_gets_a_citation_and_a_new_reference_list(owner):
    doc = ready(owner, "paste.txt", b"My essay\nStudents who travel long distances are less likely to take part in societies, group work and evening events. I agree with this view.")
    source = add(owner, "lindqvist.txt", b"Students who travel long distances are less likely to join societies, group work or evening events in most cities.", source_for=doc)["version_id"]
    run_step(owner, doc, "sim")
    owner.put("/api/profile", json={"name": "Mira", "style": "Harvard"})
    owner.post(f"/api/flow/{doc}/details", json={"source": source, "author": "Lindqvist, A.", "year": "2020", "title": "The commuting student", "page": ""})
    (item,) = get(owner, doc)["steps"]["sim"]["items"]
    assert item["kind"] == "cite" and item["to"].endswith("and evening events (Lindqvist, 2020).")
    assert save(owner, doc, "sim", {item["id"]: {"own": "Long journeys keep students away from events (Lindqvist, 2020)."}}).status_code == 200
    assert get(owner, doc)["text"].endswith("I agree with this view.\n\nReferences\n\nLindqvist, A. (2020) The commuting student.")
    data = owner.get(f"/api/documents/{doc}/word").content
    assert extract(data, "a.docx")["text"] == get(owner, doc)["text"] and "<w:i/></w:rPr><w:t xml:space=\"preserve\">The commuting student" in document_xml(data)


def test_the_citation_is_ready_without_typing(owner):
    """The title page, the printed page number and the matching words all come from the PDF."""
    filler = "Nobody had counted the buses in this town before the winter term began."
    pdf = source_pdf([["Getting to campus", "Jane Hart1 and Bob Smith2", "1 University of Leeds", "Published 2021", "Abstract", filler, "145"],
                      [filler, "Access to reliable transport is closely linked to how much time", "students spend on campus, above all in the evening.", "146"], [filler, "147"]])
    doc = ready(owner)
    source = add(owner, "scan0017.pdf", pdf, source_for=doc)["version_id"]
    (item,) = run_step(owner, doc, "sim")["steps"]["sim"]["items"]
    assert item["needs"] is None and item["details"]["found"] and item["details"]["missing"] == []
    assert item["to"] == "“Access to reliable transport is closely linked to how much time students spend on campus” (Hart & Smith, 2021, p. 146)."
    assert item["reference"] == "Hart, J., & Smith, B. (2021). Getting to campus."
    # A correction by the student wins; its page belongs to this passage only.
    owner.post(f"/api/flow/{doc}/details", json={"source": source, "place": item["place"], "author": "Hart, J.", "year": "", "title": "Getting to campus", "page": "9"})
    (item,) = get(owner, doc)["steps"]["sim"]["items"]
    assert item["to"].endswith("(Hart, n.d., p. 9).")
    assert save(owner, doc, "sim", {"s1": {}}).status_code == 200
    assert "Hart, J. (n.d.). Getting to campus." in get(owner, doc)["text"]
    assert run_step(owner, doc, "final")["final"] == {"state": "succeeded", "share": 0}


def test_found_details_are_saved_and_recognised_later(owner):
    doc = ready(owner)
    add(owner, "a.txt", b"Getting to campus\nPublished 2021\n" + SOURCE.encode(), source_for=doc)
    (item,) = run_step(owner, doc, "sim")["steps"]["sim"]["items"]
    assert item["to"].endswith("campus” (“Getting to campus”, 2021).") and item["details"]["missing"] == ["author"]
    owner.put("/api/profile", json={"name": "Mira", "style": "MLA"})
    assert save(owner, doc, "sim", {"s1": {}}).status_code == 200
    assert "Getting to campus. 2021." in get(owner, doc)["text"]
    assert run_step(owner, doc, "final")["final"] == {"state": "succeeded", "share": 0}


def test_the_students_own_reference_list_gives_the_details(owner):
    essay = "My essay\nAccess to reliable transport is closely linked to how much time students spend on campus. I agree.\nReferences\nHart, J. and Smith, B. (2020) Getting to campus. Leeds Press."
    doc = ready(owner, "e.txt", essay.encode())
    add(owner, "a.txt", b"Getting to campus\nPublished 2021\n" + SOURCE.encode(), source_for=doc)
    (item,) = run_step(owner, doc, "sim")["steps"]["sim"]["items"]
    assert item["to"].endswith("(Hart & Smith, 2020).")
    save(owner, doc, "sim", {"s1": {}})
    assert get(owner, doc)["text"].count("Getting to campus") == 1  # not listed twice


def test_short_quotation_marks_are_moved(owner):
    essay = "My essay\nAccess to “reliable transport is closely linked” to how much time students spend on campus. I agree."
    doc = ready(owner, "e.txt", essay.encode())
    add(owner, "a.txt", b"Getting to campus\nPublished 2021\n" + SOURCE.encode(), source_for=doc)
    (item,) = run_step(owner, doc, "sim")["steps"]["sim"]["items"]
    assert item["to"] == "“Access to reliable transport is closely linked to how much time students spend on campus” (“Getting to campus”, 2021)."


def test_keeping_everything_saves_no_version(owner, monkeypatch):
    doc = ready(owner)
    fake_grammar(monkeypatch, ("were", ["was"]))
    run_step(owner, doc, "gram")
    assert save(owner, doc, "gram", {}).json()["used"] == 0
    now = get(owner, doc)
    assert now["versions"] == 1 and now["steps"]["gram"] == {"state": "done", "used": 0, "total": 1, "share": None, "skipped": False}
    assert save(owner, doc, "sim", {}).status_code == 200  # skipping the comparison is allowed
    assert get(owner, doc)["steps"]["sim"]["skipped"]


def test_old_results_cannot_be_saved_on_a_newer_version(owner, monkeypatch):
    doc = ready(owner)
    old = get(owner, doc)["version"]
    fake_grammar(monkeypatch, ("were", ["was"]))
    run_step(owner, doc, "hum")
    run_step(owner, doc, "gram")
    assert save(owner, doc, "gram", {"g1": {}}).status_code == 200
    assert save(owner, doc, "hum", {"h1": {}}, version=old).status_code == 409
    assert get(owner, doc)["steps"]["hum"]["state"] == "new"  # read again in the newest version
    assert save(owner, doc, "hum", {"h1": {}}).status_code == 409


def test_other_accounts_cannot_reach_a_document(owner, client):
    doc = ready(owner)
    client.cookies.clear()
    joined = client.post("/api/register", json={"name": "second", "password": "correct-test-password"})
    assert joined.status_code == 200
    client.headers["X-CSRF-Token"] = joined.json()["csrf"]
    for call in (client.get("/api/flow/" + doc), client.get(f"/api/documents/{doc}/word"), client.post(f"/api/flow/{doc}/gram/start", json={}),
                 client.post(f"/api/flow/{doc}/links", json={"url": "https://example.org/"}),
                 client.post(f"/api/flow/{doc}/gram/save", json={"version_id": "x", "choices": {}}),
                 client.post("/api/documents", files={"file": ("a.txt", b"words here")}, data={"source_for": doc})):
        assert call.status_code == 404


def test_sources_are_deleted_with_their_document(owner):
    doc = ready(owner)
    info = add(owner, "source.txt", SOURCE.encode(), source_for=doc)
    assert owner.delete("/api/documents/" + doc).status_code == 200
    with db.connection() as con:
        assert con.execute("SELECT (SELECT count(*) FROM documents)+(SELECT count(*) FROM flow)").fetchone()[0] == 0
    assert not db.version_path(info["version_id"]).exists() and info["document_id"] in db.read_json(config.DATA / "deletions.json")


def test_profile(owner):
    assert owner.get("/api/me").json()["profile"] is None
    assert owner.put("/api/profile", json={"name": " Mira ", "level": "PhD", "style": "MLA", "spelling": "en-US", "protected": ["student engagement", " "]}).status_code == 200
    assert owner.get("/api/me").json()["profile"] == {"name": "Mira", "level": "PhD", "style": "MLA", "spelling": "en-US", "protected": ["student engagement"]}
    assert owner.put("/api/profile", json={"style": "Made up"}).status_code == 422


def test_protected_words_are_never_changed():
    ex = extract(b"It is important to note that robust design plays a crucial role in the holistic approach.", "a.txt")
    import writinglab.rewriter as rewriter
    original, rewriter.rewrite_sentence = rewriter.rewrite_sentence, lambda *a, **k: None
    try:
        assert flow.suggest(ex, ["robust design"])["items"][0]["to"] is None
        assert flow.suggest(ex, [])["items"][0]["to"]
    finally:
        rewriter.rewrite_sentence = original


def used_words():
    with db.connection() as con:
        return con.execute("SELECT coalesce(sum(words),0) FROM usage").fetchone()[0]


def test_a_document_counts_once_for_all_steps_and_saved_versions(owner, monkeypatch):
    doc = ready(owner)
    fake_grammar(monkeypatch, ("were", ["was"]))
    add(owner, "source.txt", SOURCE.encode(), source_for=doc)
    run_step(owner, doc, "hum")  # the step with the fewest sentences comes first: still the whole document
    words = len(flow.tokens(get(owner, doc)["text"]))
    assert used_words() == words
    run_step(owner, doc, "sim")
    items = run_step(owner, doc, "gram")["steps"]["gram"]["items"]
    assert save(owner, doc, "gram", {items[0]["id"]: {}}).status_code == 200
    assert get(owner, doc)["versions"] == 2
    run_step(owner, doc, "sim")  # the saved version, and a repeat
    with db.connection() as con:  # days later, when the daily record is gone
        con.execute("DELETE FROM usage")
    run_step(owner, doc, "hum")
    assert used_words() == 0
    ready(owner)  # another document counts for itself
    other = [d["id"] for d in owner.get("/api/documents").json() if d["id"] != doc][0]
    run_step(owner, other, "gram")
    assert used_words() == words


def test_a_swapped_text_or_a_failed_check_counts_again(owner, monkeypatch):
    text = "Buses were late and trains were full. " + "Students walked home again. " * 3
    doc = ready(owner, "essay.txt", text.encode())
    fake_grammar(monkeypatch, ("were late", ["was late"]))
    job = owner.post(f"/api/flow/{doc}/gram/start", json={}).json()["job_id"]
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='failed' WHERE id=?", (job,))
    items = run_step(owner, doc, "gram")["steps"]["gram"]["items"]
    first = len(flow.tokens(text))
    assert used_words() == 2 * first  # the failed one is in the table, but not in the limit
    other = " ".join(f"different{i}" for i in range(40))
    assert save(owner, doc, "gram", {items[0]["id"]: {"own": other}}).status_code == 200
    run_step(owner, doc, "hum")
    now = len(flow.tokens(get(owner, doc)["text"]))
    assert used_words() == 2 * first + now
    run_step(owner, doc, "hum")
    assert used_words() == 2 * first + now


def test_free_repeats_have_an_end(owner, monkeypatch):
    doc = ready(owner)
    fake_grammar(monkeypatch, ("were", ["was"]))
    monkeypatch.setattr(config, "CHECKS_PER_DOCUMENT", 2)
    monkeypatch.setattr(db, "words_left", lambda con, owner: 5000)
    run_step(owner, doc, "gram")
    run_step(owner, doc, "hum")
    response = owner.post(f"/api/flow/{doc}/hum/start", json={})
    assert response.status_code == 429 and "CHECK_LIMIT" in response.json()["detail"]
