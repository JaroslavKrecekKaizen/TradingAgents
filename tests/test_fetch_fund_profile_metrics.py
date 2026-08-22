"""Tests for the Portfolio Metrics ratio-inversion fix in fetch_fund_profile.py.

yfinance's `Ticker.get_funds_data().equity_holdings` labels four rows
"Price/Earnings", "Price/Book", "Price/Sales" and "Price/Cashflow", but the
raw values Yahoo returns for them are inverted yield fields (earnings/price,
book/price, etc.), not the price multiples the labels suggest. Confirmed
against SPY, VOO, VUAG.L, VWRP.L, VUKG.L, VFEG.L, VJPB.L and several OEIC
ISINs on 2026-08-22 - see the INVERTED_RATIO_METRICS comment in
scripts/fetch_fund_profile.py for the full analysis.
"""

import sys

sys.path.insert(0, ".")

from scripts.fetch_fund_profile import format_equity_holdings_metric


class TestInvertedRatioMetrics:
    """Price/Earnings, Price/Book, Price/Sales, Price/Cashflow get inverted."""

    def test_price_to_earnings_is_inverted_to_a_plausible_multiple(self):
        # VUAG.L (Vanguard S&P 500 UCITS ETF) raw yfinance value on 2026-08-22.
        result = format_equity_holdings_metric("Price/Earnings", 0.03974)
        assert "Price/Earnings: 25.16x" in result
        assert "0.03974" in result

    def test_price_to_book_is_inverted(self):
        result = format_equity_holdings_metric("Price/Book", 0.19237)
        assert "Price/Book: 5.20x" in result

    def test_price_to_sales_is_inverted(self):
        result = format_equity_holdings_metric("Price/Sales", 0.27439)
        assert "Price/Sales: 3.64x" in result

    def test_price_to_cashflow_is_inverted(self):
        result = format_equity_holdings_metric("Price/Cashflow", 0.05203)
        assert "Price/Cashflow: 19.22x" in result

    def test_zero_value_reports_na_instead_of_dividing_by_zero(self):
        # Observed for some OEIC funds (e.g. IE00B5339C57) - must not raise.
        result = format_equity_holdings_metric("Price/Cashflow", 0.0)
        assert result == "Price/Cashflow: N/A (yfinance returned 0)"

    def test_non_numeric_value_is_passed_through_with_a_note(self):
        result = format_equity_holdings_metric("Price/Earnings", "N/A")
        assert "Price/Earnings" in result
        assert "could not invert" in result


class TestUninvertedMetrics:
    """Metrics outside the known-inverted set pass through unchanged."""

    def test_median_market_cap_is_not_inverted(self):
        result = format_equity_holdings_metric("Median Market Cap", 794750.6)
        assert result == "Median Market Cap: 794750.6"

    def test_three_year_earnings_growth_is_not_inverted(self):
        result = format_equity_holdings_metric("3 Year Earnings Growth", 27.67)
        assert result == "3 Year Earnings Growth: 27.67"
