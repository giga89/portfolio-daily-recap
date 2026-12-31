#!/usr/bin/env python3
"""
Automated replacements for the old manual root-level scripts
(test_all_sessions.py, test_chart.py, test_ai_news.py):
  1. formatter.generate_recap renders every market session offline (mocked AI)
  2. The 'Why Copy' fixed message labels negative deltas as underperformance
  3. generate_performance_chart renders a PNG into a temp dir
"""

import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import ai_news_generator
import formatter

SESSIONS = [
    "European market open",
    "U.S. market open",
    "U.S. market close",
    "Weekly recap (Sat)",
    "Weekly recap (Sun)",
]

ITALIAN_MARKERS = ["Buongiorno", "Buonasera", "Buon fine settimana", "Classifica", "Rendimento", "Segui il mio"]


def _mock_stock_data():
    def row(name, d, w, m, y):
        return {"company_name": name, "daily_change": d, "weekly_change": w,
                "monthly_change": m, "yearly_change": y, "has_traded_today": True}
    return {
        "NVDA": row("NVIDIA", 4.32, 5.21, 15.67, 68.73),
        "LLY": row("Eli Lilly & Co", 2.85, 3.12, 12.34, 55.42),
        "PLTR": row("Palantir Technologies Inc", 1.45, 12.45, 11.89, 115.79),
        "MSFT": row("Microsoft", 1.20, 4.20, 5.42, 22.15),
        "AMZN": row("Amazon", 1.10, 3.85, 6.85, 31.42),
        "GOOG": row("Alphabet", 1.98, 2.15, 4.12, 68.73),
        "AZN.L": row("AstraZeneca", 1.20, 1.85, -2.15, 5.42),
        "ENEL.MI": row("Enel", 0.45, 1.12, 3.12, 14.15),
    }


class TestRecapAllSessions(unittest.TestCase):

    def test_generate_recap_renders_every_session_in_english(self):
        mock_ai = "Markets showed resilience led by $NVDA and $PLTR, while $ENEL.MI stayed steady."
        sheets = {"five_year_return": 156.0, "monthly_performance": 5.12,
                  "yearly_performance": 12.3, "dividend": None}
        bench = {"SPX500": 85.0, "NSDQ100": 110.0, "SWDA.L": 75.0, "EUSTX50": 60.0}
        for session in SESSIONS:
            with self.subTest(session=session), \
                 patch.dict(os.environ, {"MARKET_SESSION": session}), \
                 patch("formatter.ai_news_generator.generate_market_news_recap", return_value="\n" + mock_ai + "\n"), \
                 patch("formatter.ai_news_generator.get_recent_tags", return_value=[]):
                recap = formatter.generate_recap(
                    stock_data=_mock_stock_data(),
                    portfolio_daily=1.15,
                    sheets_data=sheets,
                    benchmark_data=bench,
                    portfolio_weekly=3.25,
                    portfolio_monthly=5.12,
                    ath_distance=-1.23,
                    include_promo=False,
                )
                self.assertTrue(recap.strip(), f"Empty recap for {session}")
                self.assertLessEqual(len(recap), 4000, f"Recap too long for {session}")
                self.assertNotIn("ATH", recap)
                for marker in ITALIAN_MARKERS:
                    self.assertNotIn(marker, recap, f"Italian marker '{marker}' in {session}")
                tags = {t for t in re.findall(r"\$[A-Za-z0-9\-\.]+", recap)}
                self.assertLessEqual(len(tags), 8, f"Too many cashtags in {session}: {tags}")


class TestWhyCopyMessage(unittest.TestCase):

    def test_fixed_message_generated_and_negative_delta_labeled(self):
        self.assertTrue(ai_news_generator.get_why_copy_message().strip())
        msg = ai_news_generator.get_why_copy_message(
            benchmark_performance={"SPX500": 136, "NSDQ100": 230, "CHINA50": -8}
        )
        self.assertTrue(msg.strip())
        # Default five_year_return=168 -> 168 - 230 = -62: a benchmark that beat the portfolio is negative
        nsdq_line = next((l for l in msg.splitlines() if "NSDQ100" in l), "")
        self.assertIn("-62%", nsdq_line)
        spx_line = next((l for l in msg.splitlines() if "SPX500" in l), "")
        self.assertIn("+32%", spx_line)


class TestPerformanceChart(unittest.TestCase):

    def test_generate_performance_chart_writes_png(self):
        import pandas as pd
        from chart_generator import generate_performance_chart

        dates = pd.date_range(start="2020-01-01", end="2024-12-31", freq="ME")
        portfolio = pd.Series([i * 3.0 for i in range(len(dates))], index=dates, name="My Portfolio")
        daily = pd.date_range(start="2020-01-01", end="2024-12-31", freq="D")
        bench = pd.DataFrame({
            "SPX500": pd.Series([(1.10 ** (i / 365.25) - 1) * 100 for i in range(len(daily))], index=daily),
            "NSDQ100": pd.Series([(1.15 ** (i / 365.25) - 1) * 100 for i in range(len(daily))], index=daily),
        })
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "chart.png")
            path = generate_performance_chart(portfolio, bench, out)
            self.assertTrue(path and os.path.exists(path))
            self.assertGreater(os.path.getsize(path), 5000)


if __name__ == "__main__":
    unittest.main()
