"""Public privacy information must be available before creating an account."""
from html.parser import HTMLParser


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.resources = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            assert values["id"] not in self.ids
            self.ids.add(values["id"])
        if tag == "a":
            self.links.append(values.get("href"))
        if "src" in values or tag == "link":
            self.resources.append(values.get("src", values.get("href")))


def read(client, url):
    page = Page()
    page.feed(client.get(url).text)
    return page


def test_pilot_notice_before_login(client):
    home, signin = read(client, "/"), read(client, "/sign-in")
    assert "story" in home.ids and "/sign-in" in home.links
    assert "login-form" in signin.ids
    assert "/static/privacy.html" in home.links and "/static/privacy.html" in signin.links
    response = client.get("/static/privacy.html")
    assert response.status_code == 200
    assert "Tavily" in response.text
    assert "seven days" in response.text
    assert "unencrypted" in response.text
    notice = Page()
    notice.feed(response.text)
    assert "https://www.tavily.com/privacy" in notice.links
    assert "/" in notice.links
    for url in home.resources + signin.resources + notice.resources:
        assert url.startswith("/static/")
        assert client.get(url).status_code == 200


def test_detector_says_results_on_proprietary_models_are_unknown():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "static"
    page = (root / "index.html").read_text(encoding="utf-8")
    script = (root / "app.js").read_text(encoding="utf-8")
    assert page.count("ChatGPT, Claude and Gemini text are unknown") == 1
    assert "ChatGPT, Claude or Gemini" in page
    assert "ChatGPT, Claude and Gemini text are unknown" in script


def test_someone_signed_in_goes_straight_to_the_app(owner):
    app = read(owner, "/")
    assert "workspace" in app.ids and "login-form" not in app.ids
    assert app.links.count("/static/privacy.html") >= 3
    moved = owner.get("/sign-in", follow_redirects=False)
    assert moved.status_code == 303 and moved.headers["location"] == "/"
    owner.post("/api/logout")
    assert "story" in read(owner, "/").ids
    assert "login-form" in read(owner, "/sign-in").ids


def test_public_pages_load_nothing_from_other_sites_and_fit_the_security_rules():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "static"
    for name in ("landing.html", "sign-in.html"):
        page = (root / name).read_text(encoding="utf-8")
        assert not re.search(r"<style|\sstyle=|\son[a-z]+=|<script(?! defer src=)", page), name
    for name in ("landing.html", "sign-in.html", "fonts.css", "landing.css", "sign-in.css", "landing.js", "library-scene.js", "sign-in.js"):
        assert not re.search(r"https?://", (root / name).read_text(encoding="utf-8")), name
    fonts = re.findall(r"url\('/static/([^']+)'\)", (root / "fonts.css").read_text(encoding="utf-8"))
    assert fonts and all((root / font).is_file() for font in fonts)
    # Without the script the form must not put a password in the address bar.
    assert 'method="post"' in (root / "sign-in.html").read_text(encoding="utf-8")


def test_this_version_has_three_tools_and_no_humanizer(owner, monkeypatch):
    import os
    import subprocess
    import sys
    from pathlib import Path
    from writinglab import config
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k != "WRITINGLAB_HUMANIZER"}
    off = subprocess.run([sys.executable, "-c", "from writinglab import config; print(config.HUMANIZER)"], cwd=root, env=env, capture_output=True, text=True)
    assert off.stdout.strip() == "False"
    monkeypatch.setattr(config, "HUMANIZER", False)
    assert owner.get("/api/me").json()["humanizer"] is False
    for url, body in (("/api/revisions", {"version_id": "x", "start": 0, "end": 5}), ("/api/revisions/x/accept", {"reviewed": True})):
        response = owner.post(url, json=body)
        assert response.status_code == 404 and "HUMANIZER_OFF" in response.text
    for name in ("landing.html", "sign-in.html", "privacy.html"):
        assert "humanizer" not in (root / "static" / name).read_text(encoding="utf-8").lower(), name
