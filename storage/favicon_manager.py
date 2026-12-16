"""Download and cache website favicons for URL launchers."""
from __future__ import annotations

import hashlib
import logging
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from PySide6.QtGui import QImage

log = logging.getLogger(__name__)

_MAX_ICON_BYTES = 2 * 1024 * 1024
_MAX_PAGE_BYTES = 1024 * 1024
_REQUEST_TIMEOUT_SECONDS = 3
_ICON_DIR = Path(__file__).parent.parent / "data" / "icons"


class _IconLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "link":
            return

        values = {key.lower(): value or "" for key, value in attrs}
        rel = set(values.get("rel", "").lower().split())
        if not ({"icon", "apple-touch-icon"} & rel):
            return

        size = 180 if "apple-touch-icon" in rel else 0
        for item in values.get("sizes", "").lower().split():
            try:
                width, height = (int(value) for value in item.split("x", 1))
                size = max(size, min(width, height))
            except ValueError:
                continue

        href = values.get("href", "").strip()
        if href:
            self.links.append((size, href))


def _favicon_candidates(target: str) -> list[str]:
    parsed = urlsplit(target)
    fallback = urlunsplit((parsed.scheme, parsed.netloc, "/favicon.ico", "", ""))
    request = Request(target, headers={"User-Agent": "ShortBoy/1.0"})
    links: list[tuple[int, str]] = []

    try:
        with urlopen(request, timeout=_REQUEST_TIMEOUT_SECONDS) as response:
            if response.status == 200:
                page_url = response.geturl()
                page = response.read(_MAX_PAGE_BYTES + 1)
                if len(page) <= _MAX_PAGE_BYTES:
                    parser = _IconLinkParser()
                    charset = response.headers.get_content_charset() or "utf-8"
                    parser.feed(page.decode(charset, errors="replace"))
                    page_host = (urlsplit(page_url).hostname or "").casefold()
                    links = [
                        (size, urljoin(page_url, href))
                        for size, href in parser.links
                        if (urlsplit(urljoin(page_url, href)).hostname or "").casefold()
                        == page_host
                    ]
    except (OSError, URLError, TimeoutError, ValueError) as exc:
        log.info("Could not inspect page icon links at %s: %s", target, exc)

    ordered = [
        url for _, url in sorted(links, key=lambda item: item[0], reverse=True)
    ][:1]
    ordered.append(fallback)
    return list(dict.fromkeys(ordered))


def download_favicon(target: str) -> str | None:
    """Fetch a website's largest declared icon or /favicon.ico and cache it."""
    try:
        parsed = urlsplit(target)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            log.warning("Skipping favicon fetch for invalid URL: %s", target)
            return None
    except ValueError as exc:
        log.warning("Could not parse URL for favicon fetch: %s", exc)
        return None

    image = QImage()
    favicon_url = ""
    for candidate in _favicon_candidates(target):
        request = Request(candidate, headers={"User-Agent": "ShortBoy/1.0"})
        try:
            with urlopen(request, timeout=_REQUEST_TIMEOUT_SECONDS) as response:
                if response.status != 200:
                    continue
                image_data = response.read(_MAX_ICON_BYTES + 1)
        except (OSError, URLError, TimeoutError, ValueError) as exc:
            log.info("Could not fetch website icon from %s: %s", candidate, exc)
            continue

        if len(image_data) > _MAX_ICON_BYTES:
            log.warning("Website icon exceeds the size limit: %s", candidate)
            continue
        image = QImage.fromData(image_data)
        if not image.isNull():
            favicon_url = candidate
            break

    if image.isNull():
        log.warning("Website did not provide a usable icon: %s", target)
        return None

    icon_path = _ICON_DIR / f"{hashlib.sha256(target.encode('utf-8')).hexdigest()}.png"
    try:
        _ICON_DIR.mkdir(parents=True, exist_ok=True)
        if not image.save(str(icon_path), "PNG"):
            log.error("Could not save downloaded favicon to %s", icon_path)
            return None
    except OSError as exc:
        log.error("Could not cache downloaded favicon at %s: %s", icon_path, exc)
        return None

    log.info(
        "Cached website icon from %s at %dx%d",
        favicon_url,
        image.width(),
        image.height(),
    )
    return str(icon_path.resolve())
