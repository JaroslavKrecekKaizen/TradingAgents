"""Yahoo's /xhr/ncp news endpoint was retired in Oct 2026 (yfinance#3004).

These tests pin the replacement behaviour: ticker news falls back to Yahoo's
RSS headline feed, macro news comes from RSS feeds instead of yf.Search (whose
keyword matching returned off-topic stories), and a failed source is marked as
failed instead of being handed to the LLM as article text.
"""
from datetime import datetime, timezone

import pytest

import tradingagents.dataflows.fund_holdings as fund_holdings
import tradingagents.dataflows.rss_news as rss
import tradingagents.dataflows.yfinance_news as ynews
from tradingagents.dataflows.rss_news import RssFetchError

SAMPLE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Yahoo! Finance: AZN.L News</title>
<item>
  <title>AstraZeneca tops JPMorgan's pharma picks</title>
  <description>The UK pharmaceutical giant is a preferred pick.</description>
  <link>https://www.proactiveinvestors.com/companies/news/1102900/astra</link>
  <pubDate>Thu, 03 Dec 2026 12:00:00 +0000</pubDate>
</item>
<item>
  <title>BC-Gold-Silver</title>
  <description></description>
  <link>https://finance.yahoo.com/news/bc-gold.html</link>
  <pubDate>Thu, 03 Dec 2026 11:00:00 +0000</pubDate>
</item>
<item>
  <title></title>
  <link>https://example.com/empty</link>
</item>
<item>
  <title>Undated item</title>
  <link>https://uk.finance.yahoo.com/news/undated.html</link>
</item>
</channel></rss>"""


def _article(title, date, publisher="Wire", link="https://x/y"):
    return {
        "title": title,
        "summary": "",
        "publisher": publisher,
        "link": link,
        "pub_date": datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc),
    }


class _FakeTicker:
    """yfinance Ticker stand-in; ``behaviour`` is a list, an exception, or callable."""

    behaviour: object = []

    def __init__(self, symbol):
        self.symbol = symbol

    def get_news(self, count):
        if isinstance(self.behaviour, Exception):
            raise self.behaviour
        return self.behaviour


@pytest.fixture
def patch_yf(monkeypatch):
    monkeypatch.setattr(ynews.yf, "Ticker", _FakeTicker)
    monkeypatch.setattr(ynews, "yf_retry", lambda fn: fn())

    def _set(behaviour):
        _FakeTicker.behaviour = behaviour

    return _set


@pytest.fixture
def patch_rss(monkeypatch):
    calls = []

    def _set(result):
        def fake(url, timeout=10.0):
            calls.append(url)
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(ynews, "fetch_rss_articles", fake)
        return calls

    return _set


# --- parser -----------------------------------------------------------------


@pytest.mark.unit
def test_parse_rss_extracts_fields_and_skips_junk():
    articles = rss.parse_rss_articles(SAMPLE_RSS)
    titles = [a["title"] for a in articles]
    assert titles == ["AstraZeneca tops JPMorgan's pharma picks", "Undated item"]
    first = articles[0]
    assert first["summary"] == "The UK pharmaceutical giant is a preferred pick."
    assert first["publisher"] == "proactiveinvestors.com"
    assert first["pub_date"] == datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    assert articles[1]["pub_date"] is None


@pytest.mark.unit
def test_parse_rss_rejects_non_xml():
    with pytest.raises(RssFetchError):
        rss.parse_rss_articles(b"<!DOCTYPE html><html>Will be right back</html>")


@pytest.mark.unit
def test_yahoo_headline_url_encodes_symbol():
    url = rss.yahoo_headline_url("^FTSE")
    assert "s=%5EFTSE" in url
    assert url.startswith("https://feeds.finance.yahoo.com/rss/2.0/headline")


# --- ticker news fallback ---------------------------------------------------


@pytest.mark.unit
def test_falls_back_to_rss_when_yfinance_raises(patch_yf, patch_rss):
    patch_yf(RuntimeError("*** YAHOO! FINANCE IS CURRENTLY DOWN! ***"))
    patch_rss([_article("RSS HEADLINE", "2026-12-02")])
    out = ynews.get_news_yfinance("AZN.L", "2026-11-26", "2026-12-03")
    assert "RSS HEADLINE" in out
    assert out.startswith("## AZN.L News")
    assert "CURRENTLY DOWN" not in out


@pytest.mark.unit
def test_falls_back_to_rss_when_yfinance_empty(patch_yf, patch_rss):
    patch_yf([])  # e.g. UCITS ETFs, which Yahoo has no news list for
    patch_rss([_article("ETF HEADLINE", "2026-12-01")])
    out = ynews.get_news_yfinance("VUKG.L", "2026-11-26", "2026-12-03")
    assert "ETF HEADLINE" in out


@pytest.mark.unit
def test_rss_not_called_when_yfinance_has_articles(patch_yf, patch_rss):
    patch_yf([{"title": "YF HEADLINE", "publisher": "P", "link": "l",
               "providerPublishTime": 1796212800}])  # 2026-12-02T12:00Z
    calls = patch_rss([_article("RSS HEADLINE", "2026-12-02")])
    out = ynews.get_news_yfinance("AAPL", "2026-11-26", "2026-12-03")
    assert "YF HEADLINE" in out
    assert calls == []


@pytest.mark.unit
def test_rss_fallback_respects_historical_window(patch_yf, patch_rss):
    # A backtest must not see today's feed: look-ahead protection applies to RSS too.
    patch_yf([])
    patch_rss([_article("FUTURE", "2026-12-02")])
    out = ynews.get_news_yfinance("AAPL", "2025-05-01", "2025-05-09")
    assert "FUTURE" not in out
    assert out.startswith("No news found for AAPL")


@pytest.mark.unit
def test_no_news_anywhere_says_no_news(patch_yf, patch_rss):
    patch_yf([])
    patch_rss([])
    out = ynews.get_news_yfinance("VWRP.L", "2026-11-26", "2026-12-03")
    assert out.startswith("No news found for VWRP.L")


@pytest.mark.unit
def test_both_sources_failing_is_marked_unavailable(patch_yf, patch_rss):
    patch_yf(RuntimeError("*** YAHOO! FINANCE IS CURRENTLY DOWN! ***"))
    patch_rss(RssFetchError("HTTP 503"))
    out = ynews.get_news_yfinance("AAPL", "2026-11-26", "2026-12-03")
    assert out.startswith("<news unavailable for AAPL")
    assert "CURRENTLY DOWN" not in out  # the misleading yfinance wording is not forwarded
    assert "HTTP 503" in out


@pytest.mark.unit
def test_empty_result_flags_rss_failure_after_yfinance_empty(patch_yf, patch_rss):
    """yfinance answered with nothing and the RSS fallback then failed: the
    empty result must not read as a verified absence of news."""
    patch_yf([])
    patch_rss(RssFetchError("HTTP 503"))
    out = ynews.get_news_yfinance("VWRP.L", "2026-11-26", "2026-12-03")
    assert out.startswith("No news found for VWRP.L")  # holdings code keys off the prefix
    assert "Yahoo RSS" in out
    assert "HTTP 503" in out
    assert "incomplete" in out


@pytest.mark.unit
def test_empty_result_flags_yfinance_failure_after_rss_empty(patch_yf, patch_rss):
    patch_yf(RuntimeError("boom"))
    patch_rss([])
    out = ynews.get_news_yfinance("VWRP.L", "2026-11-26", "2026-12-03")
    assert out.startswith("No news found for VWRP.L")
    assert "yfinance: boom" in out
    assert "incomplete" in out


@pytest.mark.unit
def test_clean_empty_result_has_no_incomplete_note(patch_yf, patch_rss):
    patch_yf([])
    patch_rss([])
    out = ynews.get_news_yfinance("VWRP.L", "2026-11-26", "2026-12-03")
    assert out == "No news found for VWRP.L between 2026-11-26 and 2026-12-03"


# --- global news ------------------------------------------------------------


@pytest.mark.unit
def test_global_news_interleaves_feeds_and_dedupes(monkeypatch):
    feeds = {
        "feed-a": [_article("A1", "2026-12-02"), _article("A2", "2026-12-02"),
                   _article("SHARED", "2026-12-02")],
        "feed-b": [_article("B1", "2026-12-02"), _article("SHARED", "2026-12-02"),
                   _article("B2", "2026-12-02")],
    }
    monkeypatch.setattr(ynews, "fetch_rss_articles", lambda url, timeout=10.0: feeds[url])
    monkeypatch.setattr(ynews, "get_config", lambda: {
        "global_news_feeds": ["feed-a", "feed-b"],
        "global_news_lookback_days": 7,
        "global_news_article_limit": 4,
    })
    out = ynews.get_global_news_yfinance("2026-12-03")
    order = [line[4:].split(" (source")[0] for line in out.splitlines() if line.startswith("### ")]
    assert order == ["A1", "B1", "A2", "SHARED"]  # round-robin, one SHARED only


@pytest.mark.unit
def test_global_news_one_feed_down_still_returns_others(monkeypatch):
    def fake(url, timeout=10.0):
        if url == "bad":
            raise RssFetchError("HTTP 403")
        return [_article("GOOD", "2026-12-02")]

    monkeypatch.setattr(ynews, "fetch_rss_articles", fake)
    monkeypatch.setattr(ynews, "get_config", lambda: {
        "global_news_feeds": ["bad", "good"],
        "global_news_lookback_days": 7,
        "global_news_article_limit": 10,
    })
    out = ynews.get_global_news_yfinance("2026-12-03")
    assert "GOOD" in out


@pytest.mark.unit
def test_global_news_all_feeds_down_is_marked_unavailable(patch_rss):
    patch_rss(RssFetchError("HTTP 503"))
    out = ynews.get_global_news_yfinance("2026-12-03")
    assert out.startswith("<global news unavailable")


@pytest.mark.unit
def test_holdings_news_does_not_count_unavailable_as_articles(monkeypatch):
    monkeypatch.setattr(fund_holdings, "_get_top_holdings", lambda t, limit=5: [
        {"symbol": "HSBA.L", "name": "HSBC", "weight": 9.6},
        {"symbol": "AZN.L", "name": "AstraZeneca", "weight": 8.3},
    ])
    monkeypatch.setattr(fund_holdings, "get_news_yfinance",
                        lambda sym, s, e: f"<news unavailable for {sym}: HTTP 503>")
    out = fund_holdings.fetch_holdings_news("VUKG.L", "2026-11-26", "2026-12-03")
    assert "no news articles found for any" in out


@pytest.mark.unit
def test_holdings_news_counts_real_articles(monkeypatch):
    monkeypatch.setattr(fund_holdings, "_get_top_holdings", lambda t, limit=5: [
        {"symbol": "HSBA.L", "name": "HSBC", "weight": 9.6},
    ])
    monkeypatch.setattr(fund_holdings, "get_news_yfinance",
                        lambda sym, s, e: f"## {sym} News, from {s} to {e}:\n\n### Headline\n")
    out = fund_holdings.fetch_holdings_news("VUKG.L", "2026-11-26", "2026-12-03")
    assert "no news articles found for any" not in out


def _report(sym, *titles):
    body = "".join(
        ynews._format_article(
            {"title": t, "summary": "", "publisher": "Wire", "link": "", "pub_date": None}
        )
        for t in titles
    )
    return f"## {sym} News, from 2026-11-26 to 2026-12-03:\n\n{body}"


def _patch_holdings(monkeypatch, reports):
    monkeypatch.setattr(fund_holdings, "_get_top_holdings", lambda t, limit=5: [
        {"symbol": sym, "name": sym.title(), "weight": w} for sym, w in
        (("AAPL", 4.8), ("NVDA", 4.6), ("MSFT", 3.7))[: len(reports)]
    ])
    monkeypatch.setattr(fund_holdings, "get_news_yfinance",
                        lambda sym, s, e: reports[sym])


@pytest.mark.unit
def test_holdings_news_lists_a_shared_headline_once(monkeypatch):
    _patch_holdings(monkeypatch, {
        "AAPL": _report("AAPL", "Shared story", "Apple only"),
        "NVDA": _report("NVDA", "Shared story", "Nvidia only"),
        "MSFT": _report("MSFT", "SHARED STORY", "Microsoft only"),
    })
    out = fund_holdings.fetch_holdings_news("VWRP.L", "2026-11-26", "2026-12-03")
    assert out.lower().count("### shared story") == 1
    for title in ("Apple only", "Nvidia only", "Microsoft only"):
        assert f"### {title}" in out
    # The first (heaviest) holding keeps it and records the others it matched.
    assert "Also in news for: NVDA, MSFT" in out
    assert out.index("### Shared story") < out.index("--- NVDA")


@pytest.mark.unit
def test_holdings_news_notes_omitted_duplicates(monkeypatch):
    _patch_holdings(monkeypatch, {
        "AAPL": _report("AAPL", "One", "Two"),
        "NVDA": _report("NVDA", "One", "Two"),
    })
    out = fund_holdings.fetch_holdings_news("VWRP.L", "2026-11-26", "2026-12-03")
    nvda_section = out.split("--- NVDA")[1]
    assert "### One" not in nvda_section
    assert "2 headline(s) already listed under earlier holdings" in nvda_section
    assert "no news articles found for any" not in out  # still counted as real news


@pytest.mark.unit
def test_holdings_news_leaves_non_report_text_untouched(monkeypatch):
    _patch_holdings(monkeypatch, {
        "AAPL": "No news found for AAPL between 2026-11-26 and 2026-12-03",
        "NVDA": "<news unavailable for NVDA: HTTP 503>",
    })
    out = fund_holdings.fetch_holdings_news("VWRP.L", "2026-11-26", "2026-12-03")
    assert "No news found for AAPL between" in out
    assert "<news unavailable for NVDA: HTTP 503>" in out
