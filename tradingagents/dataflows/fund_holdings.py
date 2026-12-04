"""Fund holdings enrichment - news and sentiment for top underlying holdings.

Fetches top holdings from yfinance fund data, then gathers yfinance news
and StockTwits sentiment for the underlying stocks. Returns formatted
plaintext blocks ready for prompt injection.

Designed for ETFs and UCITS funds where the fund wrapper itself has no
yfinance news coverage but the underlying large-cap holdings do.
"""

from __future__ import annotations

import logging
import time

import yfinance as yf

from .stockstats_utils import yf_retry
from .stocktwits import fetch_stocktwits_messages
from .yfinance_news import get_news_yfinance

logger = logging.getLogger(__name__)


def _strip_exchange_suffix(symbol: str) -> str:
    """Strip exchange suffix for StockTwits lookups (.L, .AX, .TO, etc.)."""
    if "." in symbol:
        base = symbol.split(".")[0]
        if base:
            return base
    return symbol


def _get_top_holdings(ticker: str, limit: int = 5) -> list[dict]:
    """Fetch top holdings from yfinance fund data.

    Returns a list of dicts with keys: symbol, name, weight.
    Returns empty list if fund data is unavailable.
    """
    try:
        fd = yf_retry(lambda: yf.Ticker(ticker).get_funds_data())
        if fd is None or fd.top_holdings is None or fd.top_holdings.empty:
            return []

        holdings = []
        for sym, row in fd.top_holdings.head(limit).iterrows():
            if not sym or sym == "N/A":
                continue
            holdings.append({
                "symbol": str(sym),
                "name": row.get("Name", sym),
                "weight": round((row.get("Holding Percent", 0) or 0) * 100, 2),
            })
        return holdings
    except Exception as e:
        logger.warning("Failed to fetch holdings for %s: %s", ticker, e)
        return []


def _split_news_report(report: str) -> tuple[str, list[tuple[str, str]]] | None:
    """Split a ticker news report into its header and article blocks.

    A real report is a ``## ...`` header (plus an optional feed label) followed
    by ``### title (source: publisher)`` blocks. Returns ``None`` for anything
    else ("No news found", ``<news unavailable ...>``) so it is passed through
    untouched. Each block is returned with a lower-cased title key.
    """
    if not report.startswith("## "):
        return None
    header: list[str] = []
    blocks: list[list[str]] = []
    for line in report.splitlines(keepends=True):
        if line.startswith("### "):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
        else:
            header.append(line)
    parsed = []
    for lines in blocks:
        title = lines[0][4:].rstrip("\n").rsplit(" (source: ", 1)[0]
        parsed.append((title.strip().lower(), "".join(lines).rstrip("\n")))
    return "".join(header), parsed


def _dedupe_holdings_reports(reports: list[tuple[str, str]]) -> list[str]:
    """Show each headline once across holdings, under the heaviest holding.

    Yahoo tags the same story to several tickers, so the top holdings' feeds
    overlap heavily. ``reports`` is ``[(symbol, news_text)]`` in weight order.
    A repeated headline is dropped from later holdings; the surviving copy
    records which other holdings it also appeared under (a story that hits
    several holdings is itself a signal), and each later section says how many
    headlines were omitted.
    """
    parsed = [(sym, _split_news_report(text)) for sym, text in reports]

    covered_by: dict[str, list[str]] = {}
    for sym, split in parsed:
        if split is None:
            continue
        for key, _ in split[1]:
            syms = covered_by.setdefault(key, [])
            if sym not in syms:
                syms.append(sym)

    shown: set[str] = set()
    out: list[str] = []
    for (sym, text), (_, split) in zip(reports, parsed, strict=True):
        if split is None:
            out.append(text)
            continue
        header, blocks = split
        kept: list[str] = []
        omitted = 0
        for key, block in blocks:
            if key in shown:
                omitted += 1
                continue
            shown.add(key)
            others = covered_by[key][1:]
            if others:
                block += f"\nAlso in news for: {', '.join(others)}"
            kept.append(block + "\n\n")
        section = header + "".join(kept)
        if omitted:
            section += (
                f"Note: {omitted} headline(s) already listed under earlier holdings "
                "omitted here.\n"
            )
        out.append(section)
    return out


def fetch_holdings_news(
    ticker: str,
    start_date: str,
    end_date: str,
    max_holdings: int = 5,
) -> str:
    """Fetch yfinance news for a fund's top holdings.

    Returns a formatted plaintext block with news grouped by holding,
    or a placeholder if no holdings data is available.
    """
    holdings = _get_top_holdings(ticker, limit=max_holdings)
    if not holdings:
        return f"<no holdings data available for {ticker} - cannot fetch holdings news>"

    weight_summary = ", ".join(
        f"{h['symbol']} ({h['weight']}%)" for h in holdings
    )
    blocks = [
        f"Holdings-derived news for {ticker} top {len(holdings)}: {weight_summary}",
        "",
    ]

    total_articles = 0
    fetched: list[tuple[str, str]] = []
    for h in holdings:
        sym = h["symbol"]
        try:
            news = get_news_yfinance(sym, start_date, end_date)
        except Exception as e:
            news = f"<news unavailable for {sym}: {e}>"

        # Only a real report starts with "## "; "No news found" and "<news unavailable" do not.
        if news.startswith("## "):
            total_articles += 1
        fetched.append((sym, news))

    for h, news in zip(holdings, _dedupe_holdings_reports(fetched), strict=True):
        blocks.append(f"--- {h['symbol']} ({h['name']}, {h['weight']}% of fund) ---")
        blocks.append(news)
        blocks.append("")

    if total_articles == 0:
        blocks.append(
            f"Note: no news articles found for any of {ticker}'s top holdings."
        )

    return "\n".join(blocks)


def fetch_holdings_sentiment(
    ticker: str,
    max_holdings: int = 3,
    msgs_per_holding: int = 10,
) -> str:
    """Fetch StockTwits sentiment for a fund's top holdings.

    Returns a formatted plaintext block with sentiment per holding,
    or a placeholder if no holdings data is available.
    """
    holdings = _get_top_holdings(ticker, limit=max_holdings)
    if not holdings:
        return f"<no holdings data available for {ticker} - cannot fetch holdings sentiment>"

    weight_summary = ", ".join(
        f"{h['symbol']} ({h['weight']}%)" for h in holdings
    )
    blocks = [
        f"Holdings-derived sentiment for {ticker} top {len(holdings)}: {weight_summary}",
        "",
    ]

    for i, h in enumerate(holdings):
        sym = h["symbol"]
        st_sym = _strip_exchange_suffix(sym)
        if i > 0:
            time.sleep(0.3)
        try:
            sentiment = fetch_stocktwits_messages(st_sym, limit=msgs_per_holding)
        except Exception as e:
            sentiment = f"<StockTwits unavailable for {st_sym}: {e}>"

        blocks.append(f"--- {sym} ({h['name']}, {h['weight']}% of fund) ---")
        blocks.append(sentiment)
        blocks.append("")

    return "\n".join(blocks)
