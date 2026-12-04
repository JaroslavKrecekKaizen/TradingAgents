"""yfinance-based news data fetching functions."""

import contextlib
from datetime import datetime, timedelta, timezone
from itertools import zip_longest

import yfinance as yf
from dateutil.relativedelta import relativedelta

from .config import get_config
from .rss_news import RssFetchError, fetch_rss_articles, yahoo_headline_url
from .stockstats_utils import yf_retry
from .symbol_utils import normalize_symbol


def _as_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware; a naive value is assumed to be UTC.

    Window bounds arrive naive (parsed from ``yyyy-mm-dd``) while article
    timestamps may be offset-aware, so every operand is normalized before
    comparison. Without this the filter depends on the host timezone (#1126).
    """
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _extract_article_data(article: dict) -> dict:
    """Extract article data from yfinance news format (handles nested 'content' structure)."""
    # Handle nested content structure
    if "content" in article:
        content = article["content"]
        title = content.get("title", "No title")
        summary = content.get("summary", "")
        provider = content.get("provider", {})
        publisher = provider.get("displayName", "Unknown")

        # Get URL from canonicalUrl or clickThroughUrl
        url_obj = content.get("canonicalUrl") or content.get("clickThroughUrl") or {}
        link = url_obj.get("url", "")

        # Get publish date
        pub_date_str = content.get("pubDate", "")
        pub_date = None
        if pub_date_str:
            with contextlib.suppress(ValueError, AttributeError):
                pub_date = datetime.fromisoformat(pub_date_str.replace("Z", "+00:00"))

        return {
            "title": title,
            "summary": summary,
            "publisher": publisher,
            "link": link,
            "pub_date": pub_date,
        }
    else:
        # Fallback for flat structure. Parse the epoch publish time so flat
        # articles are date-filterable too (otherwise they bypass the
        # historical window and leak future news, #992/#1007).
        pub_date = None
        ts = article.get("providerPublishTime")
        if ts:
            # Epoch seconds are UTC; parse them as UTC-aware so filtering does
            # not shift with the host timezone (#1126).
            with contextlib.suppress(ValueError, OSError, TypeError):
                pub_date = datetime.fromtimestamp(ts, tz=timezone.utc)
        return {
            "title": article.get("title", "No title"),
            "summary": article.get("summary", ""),
            "publisher": article.get("publisher", "Unknown"),
            "link": article.get("link", ""),
            "pub_date": pub_date,
        }


def _in_news_window(pub_date, start_dt, end_dt) -> bool:
    """Whether an article belongs in the half-open window ``[start, end + 1 day)``.

    Every operand is normalized to UTC, and the upper bound is exclusive so an
    article stamped exactly at midnight after ``end_dt`` cannot leak into a
    historical run (#1126). An undated article is kept only when the window
    reaches the present (live run) — in a historical/backtest window it's
    excluded, since we can't prove it isn't future news (#992/#1007).
    """
    end = _as_utc(end_dt)
    if pub_date is not None:
        return _as_utc(start_dt) <= _as_utc(pub_date) < end + timedelta(days=1)
    return end >= datetime.now(timezone.utc) - timedelta(days=1)


def _format_article(data: dict) -> str:
    """One article as a markdown block (title, summary, link)."""
    block = f"### {data['title']} (source: {data['publisher']})\n"
    if data["summary"]:
        block += f"{data['summary']}\n"
    if data["link"]:
        block += f"Link: {data['link']}\n"
    return block + "\n"


def _describe_yfinance_error(exc: Exception) -> str:
    """Error text for a failed yfinance news call.

    yfinance reports Yahoo's retired /xhr/ncp 404 page as "YAHOO! FINANCE IS
    CURRENTLY DOWN!", which is wrong (Yahoo is up, that route is gone) and
    misleads an LLM reading the report, so it is replaced with the real cause.
    """
    text = str(exc)
    if "CURRENTLY DOWN" in text:
        return "ticker news endpoint unavailable (Yahoo retired /xhr/ncp in Oct 2026)"
    return text


def get_news_yfinance(
    ticker: str,
    start_date: str,
    end_date: str,
) -> str:
    """
    Retrieve news for a specific ticker: yfinance first, Yahoo RSS as fallback.

    The RSS feed is used when yfinance raises (its news endpoint was retired in
    Oct 2026, fixed in yfinance 1.8.0) or yields nothing in the window, which
    is the normal case for UCITS ETFs and OEICs. A failed source is reported as
    ``<news unavailable ...>`` so it is never mistaken for article text.

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        start_date: Start date in yyyy-mm-dd format
        end_date: End date in yyyy-mm-dd format

    Returns:
        Formatted string containing news articles
    """
    article_limit = get_config()["news_article_limit"]
    # Query Yahoo with the canonical symbol, like every other yfinance path -
    # a raw broker/forex/crypto alias (XAUUSD, BTCUSD) otherwise silently
    # returns no news. Keep the user's ticker in the report header.
    canonical = normalize_symbol(ticker)
    resolved = "" if canonical == ticker else f" (resolved to {canonical})"
    try:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError as e:
        return f"<news unavailable for {ticker}: bad date ({e})>"

    errors: list[str] = []
    succeeded = False
    in_window: list[dict] = []
    feed_label = ""

    try:
        stock = yf.Ticker(canonical)
        news = yf_retry(lambda: stock.get_news(count=article_limit))
        succeeded = True
        in_window = [
            d for d in (_extract_article_data(a) for a in news or [])
            if _in_news_window(d["pub_date"], start_dt, end_dt)
        ]
    except Exception as e:
        errors.append(f"yfinance: {_describe_yfinance_error(e)}")

    if not in_window:
        try:
            feed = fetch_rss_articles(yahoo_headline_url(canonical))
            succeeded = True
            in_window = [d for d in feed if _in_news_window(d["pub_date"], start_dt, end_dt)]
            feed_label = "Feed: Yahoo Finance RSS (yfinance returned no articles for this window)\n\n"
        except RssFetchError as e:
            errors.append(f"Yahoo RSS: {e}")

    if not succeeded:
        return f"<news unavailable for {ticker}{resolved}: {'; '.join(errors)}>"
    if not in_window:
        empty = f"No news found for {ticker}{resolved} between {start_date} and {end_date}"
        if errors:
            # One source answered (empty) but another failed: the empty result
            # is not proof that no news exists, so say so. The prefix stays
            # "No news found" because callers key off it.
            empty += (
                "\nNote: a news source failed, so this result may be incomplete: "
                + "; ".join(errors)
            )
        return empty

    body = "".join(_format_article(d) for d in in_window[:article_limit])
    return f"## {ticker}{resolved} News, from {start_date} to {end_date}:\n\n{feed_label}{body}"


def get_global_news_yfinance(
    curr_date: str,
    look_back_days: int | None = None,
    limit: int | None = None,
) -> str:
    """
    Retrieve global/macro news from the configured RSS feeds.

    This used ``yf.Search`` keyword queries, which Yahoo matches against
    entities rather than text ("Federal Reserve interest rates" returned
    IBM quantum stories), so it now reads ``global_news_feeds`` (index and
    commodity headline feeds plus BBC Business). Feeds are interleaved
    round-robin so one busy feed cannot fill the limit.

    Args:
        curr_date: Current date in yyyy-mm-dd format
        look_back_days: Number of days to look back. ``None`` falls back to
            ``global_news_lookback_days`` from the active config.
        limit: Maximum number of articles to return. ``None`` falls back to
            ``global_news_article_limit`` from the active config.

    Returns:
        Formatted string containing global news articles
    """
    config = get_config()
    if look_back_days is None:
        look_back_days = config["global_news_lookback_days"]
    if limit is None:
        limit = config["global_news_article_limit"]
    feeds = config["global_news_feeds"]

    curr_dt = datetime.strptime(curr_date, "%Y-%m-%d")
    start_dt = curr_dt - relativedelta(days=look_back_days)
    start_date = start_dt.strftime("%Y-%m-%d")

    per_feed: list[list[dict]] = []
    failures = 0
    for url in feeds:
        try:
            articles = fetch_rss_articles(url)
        except RssFetchError:
            failures += 1
            continue
        # Same look-ahead-safe window filter as ticker news (#1007).
        per_feed.append([d for d in articles if _in_news_window(d["pub_date"], start_dt, curr_dt)])

    if feeds and failures == len(feeds):
        return "<global news unavailable: all news feeds failed>"

    seen_titles: set[str] = set()
    picked: list[dict] = []
    for round_ in zip_longest(*per_feed):
        for data in round_:
            if data is None or data["title"].lower() in seen_titles:
                continue
            seen_titles.add(data["title"].lower())
            picked.append(data)
            if len(picked) >= limit:
                break
        if len(picked) >= limit:
            break

    # Nothing inside the window -> say so rather than return an empty-bodied report (#993).
    if not picked:
        return f"No global news found between {start_date} and {curr_date}"

    body = "".join(_format_article(d) for d in picked)
    return f"## Global Market News, from {start_date} to {curr_date}:\n\n{body}"
