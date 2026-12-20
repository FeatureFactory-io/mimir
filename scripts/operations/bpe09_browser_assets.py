"""Cache deployed third-party frontend assets for disconnected CodeBuild browser tests."""

import base64
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

ORIGINS = {"cdn.jsdelivr.net", "unpkg.com"}
CACHE = Path("/opt/mimir-browser-assets.json")


class VendorTags(HTMLParser):
    """Collect literal HTTPS script and stylesheet references from trusted templates."""

    def __init__(self) -> None:
        super().__init__()
        self.urls: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        metadata = dict(attrs)
        url = (
            metadata.get("src")
            if tag == "script"
            else metadata.get("href") if tag == "link" else None
        )
        if (
            url
            and urlsplit(url).scheme == "https"
            and urlsplit(url).hostname in ORIGINS
            and "{" not in url
        ):
            self.urls.add(url)


FONT_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com", "kit.fontawesome.com", "ka-f.fontawesome.com", "ka-p.fontawesome.com"}


def font_page(source: str) -> str:
    """Exercise the actual stylesheet and kit on the same localhost origin used by browser tests."""
    class FontTags(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tags = []

        def handle_starttag(self, tag, attrs):
            fields = dict(attrs)
            if tag == "link" and fields.get("rel") == "stylesheet" and urlsplit(fields.get("href", "")).hostname == "fonts.googleapis.com":
                self.tags.append(self.get_starttag_text())
            if tag == "script" and urlsplit(fields.get("src", "")).hostname == "kit.fontawesome.com":
                self.tags.append(self.get_starttag_text() + "</script>")

    tags = FontTags()
    tags.feed(source)
    return ("<!doctype html><head>" + "".join(tags.tags) + "</head><body style='font-family:Montserrat'>"
            "Browser journey <b>Account</b><i class='fa-solid fa-envelope'></i>"
            "<i class='fa-solid fa-user'></i><i class='fa-solid fa-star'></i></body>")


def capture_fonts(templates: Path) -> dict:
    """Retain provider responses observed by Chromium during a normal local test-page load."""
    from playwright.sync_api import sync_playwright, Error
    markup = font_page((templates / "base.html").read_text()).encode()

    class Probe(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(markup)

        def log_message(self, *args):
            pass

    captured = {}
    with ThreadingHTTPServer(("127.0.0.1", 0), Probe) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page()
                responses = []
                page.on("response", lambda response: responses.append(response))
                page.goto(f"http://localhost:{http.server_port}/", wait_until="networkidle", timeout=60000)
                page.evaluate("document.fonts.ready.then(() => true)")
                for response in responses:
                    if urlsplit(response.url).hostname not in FONT_HOSTS or response.status != 200:
                        continue
                    headers = response.headers
                    if headers.get("access-control-allow-origin", "*") != "*" or "no-store" in headers.get("cache-control",""):
                        continue
                    try:
                        body = response.body()
                    except Error:
                        continue
                    if len(body) > 8000000:
                        raise ValueError("Oversized font dependency")
                    captured[response.url] = dict(status=response.status, body=base64.b64encode(body).decode(),
                        content_type=headers.get("content-type","application/octet-stream"),
                        cors=headers.get("access-control-allow-origin"))
                browser.close()
        finally:
            http.shutdown()
            thread.join()
    return captured


def capture(templates: Path, output: Path) -> None:
    """Save real provider bytes and HTTP status, including broken vendor references."""
    assets = {}
    for path in templates.rglob("*.html"):
        tags = VendorTags()
        tags.feed(path.read_text())
        for url in sorted(tags.urls - assets.keys()):
            try:
                response = urlopen(url, timeout=25)
            except HTTPError as error:
                response = error
            with response:
                if urlsplit(response.url).hostname not in ORIGINS:
                    raise ValueError("Unexpected vendor asset redirect")
                body = response.read(8_000_001)
                if len(body) > 8_000_000:
                    raise ValueError("Unexpectedly large vendor asset")
                assets[url] = {
                    "body": base64.b64encode(body).decode(),
                    "status": response.status,
                    "content_type": response.headers.get_content_type(),
                    "cors": response.headers.get("Access-Control-Allow-Origin"),
                }
    assets.update(capture_fonts(templates))
    output.write_text(json.dumps(assets))
    print("Cached", len(assets), "published vendor asset responses", flush=True)


if __name__ == "__main__":
    capture(Path("/tmp/vendor-templates"), CACHE)
