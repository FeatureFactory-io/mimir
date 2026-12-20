"""Cache deployed third-party frontend assets for disconnected CodeBuild browser tests."""

import base64
from html.parser import HTMLParser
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
                }
    output.write_text(json.dumps(assets))
    print("Cached", len(assets), "published vendor asset responses", flush=True)


if __name__ == "__main__":
    capture(Path("/tmp/vendor-templates"), CACHE)
