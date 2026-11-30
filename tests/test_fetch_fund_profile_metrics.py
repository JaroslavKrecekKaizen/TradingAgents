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


class TestImplausibleInversions:
    """Raw values that break the yield convention are flagged, not trusted.

    Observed 2026-11-30: VWRP.L and VWRL.L return P/E 0.08489, P/B 1.99822,
    P/S 2.8706 and P/Cashflow 0.3588, a mix of yield-like and multiple-like
    values. Blindly inverting gave P/B 0.50x, P/S 0.35x and P/Cashflow 2.79x
    for an all-world equity fund, which is implausible.
    """

    def test_vwrp_price_to_book_is_flagged_unreliable(self):
        result = format_equity_holdings_metric("Price/Book", 1.99822)
        assert "UNRELIABLE" in result
        assert not result.startswith("Price/Book: 0.50x")
        assert "1.99822" in result

    def test_vwrp_price_to_sales_is_flagged_unreliable(self):
        result = format_equity_holdings_metric("Price/Sales", 2.8706)
        assert "UNRELIABLE" in result

    def test_vwrp_price_to_cashflow_is_flagged_unreliable(self):
        result = format_equity_holdings_metric("Price/Cashflow", 0.3588)
        assert "UNRELIABLE" in result

    def test_vwrp_price_to_earnings_is_still_corrected(self):
        # 1 / 0.08489 = 11.78x is low for this fund but not impossible.
        result = format_equity_holdings_metric("Price/Earnings", 0.08489)
        assert "Price/Earnings: 11.78x" in result
        assert "UNRELIABLE" not in result

    def test_plausible_values_from_other_funds_are_not_flagged(self):
        # VUKG.L, VFEG.L, VJPB.L and VT raw values observed 2026-11-30.
        for metric, raw in [
            ("Price/Book", 0.4404),
            ("Price/Sales", 0.71218),
            ("Price/Cashflow", 0.12311),
            ("Price/Book", 0.56399),
            ("Price/Sales", 0.42365),
            ("Price/Earnings", 0.05169),
        ]:
            assert "UNRELIABLE" not in format_equity_holdings_metric(metric, raw)

    def test_mixed_conventions_warning_is_added_for_flagged_payloads(self):
        from scripts.fetch_fund_profile import mixed_convention_warning

        flagged = ["Price/Earnings: 11.78x", "Price/Book: UNRELIABLE (raw 1.99822)"]
        assert "low confidence" in mixed_convention_warning(flagged)
        assert mixed_convention_warning(["Price/Earnings: 25.16x"]) == ""


class TestUninvertedMetrics:
    """Metrics outside the known-inverted set pass through unchanged."""

    def test_median_market_cap_is_not_inverted(self):
        result = format_equity_holdings_metric("Median Market Cap", 794750.6)
        assert result == "Median Market Cap: 794750.6"

    def test_three_year_earnings_growth_is_not_inverted(self):
        result = format_equity_holdings_metric("3 Year Earnings Growth", 27.67)
        assert result == "3 Year Earnings Growth: 27.67"
