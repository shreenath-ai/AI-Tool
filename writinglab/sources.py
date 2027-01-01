"""Bounded direct source fetch with DNS pinning and no proxy/credential forwarding."""
import datetime
import html.parser
import http.client
import ipaddress
import json
import os
import socket
import ssl
from urllib.parse import urlsplit, urljoin
import httpx
from .text import sha, tokens
from .about import ROBOT_CHECK, from_page, safely
from .db import connection

class SourceError(ValueError):
    pass

def validate_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise SourceError("SOURCE_URL: Only public HTTP(S) sources without credentials are supported.")
    if parsed.port not in (None, 80 if parsed.scheme == "http" else 443):
        raise SourceError("SOURCE_PORT: Non-standard ports are blocked.")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SourceError("SOURCE_DNS: Could not resolve source.") from exc
    ips = {a[4][0] for a in addresses}
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast or ipaddress.ip_address(ip).is_reserved for ip in ips):
        raise SourceError("SOURCE_BLOCKED: Private, loopback and special-use networks are blocked.")
    return parsed, sorted(ips)[0]

class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host, timeout=12, context=ssl.create_default_context())
        self.ip = ip
    def connect(self):
        sock = socket.create_connection((self.ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)

class HTMLText(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.pieces = []
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "noscript", "svg"):
            self.skip += 1
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3") and not self.skip:
            self.pieces.append("\n")
    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "noscript", "svg"):
            self.skip = max(0, self.skip - 1)
    def handle_data(self, data):
        if not self.skip:
            self.pieces.append(data)

def fetch(url):
    for _ in range(4):
        parsed, ip = validate_url(url)
        if parsed.scheme == "https":
            con = PinnedHTTPS(parsed.hostname, ip)
        else:
            con = http.client.HTTPConnection(ip, 80, timeout=12)
        try:
            path = (parsed.path or "/") + (("?" + parsed.query) if parsed.query else "")
            con.request("GET", path, headers={"Host": parsed.hostname, "User-Agent": "Submitoo/0.1 (source-verification)", "Accept-Encoding": "identity"})
            response = con.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.getheader("Location", ""))
                continue  # Resolve, validate and pin every redirect separately.
            if response.status != 200:
                raise SourceError(f"SOURCE_HTTP_{response.status}: Source unavailable.")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise SourceError("SOURCE_ENCODING: Compressed responses are unsupported.")
            if int(response.getheader("Content-Length", "0")) > 2 * 1024 * 1024:
                raise SourceError("SOURCE_SIZE: Maximum source is 2 MB.")
            content_type = response.getheader("Content-Type", "").lower()
            if not any(t in content_type for t in ("text/html", "text/plain")):
                raise SourceError("SOURCE_TYPE: Beta fetcher supports HTML and plain text only.")
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise SourceError("SOURCE_SIZE: Source exceeds 2 MB.")
            text = raw.decode("utf-8", errors="replace")
            details = None
            if "html" in content_type:
                details = safely(from_page, text, parsed.hostname)
                if details and ROBOT_CHECK.search(details["title"]):
                    raise SourceError("SOURCE_ROBOT_CHECK: This website does not let us read the page.")
                parser = HTMLText()
                parser.feed(text)
                text = " ".join(parser.pieces)
            if len(tokens(text)) > 30000:
                raise SourceError("SOURCE_WORD_LIMIT: Source exceeds 30,000 words.")
            return {"id": sha(url)[:16], "url": url, "title": parsed.hostname, "text": text, "about": details,
                    "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "verified_fetch": True}
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError("SOURCE_FETCH_FAILED: Could not retrieve source.") from exc
        finally:
            con.close()
    raise SourceError("SOURCE_REDIRECT_LIMIT: Too many redirects.")

def query_candidates(text):
    # Show exact outgoing excerpts for explicit approval; do not silently claim PII removal.
    words = tokens(text)
    if len(words) < 12:
        return []
    queries = []
    for i in range(min(8, max(1, len(words) // 100))):
        pos = int(i * max(0, len(words) - 16) / max(1, min(8, max(1, len(words) // 100)) - 1))
        queries.append(text[words[pos]["start"]:words[min(pos + 15, len(words) - 1)]["end"]])
    return list(dict.fromkeys(queries))

def search(queries):
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        raise SourceError("SEARCH_NOT_CONFIGURED: Add your free search key locally to enable discovery.")
    month = datetime.date.today().strftime("%Y-%m")
    urls, failures = [], []
    for query in queries[:8]:
        with connection() as con:
            con.execute("INSERT OR IGNORE INTO quota(month,reserved) VALUES(?,0)", (month,))
            count = con.execute("SELECT reserved FROM quota WHERE month=?", (month,)).fetchone()[0]
            if count >= 900:
                failures.append("Monthly app search cap reached.")
                break
            con.execute("UPDATE quota SET reserved=reserved+1 WHERE month=?", (month,))
        try:
            with httpx.Client(timeout=20, trust_env=False) as client:
                response = client.post("https://api.tavily.com/search", headers={"Authorization": "Bearer " + key}, json={
                    "query": query, "search_depth": "basic", "max_results": 3,
                    "include_answer": False, "include_raw_content": False})
                response.raise_for_status()
                for r in response.json().get("results", []):
                    if r.get("url") and r["url"] not in urls:
                        urls.append(r["url"])
        except Exception:
            failures.append("Search request failed or quota unavailable; no automatic retry.")
    return urls[:20], failures
