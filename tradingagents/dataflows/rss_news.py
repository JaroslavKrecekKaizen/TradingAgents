"""RSS headline fetching (Yahoo Finance per-symbol feed, BBC and other plain feeds).

Yahoo retired the ``/xhr/ncp`` endpoint behind ``Ticker.get_news()`` in Oct 2026
(yfinance#3004). The RSS headline feed was unaffected and needs no key, so it
backs the ticker-news fallback and the macro news feeds.

Articles are returned in the same shape as ``yfinance_news._extract_article_data``
(title, summary, publisher, link, pub_date) so callers can share the date-window
filter and the output formatter.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

_YAHOO_RSS_URL = (
    "https://feeds.finance.yahoo.com/rss/2.0/headline?s={symbol}&region={region}&lang={lang}"
)
_UA = "Mozilla/5.0 (compatible; tradingagents/0.2)"

# Wire-service slugs such as "BC-Gold-Silver" that Yahoo's feed mixes in; they carry no content.
_WIRE_SLUG = re.compile(r"^[A-Z]{2,}-[A-Za-z0-9-]+$")


class RssFetchError(Exception):
    """A feed could not be fetched or parsed (network error, HTTP error, non-XML body)."""


def yahoo_headline_url(symbol: str, region: str = "GB", lang: str = "en-GB") -> str:
    """URL of Yahoo Finance's RSS headline feed for ``symbol`` (index/futures symbols are encoded)."""
    return _YAHOO_RSS_URL.format(symbol=quote(symbol, safe=""), region=region, lang=lang)


def _parse_pub_date(text: str):
    """RFC 822 date to a UTC-aware datetime, or None if missing or unparseable."""
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _publisher_from_link(link: str) -> str:
    """Publisher label from the article host (RSS items carry no source name)."""
    host = urlparse(link).netloc.lower()
    return host.removeprefix("www.") or "Unknown"


def parse_rss_articles(xml_bytes: bytes) -> list[dict]:
    """Parse an RSS 2.0 document into article dicts, dropping empty and wire-slug titles.

    Raises RssFetchError when the body is not RSS (e.g. an HTML error page).
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise RssFetchError(f"response is not valid XML: {exc}") from exc

    channel = root.find("channel")
    if channel is None:
        raise RssFetchError("response has no RSS channel")

    articles = []
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        if not title or _WIRE_SLUG.match(title):
            continue
        link = (item.findtext("link") or "").strip()
        articles.append({
            "title": title,
            "summary": (item.findtext("description") or "").strip(),
            "publisher": _publisher_from_link(link),
            "link": link,
            "pub_date": _parse_pub_date((item.findtext("pubDate") or "").strip()),
        })
    return articles


def fetch_rss_articles(url: str, timeout: float = 10.0) -> list[dict]:
    """Fetch and parse one feed. Raises RssFetchError on any network, HTTP or parse failure."""
    req = Request(url, headers={"User-Agent": _UA})
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except HTTPError as exc:
        raise RssFetchError(f"HTTP {exc.code} from {urlparse(url).netloc}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RssFetchError(f"{urlparse(url).netloc} unreachable: {exc}") from exc
    return parse_rss_articles(body)
