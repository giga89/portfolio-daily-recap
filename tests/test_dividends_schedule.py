"""
Tests for Scheduled Dividends Calendar and Dynamic Date Filtering.
Ensures that past dividend dates are never rendered in the Next Scheduled Dividends widget.
"""

import unittest
from datetime import datetime, timezone
import json
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))
import analytics_tracker
import dividend_tracker
import portfolio_manager


class TestDividendsSchedule(unittest.TestCase):
    def test_next_dividends_structure_and_dates(self):
        """Verify that all items in NEXT_DIVIDENDS are well-formed and parseable."""
        self.assertGreater(len(analytics_tracker.NEXT_DIVIDENDS), 0)
        
        for item in analytics_tracker.NEXT_DIVIDENDS:
            self.assertIn("ticker", item)
            self.assertIn("type", item)
            self.assertIn("date", item)
            self.assertIn("pay", item)
            
            # Must parse cleanly with %b %d, %Y
            parsed_date = datetime.strptime(item["date"], "%b %d, %Y").date()
            self.assertIsNotNone(parsed_date)

    def test_no_past_dividends_rendered_in_dashboard(self):
        """Verify that docs/index.html does not contain past dividend distributions."""
        index_path = os.path.join(os.path.dirname(__file__), "..", "docs", "index.html")
        self.assertTrue(os.path.exists(index_path))
        
        with open(index_path, "r", encoding="utf-8") as f:
            content = f.read()
            
        # Extract embedded portfolio-data JSON payload from HTML
        match = re.search(r'<script id="portfolio-data" type="application/json">(.*?)</script>', content, re.S)
        self.assertIsNotNone(match, "portfolio-data JSON must be present in docs/index.html")
        payload = json.loads(match.group(1).replace("<\\/", "</"))
        data = payload["dividends"]["upcoming"]
        today = datetime.now(timezone.utc).date()
        
        for div in data:
            d = datetime.strptime(div["date"], "%b %d, %Y").date()
            self.assertGreaterEqual(
                d,
                today,
                f"Dividend {div['ticker']} on {div['date']} is in the past (< {today}) and must not be rendered!"
            )

    def test_client_side_filter_present(self):
        """Verify that client-side JavaScript implements dynamic date filtering."""
        js_path = os.path.join(os.path.dirname(__file__), "..", "docs", "static", "js", "app.js")
        with open(js_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("activeDivs = (d.upcoming || []).filter", content)

    def test_dashboard_breakdown_includes_ieur_and_all_28_payers(self):
        """Verify docs/index.html includes IEUR and all 28 dividend payers and excludes all 9 non-payers."""
        index_path = os.path.join(os.path.dirname(__file__), "..", "docs", "index.html")
        with open(index_path, "r", encoding="utf-8") as f:
            content = f.read()

        match = re.search(r'<script id="portfolio-data" type="application/json">(.*?)</script>', content, re.S)
        self.assertIsNotNone(match, "portfolio-data JSON must be present in docs/index.html")
        payload = json.loads(match.group(1).replace("<\\/", "</"))
        breakdown = payload["dividends"]["breakdown"]
        rendered_tickers = {row["ticker"] for row in breakdown}

        expected_payers = {
            h["ticker"]
            for h in analytics_tracker.HOLDINGS_DATA
            if portfolio_manager.get_asset_metadata(h["ticker"]).get("is_dividend_paying", False)
        }
        expected_non_payers = {
            h["ticker"]
            for h in analytics_tracker.HOLDINGS_DATA
            if not portfolio_manager.get_asset_metadata(h["ticker"]).get("is_dividend_paying", False)
        }

        self.assertEqual(len(expected_payers), 28)
        self.assertEqual(len(expected_non_payers), 9)
        self.assertIn("IEUR", rendered_tickers)
        self.assertEqual(rendered_tickers, expected_payers)
        self.assertTrue(rendered_tickers.isdisjoint(expected_non_payers))

    def test_dashboard_kpi_panel_is_dynamic_and_current(self):
        """Verify Panel 1 KPI text reflects 28 out of 37 rather than stale 29 out of 41."""
        index_path = os.path.join(os.path.dirname(__file__), "..", "docs", "index.html")
        with open(index_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("29 out of 41", content)
        self.assertIn("28 out of 37", content)

    def test_filter_ttm_dividend_events_drops_boundary_duplicate(self):
        """Verify 3 semiannual payments within 365 days are trimmed to 2 TTM payments."""
        events = [
            {"date": int(datetime(2025, 12, 16, tzinfo=timezone.utc).timestamp()), "amount": 0.849},
            {"date": int(datetime(2026, 6, 15, tzinfo=timezone.utc).timestamp()), "amount": 1.542},
            {"date": int(datetime(2026, 12, 15, tzinfo=timezone.utc).timestamp()), "amount": 0.457},
        ]
        now_ts = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc).timestamp()
        ttm = dividend_tracker._filter_ttm_dividend_events(events, now_ts=now_ts)
        self.assertEqual(len(ttm), 2)
        self.assertAlmostEqual(sum(e["amount"] for e in ttm), 1.999, places=3)

    def test_format_currency_amount_normalizes_gbp_pence(self):
        """Verify GBp/GBX pence amounts are divided by 100 and formatted in GBP pounds."""
        self.assertEqual(analytics_tracker._format_currency_amount(7.55, "GBp"), "£0.08")
        self.assertEqual(analytics_tracker._format_currency_amount(239.0, "GBX"), "£2.39")
        self.assertEqual(analytics_tracker._format_currency_amount(1.999, "USD"), "$2.00")
        self.assertEqual(analytics_tracker._format_currency_amount(1.53, "EUR"), "€1.53")

    def test_build_dynamic_dividend_suite_offline(self):
        """Verify build_dynamic_dividend_suite works offline from cache/metadata with valid dates."""
        holdings = [
            dict(h, weight=analytics_tracker.BASELINE_WEIGHTS.get(h["ticker"], 1.0))
            for h in analytics_tracker.HOLDINGS_DATA
        ]
        suite = analytics_tracker.build_dynamic_dividend_suite(holdings, use_live_fetch=False)
        self.assertEqual(suite["payers_count"], 28)
        self.assertEqual(suite["total_holdings"], 37)
        self.assertTrue(suite["portfolio_yield_str"].endswith("%"))
        self.assertGreater(len(suite["upcoming"]), 0)
        for ev in suite["upcoming"]:
            parsed = datetime.strptime(ev["date"], "%b %d, %Y").date()
            self.assertGreaterEqual(parsed, datetime.now(timezone.utc).date())


if __name__ == "__main__":
    unittest.main()
