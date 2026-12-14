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


def test_pilot_notice_before_login(client):
    home = Page()
    home.feed(client.get("/").text)
    assert home.links.count("/static/privacy.html") >= 3
    response = client.get("/static/privacy.html")
    assert response.status_code == 200
    assert "Tavily" in response.text
    assert "seven days" in response.text
    assert "unencrypted" in response.text
    notice = Page()
    notice.feed(response.text)
    assert "https://www.tavily.com/privacy" in notice.links
    assert "/" in notice.links
    for url in home.resources + notice.resources:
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
