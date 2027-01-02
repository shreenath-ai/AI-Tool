"""Finding a paper for a sentence without a source. No test asks the real databases or the real models."""
import io
import json
import zipfile
import httpx
import numpy as np
import pytest
from test_flow import ESSAY, P, docx, get, ready, save, work
from writinglab import citing, config, db, finding, flow, meaning
from writinglab.extract import build

CLAIM = "Urban trees lower air temperatures in cities during hot summers."
FINDING = "Across forty cities, urban trees lowered summer air temperatures by two degrees."
ABSTRACT = "This study examines urban trees and air temperatures in cities. " + FINDING + " More planting is needed in the warmest districts, and money for it is short."
WORK = {"DOI": "10.1000/Trees.1", "type": "journal-article", "title": ["Urban trees and <i>summer</i> heat"], "author": [{"family": "HART", "given": "Jane Ann"}, {"family": "Müller", "given": "Öz"}],
        "published-print": {"date-parts": [[2021, 4]]}, "issued": {"date-parts": [[2020]]}, "container-title": ["City Climate"], "volume": "12", "issue": "3", "page": "45-67"}


def essay(*paragraphs):
    return build([(f"paragraph {n}", p, "prose") for n, p in enumerate(paragraphs, 1)], [], "")


def found(ex):
    return [ex["text"][c["start"]:c["end"]] for c in finding.wanted(ex)[0]]


class Fake(finding.Services):
    """The three databases, answering from memory and writing down every request."""
    def __init__(self, work=WORK, abstract=ABSTRACT):
        super().__init__()
        self.sent, self.work, self.abstract = [], work, abstract

    def get(self, url, params=None):
        self.sent.append((url, params or {}))
        if "openalex" in url:
            words = {}
            for place, word in enumerate(self.abstract.split()):
                words.setdefault(word, []).append(place)
            return {"results": [{"doi": "https://doi.org/10.1000/trees.1", "title": "Urban trees and summer heat", "cited_by_count": 9, "abstract_inverted_index": words}]}
        if "europepmc" in url:
            raise httpx.ConnectError("down")
        return {"message": {"items": [self.work] if self.work and "filter" in (params or {}) and "doi:" in params["filter"] else []}}


@pytest.fixture
def models(monkeypatch):
    """Meaning is the share of common words, and the local model agrees with everything it is shown."""
    asked = []
    def vectors(texts, batch=32):
        words = sorted({w for t in texts for w in finding.key_stems(t)})
        out = np.array([[w in finding.key_stems(t) for w in words] for t in texts], np.float32)
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1)
    monkeypatch.setattr(meaning, "available", lambda: True)
    monkeypatch.setattr(meaning, "vectors", vectors)
    monkeypatch.setattr(finding, "CLOSE", .3)
    monkeypatch.setattr(finding, "judge", lambda claim, text: asked.append((claim, text)) or .99)
    return asked


# --- which sentences ------------------------------------------------------------------------------

def test_only_claims_without_a_source_are_looked_up():
    ex = essay("Introduction", f"{CLAIM} Trees reduce street noise in large cities (Hart, 2021). I think parks improve my daily mood a lot. This essay shows that parks reduce stress. "
               "Do parks reduce stress among older people? This reduces costs for every city council. Jones (2019) found that parks reduce stress in cities. "
               "“Parks always reduce stress among city people,” one visitor said.", "Studies show that 40% of city people rarely visit parks.", "References", "Hart, J. (2021). Trees reduce heat in large cities.")
    assert found(ex) == [CLAIM, "Studies show that 40% of city people rarely visit parks."]


def test_the_clearest_claims_come_first_when_there_are_many():
    ex = essay(*[f"Parks number{'abcdefghijklmnopqrstuvwxyz'[n]} reduce noise near busy roads." for n in range(20)], "Research shows that parks increase house prices by 8%.")
    claims, total = finding.wanted(ex)
    assert total == 21 and len(claims) == finding.MAX_CLAIMS and claims[-1]["strong"] and claims == sorted(claims, key=lambda c: c["start"])


def test_only_key_words_leave_the_computer(isolated, models):
    services = Fake()
    text = "Studies show that urban trees near Mira Patel lower air temperatures by 3.5% in cities, see mira@example.org."
    finding.find(essay(text), ["Mira Patel"], services=services)
    asked = " ".join(str(p) for _, p in services.sent)
    assert "urban trees" in asked and not any(x in asked.casefold() for x in ("mira", "patel", "3.5", "example.org", "studies show"))
    assert {httpx.URL(u).host for u, _ in services.sent} <= set(finding.HOSTS)
    with pytest.raises(ValueError):
        finding.Services().get("https://example.org/works")


# --- which papers ---------------------------------------------------------------------------------

def test_a_supporting_paper_is_found_with_the_publishers_details(isolated, models):
    got = finding.find(essay(CLAIM), services=Fake())
    assert [p["finding"] for p in got["claims"][0]["papers"]] == [FINDING]
    source = got["references"][0]
    assert source["about"] == {"author": "Hart, J. A.; Müller, O.", "year": "2021", "title": "Urban trees and summer heat", "journal": "City Climate", "volume": "12", "issue": "3", "page_range": "45-67"}
    assert source["url"] == "https://doi.org/10.1000/trees.1" and got["unavailable"] is None
    assert all("examines" not in text for _, text in models)  # an aim is never shown to the model


@pytest.mark.parametrize("claim, text", [
    (CLAIM, "We ask whether urban trees lower air temperatures in cities."),
    (CLAIM, "It is a myth that urban trees lower air temperatures in cities."),
    (CLAIM, "Urban trees did not lower air temperatures in the cities we studied."),
    (CLAIM, "Urban trees influence air temperatures in cities."),
    ("Urban trees lower air temperatures by 5 degrees in cities.", "Urban trees lower air temperatures by 2 degrees in cities."),
    ("Urban trees do not lower air temperatures in cities.", "Urban trees lower air temperatures in cities."),
])
def test_findings_that_cannot_carry_the_claim_are_refused(claim, text):
    assert finding.refused(claim, text)
    assert not finding.refused(CLAIM, FINDING)


@pytest.mark.parametrize("change", [{"title": ["RETRACTED: Urban trees and summer heat"]}, {"updated-by": [{"type": "retraction"}]}, {"type": "posted-content"}, {"author": []},
                                    {"published-print": None, "issued": {"date-parts": [[None]]}}, {"title": ["Something about quite other things"]}])
def test_papers_that_cannot_be_cited_safely_are_not_offered(isolated, models, change):
    got = finding.find(essay(CLAIM), services=Fake(WORK | change))
    assert got["claims"][0]["papers"] == [] and got["references"] == []


def test_nothing_is_suggested_without_a_record_or_without_the_model(isolated, models, monkeypatch):
    assert finding.find(essay(CLAIM), services=Fake(work=None))["claims"][0]["papers"] == []
    monkeypatch.setattr(finding, "judge", lambda *a: .5)
    assert finding.find(essay(CLAIM), services=Fake())["claims"][0]["papers"] == []
    def off(*a):
        raise ValueError("MODEL_UNAVAILABLE: Start the local model server or retry later.")
    monkeypatch.setattr(finding, "judge", off)
    got = finding.find(essay(CLAIM), services=Fake())
    assert got["claims"] == [] and got["unavailable"].startswith("MODEL_UNAVAILABLE")


def test_openalex_stops_at_the_free_daily_amount(isolated, monkeypatch):
    monkeypatch.setattr(config, "OPENALEX_KEY", "")
    assert sum(finding.openalex_left() for _ in range(95)) == 90


# --- citations ------------------------------------------------------------------------------------

def test_article_references_name_the_journal():
    details = {"author": "Hart, J. A.; Müller, O.", "year": "2021", "title": "Urban trees", "journal": "City Climate", "volume": "12", "issue": "3", "page_range": "45-67"}
    url = "https://doi.org/10.1000/trees.1"
    got = {s: citing.reference(s, details, url) for s in citing.STYLES}
    assert {s: g["text"] for s, g in got.items()} == {
        "APA": "Hart, J. A., & Müller, O. (2021). Urban trees. City Climate, 12(3), 45-67. " + url,
        "Harvard": "Hart, J. A. and Müller, O. (2021) ‘Urban trees’, City Climate, 12(3), pp. 45-67. Available at: " + url + ".",
        "MLA": "Hart, J. A., and O. Müller. “Urban trees.” City Climate, vol. 12, no. 3, 2021, pp. 45-67, " + url + ".",
        "Chicago": "Hart, J. A., and O. Müller. 2021. “Urban trees.” City Climate 12 (3): 45-67. " + url + "."}
    assert all(g["italic"] == "City Climate" for g in got.values())


# --- the whole step -------------------------------------------------------------------------------

@pytest.fixture
def step(owner, models, monkeypatch):
    monkeypatch.setattr(config, "FIND_SOURCES", True)
    monkeypatch.setattr(finding, "Services", Fake)
    return owner


def check(client, doc):
    response = client.post(f"/api/flow/{doc}/sim/start", json={})
    assert response.status_code == 202, response.text
    work(client, response.json()["job_id"])
    return get(client, doc)["steps"]["sim"]


def test_one_press_puts_citation_and_reference_into_the_word_file(step):
    data = docx(P(("", "Trees in towns"),) + P(("", CLAIM + " "), ("<w:b/>", "Parks are pleasant places.")) + P(("", "References")) + P(("", "Adams, A. (2018). Buses. Press.")) + P(("", "Osei, K. (2019). Time to travel. Press.")))
    doc = ready(step, data=data)
    assert get(step, doc)["finds"] and get(step, doc)["sources"] == []
    sim = check(step, doc)
    item = sim["items"][0]
    assert sim["share"] is None and sim["found"]["papers"] == 1 and item["kind"] == "find"
    assert item["to"] == CLAIM[:-1] + " (Hart & Müller, 2021)." and item["source_excerpt"] == FINDING
    assert save(step, doc, "sim", {item["id"]: {}}, reviewed=False).status_code == 422  # never without the tick
    assert save(step, doc, "sim", {item["id"]: {"pick": item["source"]}}).status_code == 200
    after = get(step, doc)
    assert after["text"].split("\n\n")[1] == CLAIM[:-1] + " (Hart & Müller, 2021). Parks are pleasant places."
    assert [line.split(",")[0] for line in after["text"].split("\n\n")[3:]] == ["Adams", "Hart", "Osei"]
    assert "City Climate, 12(3), 45-67. https://doi.org/10.1000/trees.1" in after["text"] and after["steps"]["sim"]["state"] == "done"
    word = step.get(f"/api/documents/{doc}/word").content
    assert "(Hart &amp; Müller, 2021)" in zipfile.ZipFile(io.BytesIO(word)).read("word/document.xml").decode()


def test_own_wording_keeps_the_reference(step):
    doc = ready(step, data=docx(P(("", CLAIM))))
    item = check(step, doc)["items"][0]
    assert save(step, doc, "sim", {item["id"]: {"own": "Trees cool cities (Hart & Müller, 2021)."}}).status_code == 200
    assert "Trees cool cities (Hart & Müller, 2021).\n\nReferences\n\nHart, J. A., & Müller, O. (2021)" in get(step, doc)["text"]


def test_a_sentence_without_a_clear_paper_is_named(step, monkeypatch):
    monkeypatch.setattr(finding, "judge", lambda *a: .1)
    strong = "Studies show that urban trees lower air temperatures in cities."
    sim = check(step, ready(step, data=docx(P(("", strong)))))
    assert sim["items"] == [] and sim["found"]["without"] == [strong]


def test_same_name_and_year_as_another_source_is_not_offered(step):
    data = docx(P(("", CLAIM)) + P(("", "References")) + P(("", "Hart, J. (2021). A quite different book about buses. Press.")))
    assert check(step, ready(step, data=data))["items"] == []


def test_words_copied_from_a_found_paper_are_shown(step):
    sim = check(step, ready(step, data=docx(P(("", CLAIM)) + P(("", FINDING)))))
    copied = next(i for i in sim["items"] if i["kind"] == "quote")
    assert copied["to"].startswith("“Across forty cities") and "(Hart & Müller, 2021)" in copied["to"] and sim["share"] > 0


def test_the_student_can_switch_it_off(step):
    doc = ready(step)
    assert step.post(f"/api/flow/{doc}/sim/start", json={"find": False}).status_code == 409


def test_looking_for_papers_waits_behind_short_checks(step):
    doc = ready(step)
    job = step.post(f"/api/flow/{doc}/sim/start", json={}).json()["job_id"]
    with db.connection() as con:
        version = con.execute("SELECT version FROM jobs WHERE id=?", (job,)).fetchone()[0]
        owner = con.execute("SELECT owner FROM jobs WHERE id=?", (job,)).fetchone()[0]
        con.execute("INSERT INTO jobs(id,owner,version,kind,config,state,stage,created) VALUES('later',?,?,'grammar','{}','queued','',9e9)", (owner, version))
        first = con.execute(f"SELECT id FROM jobs WHERE state='queued' ORDER BY {db.QUEUE_PRIORITY},created LIMIT 1").fetchone()[0]
    assert first == "later"
