#!/usr/bin/env -S .venv/bin/python
"""Fetch fund profile data: overview, top holdings, sector weights, asset allocation.

Usage: python scripts/fetch_fund_profile.py <ticker|ISIN> [<date>]
Example: python scripts/fetch_fund_profile.py IE00B5339C57 2026-06-13

Designed for OEIC/SICAV/mutual funds. Replaces fetch_fundamentals.py for
instruments that lack company financial statements.

Outputs structured text to stdout for consumption by Claude Code skills.
"""

import sys
from datetime import datetime

sys.path.insert(0, ".")

from tradingagents.dataflows.symbol_utils import normalize_symbol, is_isin, NoMarketDataError
from tradingagents.dataflows.stockstats_utils import yf_retry
import yfinance as yf

# yfinance's fund `equity_holdings` data (via Ticker.get_funds_data()) labels
# these four rows "Price/Earnings", "Price/Book", "Price/Sales" and
# "Price/Cashflow", but the raw values Yahoo returns are actually the
# inverted yield fields (earnings/price, book/price, etc.), not the price
# multiples the labels suggest. Confirmed 2026-08-22 against SPY, VOO,
# VUAG.L, VWRP.L, VUKG.L, VFEG.L, VJPB.L and several OEIC ISINs: taking the
# reciprocal of the raw value produces a plausible multiple for every fund
# checked (e.g. VUAG.L Price/Earnings raw 0.03974 -> 25.16x, in line with
# the S&P 500's 2026 P/E), while the raw value itself never is. This is an
# upstream Yahoo Finance data quirk (see yfinance/scrapers/funds.py
# `_parse_top_holdings`, which passes Yahoo's `equityHoldings.priceToEarnings`
# etc. straight through unmodified) - not a bug in this script's field
# selection, and not fixable by reading a different yfinance field.
INVERTED_RATIO_METRICS = {"Price/Earnings", "Price/Book", "Price/Sales", "Price/Cashflow"}

# Not every fund follows the yield convention. On 2026-11-30 VWRP.L and VWRL.L
# returned P/E 0.08489, P/B 1.99822, P/S 2.8706 and P/Cashflow 0.3588 - a mix
# of yield-like and multiple-like values - while VT, IWDA.L, VUKG.L, VFEG.L,
# VJPB.L and others all followed the yield convention. Blindly inverting gave
# P/B 0.50x and P/S 0.35x for an all-world equity fund, which is implausible.
# We cannot tell from the payload which reading is right, so any inverted value
# below these floors is reported as UNRELIABLE instead of a number. The floors
# are deliberately loose: a diversified equity fund trading below book or
# below 1x sales, or at under 3x earnings or cashflow, is far more likely a
# data-convention problem than a real valuation.
MIN_PLAUSIBLE_MULTIPLE = {
    "Price/Earnings": 3.0,
    "Price/Book": 1.0,
    "Price/Sales": 1.0,
    "Price/Cashflow": 3.0,
}

UNRELIABLE_MARKER = "UNRELIABLE"


def format_equity_holdings_metric(metric: str, value: object) -> str:
    """Format one `equity_holdings` row for display, inverting known yield fields.

    See INVERTED_RATIO_METRICS above for why the inversion is needed, and
    MIN_PLAUSIBLE_MULTIPLE for when the result is flagged instead of trusted.
    """
    if metric not in INVERTED_RATIO_METRICS:
        return f"{metric}: {value}"

    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return f"{metric}: {value} (non-numeric, could not invert)"

    if numeric == 0:
        return f"{metric}: N/A (yfinance returned 0)"

    multiple = 1 / numeric
    if multiple < MIN_PLAUSIBLE_MULTIPLE[metric]:
        return (
            f"{metric}: {UNRELIABLE_MARKER} - raw yfinance value {numeric:.5f}. "
            f"Read as a yield it implies {multiple:.2f}x, which is implausible for "
            f"an equity fund; read as a multiple it would be {numeric:.2f}x. The "
            f"convention is unclear for this fund, do not use this ratio"
        )

    return (
        f"{metric}: {multiple:.2f}x "
        f"(corrected from yfinance's inverted raw value {numeric:.5f})"
    )


def mixed_convention_warning(lines: list[str]) -> str:
    """Return a warning when any ratio was flagged, since the rest are suspect too.

    If one of the four ratios breaks the yield convention, Yahoo's payload for
    that fund is internally inconsistent, so the ratios that passed the floor
    checks (for example VWRP.L's P/E) deserve low confidence as well.
    """
    if any(UNRELIABLE_MARKER in line for line in lines):
        return (
            "\nWarning: at least one ratio above breaks yfinance's usual yield "
            "convention, so this fund's portfolio metrics are internally "
            "inconsistent. Treat all four ratios as low confidence."
        )
    return ""


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/fetch_fund_profile.py <ticker|ISIN> [<date>]", file=sys.stderr)
        sys.exit(1)

    raw_symbol = sys.argv[1]
    curr_date = sys.argv[2] if len(sys.argv) > 2 else None

    ticker = normalize_symbol(raw_symbol)

    # Fund overview from .info
    print("=" * 60)
    print(f"FUND OVERVIEW: {raw_symbol} (resolved: {ticker})")
    print("=" * 60)
    try:
        ticker_obj = yf.Ticker(ticker)
        info = yf_retry(lambda: ticker_obj.info)

        if not info:
            raise NoMarketDataError(raw_symbol, ticker, "no fund info returned")

        fields = [
            ("Name", info.get("longName")),
            ("Type", info.get("quoteType")),
            ("Currency", info.get("currency")),
            ("Exchange", info.get("fullExchangeName")),
            ("Morningstar Rating", info.get("morningStarOverallRating")),
            ("Morningstar Risk Rating", info.get("morningStarRiskRating")),
            ("Beta (3Y)", info.get("beta3Year")),
            ("52 Week High", info.get("fiftyTwoWeekHigh")),
            ("52 Week Low", info.get("fiftyTwoWeekLow")),
            ("50 Day Average", info.get("fiftyDayAverage")),
            ("200 Day Average", info.get("twoHundredDayAverage")),
            ("YTD Return", info.get("ytdReturn")),
            ("Trailing 3 Month Returns", info.get("trailingThreeMonthReturns")),
            ("Annual Holdings Turnover", info.get("annualHoldingsTurnover")),
            ("Previous Close", info.get("previousClose")),
            ("Current Price", info.get("regularMarketPrice")),
        ]

        header = f"# Fund Profile for {ticker}\n"
        header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        lines = [f"{label}: {value}" for label, value in fields if value is not None]

        if not lines:
            raise NoMarketDataError(raw_symbol, ticker, "no fund profile fields returned")

        print(header + "\n".join(lines))
    except NoMarketDataError:
        raise
    except Exception as e:
        print(f"Error fetching fund overview: {e}", file=sys.stderr)
        print(f"NO_DATA_AVAILABLE: Could not fetch fund overview for {raw_symbol}")

    # Fund data (holdings, sectors, asset classes)
    try:
        fd = yf_retry(lambda: ticker_obj.get_funds_data())
    except Exception as e:
        print(f"Error fetching fund data: {e}", file=sys.stderr)
        fd = None

    # Top holdings
    print()
    print("=" * 60)
    print(f"TOP HOLDINGS: {ticker}")
    print("=" * 60)
    try:
        if fd is not None and fd.top_holdings is not None and not fd.top_holdings.empty:
            header = f"# Top {len(fd.top_holdings)} Holdings for {ticker}\n"
            header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            lines = []
            for sym, row in fd.top_holdings.iterrows():
                pct = row.get("Holding Percent", 0) * 100
                name = row.get("Name", sym)
                lines.append(f"| {sym} | {name} | {pct:.2f}% |")
            table = "| Ticker | Name | Weight |\n|---|---|---:|\n" + "\n".join(lines)
            print(header + table)
        else:
            print(f"NO_DATA_AVAILABLE: No holdings data for {ticker}")
    except Exception as e:
        print(f"Error fetching holdings: {e}", file=sys.stderr)
        print(f"NO_DATA_AVAILABLE: Could not fetch holdings for {ticker}")

    # Sector weightings
    print()
    print("=" * 60)
    print(f"SECTOR WEIGHTINGS: {ticker}")
    print("=" * 60)
    try:
        if fd is not None and fd.sector_weightings:
            header = f"# Sector Weightings for {ticker}\n"
            header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            lines = []
            for sector, weight in sorted(fd.sector_weightings.items(), key=lambda x: -x[1]):
                if weight > 0:
                    lines.append(f"| {sector.replace('_', ' ').title()} | {weight * 100:.1f}% |")
            if lines:
                table = "| Sector | Weight |\n|---|---:|\n" + "\n".join(lines)
                print(header + table)
            else:
                print(f"NO_DATA_AVAILABLE: No sector weightings for {ticker}")
        else:
            print(f"NO_DATA_AVAILABLE: No sector weightings for {ticker}")
    except Exception as e:
        print(f"Error fetching sector weightings: {e}", file=sys.stderr)
        print(f"NO_DATA_AVAILABLE: Could not fetch sector weightings for {ticker}")

    # Asset allocation
    print()
    print("=" * 60)
    print(f"ASSET ALLOCATION: {ticker}")
    print("=" * 60)
    try:
        if fd is not None and fd.asset_classes:
            header = f"# Asset Allocation for {ticker}\n"
            header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            label_map = {
                "cashPosition": "Cash",
                "stockPosition": "Stocks",
                "bondPosition": "Bonds",
                "preferredPosition": "Preferred",
                "convertiblePosition": "Convertible",
                "otherPosition": "Other",
            }
            lines = []
            for key, label in label_map.items():
                weight = fd.asset_classes.get(key, 0)
                if weight and weight > 0:
                    lines.append(f"| {label} | {weight * 100:.1f}% |")
            if lines:
                table = "| Asset Class | Weight |\n|---|---:|\n" + "\n".join(lines)
                print(header + table)
            else:
                print(f"NO_DATA_AVAILABLE: No asset allocation for {ticker}")
        else:
            print(f"NO_DATA_AVAILABLE: No asset allocation for {ticker}")
    except Exception as e:
        print(f"Error fetching asset allocation: {e}", file=sys.stderr)
        print(f"NO_DATA_AVAILABLE: Could not fetch asset allocation for {ticker}")

    # Equity holdings metrics
    print()
    print("=" * 60)
    print(f"PORTFOLIO METRICS: {ticker}")
    print("=" * 60)
    try:
        if fd is not None and fd.equity_holdings is not None and not fd.equity_holdings.empty:
            header = f"# Portfolio Metrics for {ticker}\n"
            header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            header += (
                "# Note: Price/Earnings, Price/Book, Price/Sales and Price/Cashflow are "
                "corrected below (see INVERTED_RATIO_METRICS in this script) - yfinance "
                "usually returns these as inverted yield fields, not price multiples. "
                "Values that stay implausible after inversion are marked UNRELIABLE.\n\n"
            )
            lines = []
            for metric, row in fd.equity_holdings.iterrows():
                value = row.iloc[0]
                if value is not None and str(value) != "<NA>":
                    lines.append(format_equity_holdings_metric(metric, value))
            if lines:
                print(header + "\n".join(lines) + mixed_convention_warning(lines))
            else:
                print(f"NO_DATA_AVAILABLE: No portfolio metrics for {ticker}")
        else:
            print(f"NO_DATA_AVAILABLE: No portfolio metrics for {ticker}")
    except Exception as e:
        print(f"Error fetching portfolio metrics: {e}", file=sys.stderr)
        print(f"NO_DATA_AVAILABLE: Could not fetch portfolio metrics for {ticker}")

    # Fund description
    print()
    print("=" * 60)
    print(f"FUND DESCRIPTION: {ticker}")
    print("=" * 60)
    try:
        if fd is not None and fd.description:
            print(fd.description)
        elif fd is not None and fd.fund_overview:
            overview = fd.fund_overview
            lines = []
            if overview.get("family"):
                lines.append(f"Fund Family: {overview['family']}")
            if overview.get("categoryName"):
                lines.append(f"Category: {overview['categoryName']}")
            if overview.get("legalType"):
                lines.append(f"Legal Type: {overview['legalType']}")
            if lines:
                print("\n".join(lines))
            else:
                print(f"NO_DATA_AVAILABLE: No fund description for {ticker}")
        else:
            print(f"NO_DATA_AVAILABLE: No fund description for {ticker}")
    except Exception as e:
        print(f"Error fetching fund description: {e}", file=sys.stderr)
        print(f"NO_DATA_AVAILABLE: Could not fetch fund description for {ticker}")


if __name__ == "__main__":
    main()
