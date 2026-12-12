import io
import zipfile
import pytest
from writinglab.extract import extract, ContentError
from writinglab.similarity import compare, merge_spans
from writinglab.text import tokens
from writinglab.preservation import check

TEXT = "The review included twenty four independent studies from several countries and assessed attendance outcomes over three years."

def reference(text, identifier="r1"):
    return {"id": identifier, "text": text, "title": "Reference"}

def test_exact_copy():
    r = compare(TEXT, [reference(TEXT)])
    assert r["coverage"] == 100
    assert r["matched_words"] == len(tokens(TEXT))
    assert r["matches"][0]["source_excerpt"] == TEXT[:-1]

def test_multiple_sources_never_triple_count():
    r = compare(TEXT, [reference(TEXT, str(i)) for i in range(3)])
    assert r["coverage"] == 100
    assert len(r["matches"]) == 3

def test_overlapping_matches_union():
    text = " ".join("word" + str(i) for i in range(40))
    words = text.split()
    r = compare(text, [reference(" ".join(words[:25])), reference(" ".join(words[15:]), "r2")])
    assert r["matched_words"] == 40
    assert r["coverage"] == 100

def test_empty_is_not_assessable():
    assert compare("", [reference(TEXT)])["coverage"] is None
    assert compare("", [reference(TEXT)])["state"] == "not_assessable"

def test_no_match_is_zero_with_available_reference():
    assert compare(TEXT, [reference("unrelated material")])["coverage"] == 0

def test_small_common_phrase_below_minimum():
    assert compare("a common phrase in academic work", [reference("a common phrase in academic work")])["coverage"] == 0

def test_normalization_keeps_codepoint_spans():
    text = "😀 “The ﬁndings” remain preliminary."
    normal = tokens(text)
    assert normal[1]["value"] == "findings"
    assert text[normal[1]["start"]:normal[1]["end"]] == "ﬁndings"

def test_unicode_casefold_match():
    assert compare("The ﬁndings of this study suggest that further independent research is required before implementation", [reference("the findings of this study suggest that further independent research is required before implementation")])["coverage"] == 100

def test_merge_adjacent_and_nested():
    assert merge_spans([(0, 10), (5, 6), (10, 20), (30, 40)]) == [[0, 20], [30, 40]]

def test_number_negation_and_citation_changes():
    result = check('In 2023, Jane Smith did not find improvement [12]. "Keep this."', 'In 2024, Jane Smith did find improvement [13]. "Change this."')
    kinds = {c["category"] for c in result["changes"]}
    assert {"numbers_and_dates", "citations", "quotations", "negations"} <= kinds
    assert not result["automatic_acceptance_allowed"]

def test_protected_phrase_reported():
    assert any(c["category"] == "protected_text" for c in check("alpha beta", "alpha", ["beta"])["changes"])

def test_written_numbers_months_and_units_are_reported():
    changes = check('In March, twenty four samples took five hours.', 'In April, twenty five samples took five minutes.')['changes']
    assert {'written_numbers','months','units'} <= {c['category'] for c in changes}

def test_utf8_bom_and_crlf():
    result = extract(b"\xef\xbb\xbfFirst paragraph.\r\n\r\nSecond paragraph.", "test.txt")
    assert result["word_count"] == 4
    for b in result["blocks"]:
        assert result["text"][b["start"]:b["end"]]

@pytest.mark.parametrize("data,name", [(b"", "empty.txt"), (b"\x00aaa", "binary.txt"), (b"bad", "bad.docx"), (b"bad", "bad.pdf"), (b"text", "bad.exe"), (b"\xff", "encoding.txt")])
def test_invalid_extractions(data, name):
    with pytest.raises(ContentError):
        extract(data, name)

def docx(xml):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", xml)
    return output.getvalue()

def test_docx_table_location():
    data = docx('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hello world</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Value 42</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>')
    r = extract(data, "sample.docx")
    assert r["blocks"][1]["kind"] == "table"
    assert "cell 1" in r["blocks"][1]["location"]

def test_docx_external_entity_rejected():
    data = docx('<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///C:/Windows/win.ini">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>')
    with pytest.raises(ContentError):
        extract(data, "unsafe.docx")

def test_docx_compression_bomb_rejected():
    with pytest.raises(ContentError, match="ARCHIVE_LIMIT"):
        extract(docx("A" * 200000), "bomb.docx")

def test_scanned_pdf_not_zero():
    from pypdf import PdfWriter
    out = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(out)
    with pytest.raises(ContentError, match="EMPTY_EXTRACTION"):
        extract(out.getvalue(), "scan.pdf")

def test_text_pdf_extracts_page_location():
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    content = DecodedStreamObject()
    content.set_data(b'BT /F1 12 Tf 20 300 Td (The sample contains readable text on this page.) Tj ET')
    page[NameObject('/Contents')] = content
    output = io.BytesIO()
    writer.write(output)
    result = extract(output.getvalue(), 'text.pdf')
    assert result['blocks'][0]['location'] == 'page 1'
    assert 'readable text' in result['text']

def test_short_neighbouring_paragraphs_form_scored_passage():
    from writinglab.detector import Detector
    # Mapping-only test double; production inference is exercised by smoke_live.py.
    detector = object.__new__(Detector)
    detector.manifest = {'id':'test_mapping_only'}
    detector.score = lambda texts: [0.5 for _ in texts]
    text = ('First paragraph contains enough material to contribute context. ' * 4 + '\n\n' +
            'Second paragraph adds further discussion and supporting explanation. ' * 4)
    extraction = extract(text.encode(), 'sample.txt')
    result = detector.analyse(extraction)
    assert result['scored_words'] == extraction['word_count']
    assert len(result['passages']) == 1

def test_tables_are_never_counted_as_detector_prose():
    from writinglab.detector import Detector
    detector = object.__new__(Detector)
    detector.manifest = {'id':'test_mapping_only'}
    detector.score = lambda texts: [0.5 for _ in texts]
    text = 'word ' * 100
    extraction = {'text':text, 'blocks':[{'start':0,'end':len(text),'kind':'table','location':'table 1'}], 'word_count':100}
    result = detector.analyse(extraction)
    assert result['state'] == 'not_assessable'
    assert result['scored_words'] == 0

def test_weighted_threshold_boundary_and_exclusions():
    from writinglab.detector import aggregate
    spans = [dict(start=0,end=100,words=80,eligible=True,score=.6),
             dict(start=100,end=300,words=120,eligible=True,score=.1),
             dict(start=310,end=340,words=10,eligible=False)]
    assert aggregate(spans, 215)["flagged_coverage"] is None
    r = aggregate(spans, 215, .6)
    assert r["flagged_coverage"] == 40
    assert r["mean_passage_score"] == pytest.approx(.3)
    assert (r["excluded_words"],r["short_prose_words"]) == (5,10)
    assert aggregate([],0,.6)["flagged_coverage"] is None
    with pytest.raises(ValueError):
        aggregate(spans+spans,430,.6)

def test_jaccard_is_independent_of_exact_coverage():
    r = compare("a b c d", [reference("a b c e")], n=2, minimum=4)
    assert r["coverage"] == 0
    assert r["sources"][0]["jaccard"] == .5
    assert compare("a", [reference("b")])["sources"][0]["jaccard"] is None
    assert compare(TEXT, [])["coverage"] is None

def test_sensitive_changes():
    changes = check("NASA WOULDn't pay -50kg. May May", "ESA paid 50kg.", ["May"])["changes"]
    assert {"acronyms","contractions","signed_amounts"} <= {c["category"] for c in changes}
    assert dict(category="protected_text", action="removed", value="May", count=2) in changes
