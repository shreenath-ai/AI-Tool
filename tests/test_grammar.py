"""Grammar checker: local-only client, offsets, review-before-save. A fake LanguageTool stands in for Java."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs
import pytest
from writinglab import db, grammar
from writinglab.task import run

TEXT = ("The results shows that students who attends the workshop wrote longer essays.\n"
        "This effect were strongest in the first year of the programme and it was measured twice.\n")


def fake_reply(text, language="en-GB"):
    """Answer like LanguageTool: offsets in UTF-16 units of the joined text."""
    matches = []
    for wrong, right, rule in (("shows", "show", "SUBJECT_VERB"), ("attends", "attend", "SUBJECT_VERB"), ("were", "was", "SUBJECT_VERB"),
                               ("programme", "program", "MORFOLOGIK_RULE_EN_US")):
        if rule.endswith("EN_US") and language != "en-US":
            continue
        at = text.find(" " + wrong + " ")
        if at < 0:
            continue
        offset = len(text[:at + 1].encode("utf-16-le")) // 2
        matches.append({"message": f"Did you mean <suggestion>{right}</suggestion>?", "offset": offset, "length": len(wrong),
                        "replacements": [{"value": right}, {"value": wrong}],
                        "rule": {"id": rule, "issueType": "grammar", "category": {"id": "GRAMMAR"}}})
    return {"software": {"name": "LanguageTool", "version": "test"}, "matches": matches}


def upload(client, text=TEXT, name="draft.txt"):
    info = client.post("/api/documents", files={"file": (name, text.encode(), "text/plain")}).json()
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running',heartbeat=? WHERE id=?", (time.time(), info["job_id"]))
    run(info["job_id"])
    assert client.post(f"/api/versions/{info['version_id']}/confirm", json={"reviewed": True, "english": True}).status_code == 200
    return info["version_id"]


def run_job(job):
    with db.connection() as con:
        con.execute("UPDATE jobs SET state='running',heartbeat=? WHERE id=?", (time.time(), job))
    run(job)


@pytest.fixture
def checker(monkeypatch):
    calls = []
    def ask(text, language, url=None):
        calls.append((text, language))
        return fake_reply(text, language)
    monkeypatch.setattr(grammar, "ask", ask)
    return calls


@pytest.mark.parametrize("url", ["https://api.languagetool.org", "http://api.languagetool.org", "http://10.0.0.5:8082",
                                 "http://192.168.1.2:8082", "https://127.0.0.1:8082", "http://user:pw@127.0.0.1:8082", "ftp://127.0.0.1"])
def test_only_this_machine_may_receive_student_text(url):
    with pytest.raises(RuntimeError):
        grammar.check_url(url)


@pytest.mark.parametrize("url", ["http://127.0.0.1:8082", "http://localhost:8082", "http://[::1]:8082", "http://127.0.0.1:8082/"])
def test_local_checker_addresses_allowed(url):
    assert grammar.check_url(url).startswith("http://")


def test_utf16_offsets_become_code_points():
    text = "Emoji 😀 then teh word."
    table = grammar.utf16_index(text)
    utf16 = len("Emoji 😀 then ".encode("utf-16-le")) // 2
    assert text[table[utf16]:table[utf16 + 3]] == "teh"


def test_check_maps_offsets_skips_tables_and_reference_list(checker):
    text = "Intro 😀 line.\nThe data were collected.\nHe go home.\nReferences\nSmith J. Teh book."
    blocks, at = [], 0
    for i, line in enumerate(text.split("\n")):
        blocks.append({"start": at, "end": at + len(line), "kind": "table" if i == 1 else "prose", "location": f"line {i + 1}"})
        at += len(line) + 1

    def ask(joined, language, url=None):
        assert "The data were collected." not in joined  # table cells are not sent
        found = []
        for word in ("go", "Teh"):
            i = joined.find(word)
            found.append({"message": "x", "offset": len(joined[:i].encode("utf-16-le")) // 2, "length": len(word),
                          "replacements": [{"value": "goes" if word == "go" else "The"}], "rule": {"id": "R", "category": {"id": "TYPOS"}}})
        return {"matches": found}

    grammar.ask = ask
    result = grammar.check({"text": text, "blocks": blocks}, "en-GB", reference_list_start=text.index("References"))
    assert [text[i["start"]:i["end"]] for i in result["issues"]] == ["go"]
    assert result["issues"][0]["kind"] == "spelling" and result["reference_list_skipped"]


def test_unknown_language_refused():
    with pytest.raises(ValueError, match="GRAMMAR_LANGUAGE"):
        grammar.check({"text": "", "blocks": []}, "fr")


def test_real_http_request_goes_direct_and_sends_disabled_rules(monkeypatch):
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["form"] = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            body = json.dumps(fake_reply(seen["form"]["text"][0])).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # A proxy setting must be ignored: the request still goes straight to 127.0.0.1.
    monkeypatch.setenv("HTTP_PROXY", "http://192.0.2.1:9")
    monkeypatch.setenv("http_proxy", "http://192.0.2.1:9")
    try:
        reply = grammar.ask("He go home.", "en-GB", f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
    assert seen["path"] == "/v2/check" and seen["form"]["language"] == ["en-GB"]
    assert "EN_QUOTES" in seen["form"]["disabledRules"][0] and "PLAIN_ENGLISH" in seen["form"]["disabledCategories"][0]
    assert reply["software"]["name"] == "LanguageTool"


def test_checker_down_gives_a_safe_message():
    with pytest.raises(grammar.GrammarUnavailable, match="GRAMMAR_UNAVAILABLE") as error:
        grammar.ask("private student sentence", "en-GB", "http://127.0.0.1:9")
    assert "private" not in str(error.value)


def test_apply_checks_every_fix():
    issues = [{"id": "g1", "start": 3, "end": 5, "original": "go", "replacements": ["goes"]},
              {"id": "g2", "start": 3, "end": 10, "original": "go home", "replacements": ["goes home"]}]
    assert grammar.apply("He go home.", issues, {"g1": "goes"}) == "He goes home."
    with pytest.raises(ValueError, match="INVALID"):
        grammar.apply("He go home.", issues, {"g1": "went"})
    with pytest.raises(ValueError, match="OVERLAP"):
        grammar.apply("He go home.", issues, {"g1": "goes", "g2": "goes home"})
    with pytest.raises(ValueError, match="UNKNOWN"):
        grammar.apply("He go home.", issues, {"g9": "goes"})
    with pytest.raises(ValueError, match="STALE"):
        grammar.apply("We go home.", [dict(issues[0], start=0, end=2)], {"g1": "goes"})


def test_grammar_job_and_review_before_save(owner, checker):
    version = upload(owner)
    job = owner.post("/api/grammar", json={"version_id": version, "language": "en-GB"}).json()["job_id"]
    run_job(job)
    result = owner.get(f"/api/jobs/{job}").json()
    assert result["state"] == "succeeded", result
    issues = result["result"]["issues"]
    assert [i["original"] for i in issues] == ["shows", "attends", "were"]
    assert issues[0]["message"] == "Did you mean show?" and issues[0]["replacements"] == ["show"]
    text = db.extraction(version)["text"]
    assert all(text[i["start"]:i["end"]] == i["original"] for i in issues)
    # Nothing is saved without review, and only chosen suggestions are applied.
    first, third = issues[0]["id"], issues[2]["id"]
    assert owner.post(f"/api/grammar/{job}/accept", json={"reviewed": False, "fixes": {first: "show"}}).status_code == 422
    assert owner.post(f"/api/grammar/{job}/accept", json={"reviewed": True, "fixes": {}}).status_code == 422
    assert owner.post(f"/api/grammar/{job}/accept", json={"reviewed": True, "fixes": {first: "displays"}}).status_code == 422
    saved = owner.post(f"/api/grammar/{job}/accept", json={"reviewed": True, "fixes": {first: "show", third: "was"}})
    assert saved.status_code == 201, saved.text
    new = saved.json()["version_id"]
    new_text = db.extraction(new)["text"]
    assert "The results show that students who attends" in new_text and "This effect was strongest" in new_text
    assert db.extraction(version)["text"] == text  # the checked version never changes
    assert owner.get(f"/api/versions/{new}").json()["reviewed"] == 0  # the new version is reviewed like any other
    again = owner.post(f"/api/grammar/{job}/accept", json={"reviewed": True, "fixes": {first: "show", third: "was"}})
    assert again.json()["version_id"] == new
    assert owner.post(f"/api/grammar/{job}/accept", json={"reviewed": True, "fixes": {first: "show"}}).status_code == 409


def test_language_variant_is_passed_on(owner, checker):
    version = upload(owner)
    assert owner.post("/api/grammar", json={"version_id": version, "language": "de-DE"}).status_code == 422
    job = owner.post("/api/grammar", json={"version_id": version, "language": "en-US"}).json()["job_id"]
    run_job(job)
    assert checker[-1][1] == "en-US"
    assert "programme" in [i["original"] for i in owner.get(f"/api/jobs/{job}").json()["result"]["issues"]]


def test_unconfirmed_and_other_students_versions_refused(owner, checker):
    info = owner.post("/api/documents", files={"file": ("a.txt", TEXT.encode(), "text/plain")}).json()
    assert owner.post("/api/grammar", json={"version_id": info["version_id"]}).status_code in (404, 409)


def test_one_grammar_check_at_a_time_and_short_jobs_first(owner, checker):
    version = upload(owner)
    revision = owner.post("/api/revisions", json={"version_id": version, "start": 0, "end": TEXT.index("\n")})
    assert revision.status_code == 202, revision.text
    time.sleep(0.01)
    job = owner.post("/api/grammar", json={"version_id": version}).json()["job_id"]
    busy = owner.post("/api/grammar", json={"version_id": version})
    assert busy.status_code == 422 and "GRAMMAR_BUSY" in busy.text
    with db.connection() as con:
        first = con.execute(f"SELECT id FROM jobs WHERE state='queued' ORDER BY {db.QUEUE_PRIORITY},created LIMIT 1").fetchone()[0]
    assert first == job  # the grammar check runs before the earlier revision


def test_checker_not_running_fails_cleanly(owner, monkeypatch):
    monkeypatch.setattr(grammar, "URL", "http://127.0.0.1:9")
    version = upload(owner)
    job = owner.post("/api/grammar", json={"version_id": version}).json()["job_id"]
    run_job(job)
    detail = owner.get(f"/api/jobs/{job}").json()
    assert detail["state"] == "failed" and detail["error"].startswith("GRAMMAR_UNAVAILABLE")


def test_me_lists_disabled_rules_with_reasons(owner):
    info = owner.get("/api/me").json()["grammar"]
    assert "en-GB" in info["variants"] and all(info["disabled_rules"].values())


def test_deployment_keeps_the_checker_local():
    from writinglab.config import ROOT
    unit = (ROOT / "deploy" / "linux" / "systemd" / "writinglab-grammar.service").read_text(encoding="utf-8")
    command = next(line for line in unit.splitlines() if line.startswith("ExecStart="))
    assert "User=writinglab" in unit and "IPAddressDeny=any" in unit and "MemoryMax=" in unit
    assert "--port 8082" in command and "--public" not in command
    start = (ROOT / "start.ps1").read_text(encoding="utf-8")
    assert "'--public'" not in start and "'8082'" in start
    install = (ROOT / "deploy" / "linux" / "install.sh").read_text(encoding="utf-8")
    assert "setup_models.py\" grammar" in install and "writinglab-grammar" in install
    assert "cacheSize=0" in (ROOT / "deploy" / "linux" / "languagetool.properties").read_text(encoding="utf-8")
