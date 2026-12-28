#!/usr/bin/env python3
"""Offline unit tests for src/etoro_gain_guard.py."""

import os
import sys
import unittest
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "src"))

import etoro_gain_guard


class TestEtoroGainGuard(unittest.TestCase):
    def test_dec_2026_real_glitch_detected(self):
        rankings = {
            "Gain": -21.36,
            "PeakToValley": -4.42,
            "ProfitableMonthsPct": 100.0,
        }
        is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
            -21.36,
            period="CurrMonth",
            rankings_data=rankings,
            allow_network=False,
        )
        self.assertTrue(is_bad)
        self.assertIn("PeakToValley", reason)

    def test_curr_year_real_glitch_detected(self):
        rankings = {
            "Gain": -20.96,
            "PeakToValley": -12.43,
        }
        is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
            -20.96,
            period="CurrYear",
            rankings_data=rankings,
            allow_network=False,
        )
        self.assertTrue(is_bad)
        self.assertIn("CurrYear", reason)

    def test_genuine_severe_crash_not_flagged(self):
        rankings = {
            "Gain": -18.05,
            "PeakToValley": -20.50,
            "ProfitableMonthsPct": 0.0,
        }
        is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
            -18.05,
            period="CurrMonth",
            rankings_data=rankings,
            allow_network=False,
        )
        self.assertFalse(is_bad)
        self.assertEqual(reason, "OK")

    def test_normal_positive_and_mild_negative_not_flagged(self):
        rankings = {
            "Gain": 1.41,
            "PeakToValley": -4.42,
            "ProfitableMonthsPct": 100.0,
        }
        bad_pos, _ = etoro_gain_guard.is_etoro_gain_anomalous(
            1.41,
            period="CurrMonth",
            rankings_data=rankings,
            allow_network=False,
        )
        self.assertFalse(bad_pos)

        bad_mild_neg, _ = etoro_gain_guard.is_etoro_gain_anomalous(
            -2.10,
            period="CurrMonth",
            rankings_data={"PeakToValley": -4.42, "ProfitableMonthsPct": 0.0},
            allow_network=False,
        )
        self.assertFalse(bad_mild_neg)

    def test_profitable_months_contradiction_detected(self):
        rankings = {
            "Gain": -3.50,
            "PeakToValley": -5.00,
            "ProfitableMonthsPct": 100.0,
        }
        is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
            -3.50,
            period="CurrMonth",
            rankings_data=rankings,
            allow_network=False,
        )
        self.assertTrue(is_bad)
        self.assertIn("ProfitableMonthsPct", reason)

    def test_jan_2027_rollover_still_detects_glitched_dec_2026(self):
        entries = [
            {"date": "2026-11-01T00:00:00Z", "gain": -3.80},
            {"date": "2026-12-01T00:00:00Z", "gain": -21.36},
            {"date": "2027-01-01T00:00:00Z", "gain": 0.80},
        ]
        rk_cm = {"PeakToValley": -1.50, "ProfitableMonthsPct": 100.0}
        rk_1y = {"PeakToValley": -12.43}
        from unittest.mock import patch

        with patch("etoro_gain_guard.estimate_month_usd_return", return_value=1.68):
            sanitized, was_sanitized, reason = etoro_gain_guard.sanitize_gain_history_entries(
                entries,
                date_key="date",
                rankings_curr_month=rk_cm,
                rankings_one_year=rk_1y,
                allow_network=True,
                now=datetime(2027, 1, 2, tzinfo=timezone.utc),
            )
        self.assertTrue(was_sanitized)
        self.assertIn("2026-12", reason)
        self.assertEqual(sanitized[0]["gain"], -3.80)
        self.assertEqual(sanitized[1]["gain"], 1.68)
        self.assertEqual(sanitized[2]["gain"], 0.80)

    def test_sanitize_monthly_returns_matrix_replaces_dec_and_recomputes_total(self):
        matrix = {
            "2025": {
                "Jan": 3.59, "Feb": -2.47, "Mar": -2.57, "Apr": 3.18,
                "May": 6.99, "Jun": 5.44, "Jul": 3.71, "Aug": 3.83,
                "Sep": 3.39, "Oct": 2.20, "Nov": -2.25, "Dec": 0.91,
                "Total": 28.59,
            },
            "2026": {
                "Jan": 2.47, "Feb": -1.19, "Mar": -3.52, "Apr": 8.99,
                "May": 2.58, "Jun": -4.04, "Jul": 0.95, "Aug": 3.45,
                "Sep": -2.16, "Oct": -2.44, "Nov": -3.80, "Dec": -21.36,
                "Total": -20.96,
            },
        }
        cleaned, was_sanitized, reason = etoro_gain_guard.sanitize_monthly_returns_matrix(
            matrix,
            rankings_curr_month={"PeakToValley": -4.42, "ProfitableMonthsPct": 100.0},
            rankings_curr_year={"PeakToValley": -12.43},
            rankings_one_year={"PeakToValley": -12.43},
            mtd_fallback=1.68,
            allow_network=False,
            now=datetime(2026, 12, 28, tzinfo=timezone.utc),
        )
        self.assertTrue(was_sanitized)
        self.assertIn("2026-12", reason)
        self.assertEqual(cleaned["2025"], matrix["2025"])
        self.assertEqual(cleaned["2026"]["Nov"], -3.80)
        self.assertEqual(cleaned["2026"]["Dec"], 1.68)
        self.assertAlmostEqual(cleaned["2026"]["Total"], 2.19, places=2)
        # Ensure caller's input matrix was not mutated
        self.assertEqual(matrix["2026"]["Dec"], -21.36)

    def test_is_perf_jump_anomalous(self):
        bad, reason = etoro_gain_guard.is_perf_jump_anomalous(
            113.85,
            175.76,
            daily_change_pct=0.02,
            days_gap=1,
        )
        self.assertTrue(bad)
        self.assertIn("daily change", reason)

        ok, reason_ok = etoro_gain_guard.is_perf_jump_anomalous(
            171.00,
            175.76,
            daily_change_pct=-1.70,
            days_gap=1,
        )
        self.assertFalse(ok)
        self.assertEqual(reason_ok, "OK")

    def test_guard_profile_win_rate(self):
        cached = {"win_rate_1y": 61.6, "win_rate_2y": 64.6, "trades_1y": 250}
        glitched_fresh = {"win_rate_1y": 25.2, "win_rate_2y": 37.2, "trades_1y": 250}
        guarded = etoro_gain_guard.guard_profile_win_rate(glitched_fresh, cached)
        self.assertEqual(guarded["win_rate_1y"], 61.6)
        self.assertEqual(guarded["win_rate_2y"], 64.6)

        normal_fresh = {"win_rate_1y": 58.0, "win_rate_2y": 62.0, "trades_1y": 320}
        not_guarded = etoro_gain_guard.guard_profile_win_rate(normal_fresh, cached)
        self.assertEqual(not_guarded["win_rate_1y"], 58.0)
        self.assertEqual(not_guarded["win_rate_2y"], 62.0)


if __name__ == "__main__":
    unittest.main()
