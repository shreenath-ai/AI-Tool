"""Build the public welcome page (submitoo.pages.dev) from the app's landing page.

Cloudflare Pages cannot run the app, so links into it are replaced by "Opening soon".
Usage: python deploy/pages/build.py OUTPUT_FOLDER   (also writes OUTPUT_FOLDER.zip)
"""
import shutil
import sys
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "static"
FILES = ["fonts.css", "landing.css", "landing-hands.js", "library-scene.js", "icon.svg"]

HTML = [
    ('<a href="/sign-in" class="in">Sign in</a>', '<span class="soon">Opening soon</span>'),
    ('<a href="/sign-in" class="go">Start with your draft</a>',
     '<button type="button" class="go" data-go=".3">See how it works</button>'),
    ("Your desk is ready.", "Almost ready."),
    ('<a href="/sign-in" class="go">Start writing</a>', '<span class="soon">Opening soon</span>'),
    ('<a class="quiet-link" href="/sign-in#join">Create a free account</a>', ""),
    ('<a class="privacy" href="/static/privacy.html">Privacy notice</a>', ""),
]
CSS = """
.soon{display:inline-flex;align-items:center;min-height:44px;box-sizing:border-box;padding:0 20px;border-radius:12px;background:rgba(20,8,56,.72);color:#fff;font-weight:600}
"""
HEADERS = """/*
  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'
  Referrer-Policy: no-referrer
  X-Content-Type-Options: nosniff
"""


def swap(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"Expected exactly once in the landing page: {old}")
    return text.replace(old, new)


def main(out):
    if out.exists():
        raise SystemExit(f"{out} already exists; choose a new folder")
    static = out / "static"
    shutil.copytree(STATIC / "fonts", static / "fonts")
    for name in FILES:
        shutil.copy(STATIC / name, static / name)
    html = (STATIC / "landing.html").read_text("utf-8")
    for old, new in HTML:
        html = swap(html, old, new)
    if "/sign-in" in html or "privacy.html" in html:
        raise SystemExit("A link into the app is left")
    (out / "index.html").write_text(html, "utf-8", newline="\n")
    with (static / "landing.css").open("a", encoding="utf-8", newline="\n") as f:
        f.write(CSS)
    js = (STATIC / "landing.js").read_text("utf-8")
    start = js.index("/* Someone already signed in")  # asks the app, which is not there
    (static / "landing.js").write_text(js[:start], "utf-8", newline="\n")
    (out / "_headers").write_text(HEADERS, "utf-8", newline="\n")
    shutil.make_archive(str(out), "zip", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
