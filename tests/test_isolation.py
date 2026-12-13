"""Untrusted files and web pages are handled in a separate, limited process."""
import io
import time
import zlib

import pytest

from writinglab import db, isolation
from writinglab.extract import extract as extract_here
from writinglab.isolation import IsolationError
from writinglab.task import run


def docx(xml):
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
    return out.getvalue()


DOCX = docx('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            '<w:p><w:r><w:t>Isolated parsing returns the same text.</w:t></w:r></w:p></w:body></w:document>')


def text_pdf(pages, words_per_page=150):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    line = " ".join(["sample"] * 10)
    for _ in range(pages):
        page = writer.add_blank_page(width=600, height=800)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        content = DecodedStreamObject()
        rows = b" ".join(b"(" + line.encode() + b") Tj 0 -14 Td" for _ in range(words_per_page // 10))
        content.set_data(b"BT /F1 10 Tf 20 760 Td " + rows + b" ET")
        page[NameObject("/Contents")] = content
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def bomb_pdf(megabytes):
    """A one-page PDF whose content stream inflates to `megabytes` of text-drawing commands."""
    packer = zlib.compressobj(9)
    piece = b"(word word word word word) Tj "
    chunk = piece * (1024 * 1024 // len(piece))  # Whole commands only.
    stream = b"".join(packer.compress(chunk) for _ in range(megabytes)) + packer.flush()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.7\n")
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    table = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % offset for offset in offsets))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table))
    return out.getvalue()


@pytest.mark.parametrize("data, name", [(b"First line.\n\nSecond line here.", "a.txt"), (DOCX, "a.docx")])
def test_isolated_extract_matches_direct_extract(data, name):
    assert isolation.extract(data, name) == extract_here(data, name)


def test_parser_errors_keep_their_message():
    with pytest.raises(IsolationError, match="INVALID_DOCX"):
        isolation.extract(b"not a zip", "a.docx")


def test_long_text_pdf_parses_within_limits():
    started = time.monotonic()
    result = isolation.extract(text_pdf(30), "long.pdf")
    assert result["word_count"] == 30 * 150
    assert time.monotonic() - started < isolation.LIMITS["extract"]["wall"]


@pytest.mark.parametrize("megabytes, error", [(1, "WORD_LIMIT"), (20, "PAGE_TOO_COMPLEX"), (400, "INVALID_PDF")])
def test_compression_bombs_fail_quickly(megabytes, error):
    data = bomb_pdf(megabytes)
    assert len(data) < 1024 * 1024
    started = time.monotonic()
    with pytest.raises(IsolationError, match=error):
        isolation.extract(data, "bomb.pdf")
    assert time.monotonic() - started < 10


def test_memory_limit():
    assert isolation.run("probe", {"action": "allocate", "mb": 64}) == 64 * 1024 * 1024
    with pytest.raises(IsolationError, match="_LIMIT"):
        isolation.run("probe", {"action": "allocate", "mb": 2048})


def test_cpu_limit():
    with pytest.raises(IsolationError, match="_LIMIT"):
        isolation.run("probe", {"action": "spin"}, {"cpu": 1, "wall": 30})


def test_wall_clock_limit():
    started = time.monotonic()
    with pytest.raises(IsolationError, match="_TIMEOUT"):
        isolation.run("probe", {"action": "sleep", "seconds": 30}, {"wall": 1})
    assert time.monotonic() - started < 10


def test_no_secrets_or_files_reach_the_child(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-not-a-real-key")
    monkeypatch.setenv("WRITINGLAB_DATA", "somewhere")
    seen = isolation.run("probe", {"action": "environment"})
    assert not {"TAVILY_API_KEY", "WRITINGLAB_DATA", "PATH", "HOME", "USERPROFILE"} & set(seen["keys"])
    assert seen["cwd_entries"] == []


def test_network_only_for_fetching():
    assert isolation.run("probe", {"action": "connect"}) == "blocked"
    assert isolation.run("probe", {"action": "connect"}, {"network": True}) == "allowed"


def test_no_child_processes():
    assert isolation.run("probe", {"action": "spawn"}) == "blocked"


def test_extraction_job_uses_isolation(owner, monkeypatch):
    calls = []
    real = isolation.extract
    monkeypatch.setattr(isolation, "extract", lambda data, name: calls.append(name) or real(data, name))
    response = owner.post("/api/documents", files={"file": ("draft.txt", b"Some words to extract here.", "text/plain")})
    info = response.json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running',heartbeat=? WHERE id=?", (time.time(), info["job_id"]))
    run(info["job_id"])
    assert calls == ["draft.txt"]
    assert owner.get("/api/jobs/" + info["job_id"]).json()["state"] == "succeeded"


def test_source_fetching_stops_at_the_time_budget(owner, monkeypatch):
    from writinglab import task
    response = owner.post("/api/documents", files={"file": ("draft.txt", b"Some words to check here today.", "text/plain")})
    info = response.json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running',heartbeat=? WHERE id=?", (time.time(), info["job_id"]))
    run(info["job_id"])
    owner.post(f"/api/versions/{info['version_id']}/confirm", json={"reviewed": True, "english": True})
    fetched = []
    monkeypatch.setattr(isolation, "fetch", lambda url: fetched.append(url))
    monkeypatch.setattr(task, "FETCH_BUDGET", -1)
    job = owner.post("/api/analyses", json={"version_id": info["version_id"], "detector": False,
                                            "urls": ["https://example.com/a", "https://example.com/b"]}).json()["job_id"]
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
    run(job)
    result = owner.get("/api/jobs/" + job).json()["result"]
    assert fetched == []
    assert any(e.startswith("SOURCE_BUDGET: 2 sources") for e in result["errors"])
    assert result["similarity"]["discovery"]["urls_attempted"] == 0
