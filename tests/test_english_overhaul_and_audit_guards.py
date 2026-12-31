#!/usr/bin/env python3
"""
Regression test suite for the English-only overhaul & 30-day live post audit fixes:
  1. ATH distance removed from formatter.generate_recap
  2. Daily promo guard allows promo block at most once per UTC day per platform
     (and skips intraday EU/US opens)
  3. English-only defaults on eToro client/sender & English headers/footers
  4. CTAs removed from etoro_sender, ai_news_generator, dividend_tracker,
     poll_generator, market_calendar, stock_news_commenter, copy_trading_card
  5. Cashtag sanitizer stops adding bogus spaces before punctuation and normalizes
     European trailing dollar signs (66.000$ -> $66,000, 278,61$ -> $278.61)
  6. yfinance crypto volume fix (never multiplies USD volume by spot price)
  7. Dividend footer deduplicated and capped at 4 unique cashtags (no bare tickers)
  8. post_verifier catches all 30-day audit bugs (trailing $, >$500B crypto vol,
     evening 'Good morning', yield mismatch, duplicate/bare 📌 tickers, stale year,
     English accumulating-ETF dividend claims & English direction contradictions)
"""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import ai_news_generator
import crypto_fetcher
import daily_promo_guard
import dividend_tracker
import etoro_client
import etoro_sender
import formatter
import market_calendar
import poll_generator
import post_verifier
import stock_news_commenter


class TestAthAndPromoGuard(unittest.TestCase):

    def test_formatter_omits_ath_distance_and_uses_english(self):
        stock_data = {
            "NVDA": {
                "company_name": "NVIDIA",
                "daily_change": 2.1,
                "weekly_change": 4.0,
                "monthly_change": 6.5,
                "yearly_change": 42.0,
                "has_traded_today": True,
            }
        }
        sheets_data = {"five_year_return": 170.0}
        with patch.dict(os.environ, {"MARKET_SESSION": "U.S. market close"}), \
             patch("formatter.ai_news_generator.generate_market_news_recap", return_value="Short recap body.\n"), \
             patch("formatter.ai_news_generator.get_recent_tags", return_value=[]):
            out = formatter.generate_recap(
                stock_data,
                0.8,
                sheets_data,
                benchmark_data={"SPX500": 120.0},
                ath_distance=-21.67,
                include_promo=False,
            )
        self.assertNotIn("ATH", out)
        self.assertNotIn("-21.67%", out)
        self.assertNotIn("Massimo Storico", out)
        self.assertIn("U.S. MARKET CLOSE", out)
        self.assertIn("TOP 5 TODAY IN PORTFOLIO", out)
        self.assertNotIn("WHY COPY THIS PORTFOLIO", out)

    def test_daily_promo_guard_once_per_day_and_skips_opens(self):
        with tempfile.TemporaryDirectory() as td:
            state_file = os.path.join(td, "promo.json")
            with patch.object(daily_promo_guard, "LOCAL_STATE_PATH", state_file), \
                 patch("gist_storage.load_data", side_effect=RuntimeError("offline")), \
                 patch("gist_storage.save_data", side_effect=RuntimeError("offline")):
                # Opens are skipped
                self.assertFalse(daily_promo_guard.claim_daily_promo_slot("etoro", "recap", "European market open", date_str="2026-12-25", dry_run=False))
                self.assertFalse(daily_promo_guard.claim_daily_promo_slot("etoro", "recap", "U.S. market open", date_str="2026-12-25", dry_run=False))
                # First flagship post claims today's slot
                self.assertTrue(daily_promo_guard.claim_daily_promo_slot("etoro", "recap", "U.S. market close", date_str="2026-12-25", dry_run=False))
                # Second post same day is denied
                self.assertFalse(daily_promo_guard.claim_daily_promo_slot("etoro", "dividend", "Dividend Announcement", date_str="2026-12-25", dry_run=False))
                # Different platform has its own daily slot
                self.assertTrue(daily_promo_guard.claim_daily_promo_slot("telegram", "recap", "U.S. market close", date_str="2026-12-25", dry_run=False))
                # Next UTC date resets cleanly
                self.assertTrue(daily_promo_guard.claim_daily_promo_slot("etoro", "recap", "U.S. market close", date_str="2026-12-26", dry_run=False))

    def test_daily_promo_guard_dry_run_does_not_persist(self):
        with tempfile.TemporaryDirectory() as td:
            state_file = os.path.join(td, "promo.json")
            with patch.object(daily_promo_guard, "LOCAL_STATE_PATH", state_file), \
                 patch("gist_storage.load_data", side_effect=RuntimeError("offline")):
                self.assertTrue(daily_promo_guard.claim_daily_promo_slot("etoro", "recap", "U.S. market close", date_str="2026-12-25", dry_run=True))
                self.assertFalse(os.path.exists(state_file))


class TestEnglishDefaultsAndNoCta(unittest.TestCase):

    def test_etoro_defaults_to_english(self):
        import inspect
        self.assertEqual(inspect.signature(etoro_client.create_post).parameters["language"].default, "en")
        self.assertEqual(inspect.signature(etoro_client.add_post_comment).parameters["language"].default, "en")
        self.assertEqual(inspect.signature(etoro_client.create_poll_post).parameters["language"].default, "en")
        self.assertEqual(inspect.signature(etoro_client.reply_to_comment).parameters["language"].default, "en")
        self.assertEqual(inspect.signature(etoro_sender.send_etoro_post).parameters["language"].default, "en")

    def test_closing_question_instruction_disables_cta(self):
        instr = ai_news_generator._get_closing_question_instruction("U.S. MARKET CLOSE")
        self.assertIn("NO CALL-TO-ACTION", instr)

    def test_holiday_post_english_max_4_tags_no_cta(self):
        xmas = datetime(2026, 12, 25, tzinfo=timezone.utc).date()
        for mkt in ("US", "EU"):
            msg = market_calendar.generate_holiday_post_text("Christmas Day", market=mkt, d=xmas)
            self.assertNotIn("Buona festa", msg)
            self.assertNotIn("👇", msg)
            self.assertNotIn("continue trading normally", msg)
            self.assertIn("also closed today", msg)
            ok, issues, _ = post_verifier.verify_post_deterministic(msg, current_date=xmas)
            self.assertTrue(ok, f"Holiday {mkt} post failed verifier: {issues}")
            self.assertEqual(len(post_verifier.extract_cashtags(msg)), 4)

    def test_verifier_blocks_claiming_other_market_open_on_dual_holiday(self):
        xmas = datetime(2026, 12, 25, tzinfo=timezone.utc).date()
        bad_us = (
            "WALL STREET CLOSED: CHRISTMAS DAY\n"
            "European markets (SX7PEX.DE, ENI.MI, PRY.MI) and crypto continue trading normally."
        )
        ok, issues, _ = post_verifier.verify_post_deterministic(bad_us, current_date=xmas)
        self.assertFalse(ok)
        self.assertTrue(any("mercati europei" in i for i in issues), issues)

        bad_eu = (
            "EUROPEAN MARKETS CLOSED: CHRISTMAS DAY\n"
            "U.S. equity markets (NYSE and NASDAQ) and crypto continue trading normally."
        )
        ok2, issues2, _ = post_verifier.verify_post_deterministic(bad_eu, current_date=xmas)
        self.assertFalse(ok2)
        self.assertTrue(any("mercati USA" in i for i in issues2), issues2)

    def test_verifier_allows_portfolio_average_yield_alongside_stock_yield(self):
        text = (
            "💰 UPCOMING DIVIDEND: $ABT (~2.3% YIELD) 🏥\n\n"
            "↳ Portfolio-wide annual dividend estimate: ~$300/year (~3.0% average yield)\n\n"
            "📌 $ABT $SX7PEX.DE $ENI.MI $ENEL.MI"
        )
        ok, issues, _ = post_verifier.verify_post_deterministic(text, primary_ticker="ABT.US")
        self.assertTrue(ok, f"Unexpected false positive: {issues}")

    def test_poll_templates_max_4_tickers_no_comment_cta(self):
        for tpl in poll_generator.POLL_TEMPLATES:
            self.assertLessEqual(len(tpl["tickers"]), 4, f"Poll {tpl['id']} exceeds 4 tickers")
            self.assertNotIn("👇", tpl["message"], f"Poll {tpl['id']} still has CTA")
            self.assertNotIn("comment", tpl["message"].lower(), f"Poll {tpl['id']} still asks for comments")

    def test_catalyst_comment_fallback_english_no_cta(self):
        msg = stock_news_commenter.generate_catalyst_comment_text(
            "MRVL",
            "Marvell Technology",
            {"title": "Marvell expands optical interconnect portfolio", "description": "", "pub_date": ""},
            api_key="",
        )
        self.assertIn("UPDATE $MRVL", msg)
        self.assertNotIn("👇", msg)
        self.assertNotIn("Lasciate un commento", msg)


class TestThirtyDayAuditBugFixes(unittest.TestCase):

    def test_sanitize_etoro_cashtags_no_bogus_spaces_and_fixes_trailing_dollar(self):
        raw = "Holding ($NVDA) and **$MSFT**, worth 66.000$ (spot 278,61$ vs 40$). Also $ENEL.MI."
        out = ai_news_generator.sanitize_etoro_cashtags(raw)
        self.assertNotIn("($NVDA)", out)
        self.assertNotIn("**", out)
        self.assertNotIn("$MSFT ,", out)
        self.assertNotIn("$ENEL.MI .", out)
        self.assertIn("$66,000", out)
        self.assertIn("$278.61", out)
        self.assertIn("$40", out)

    def test_crypto_yfinance_volume_is_not_multiplied_by_price(self):
        import pandas as pd
        fake_hist = pd.DataFrame({
            "Close": [46000.0, 47000.0],
            "Volume": [32_000_000_000.0, 31_500_000_000.0],
            "High": [47500.0, 48000.0],
            "Low": [45500.0, 46200.0],
        })
        mock_ticker = MagicMock()
        mock_ticker.history.return_value = fake_hist
        with patch("yfinance.Ticker", return_value=mock_ticker):
            res = crypto_fetcher.fetch_crypto_from_yfinance(["BTC"])
        self.assertIn("BTC", res)
        self.assertLess(res["BTC"]["volume_24h_usd"], 500_000_000_000.0)
        self.assertEqual(res["BTC"]["volume_formatted"], "$31.50B")

    def test_dividend_cashtag_line_deduped_and_capped_at_4(self):
        line = dividend_tracker._build_dividend_cashtag_line("$ABBV", max_tags=4)
        toks = line.split()
        self.assertEqual(len(toks), 4)
        self.assertEqual(len(set(t.upper() for t in toks)), 4)
        self.assertTrue(all(t.startswith("$") for t in toks))
        self.assertEqual(toks[0], "$ABBV")

    def test_verifier_catches_trailing_dollar(self):
        ok, issues, _ = post_verifier.verify_post_deterministic("AUM is around 66.000$ on eToro.")
        self.assertFalse(ok)
        self.assertTrue(any("valuta USD" in i for i in issues))

    def test_verifier_catches_absurd_crypto_volume(self):
        ok, issues, _ = post_verifier.verify_post_deterministic("Bitcoin $BTC: $46,711.38 (-2.65%) | Vol: $1500596.24B")
        self.assertFalse(ok)
        self.assertTrue(any("Volume 24h crypto" in i for i in issues))

    def test_verifier_catches_evening_good_morning(self):
        ok, issues, _ = post_verifier.verify_post_deterministic(
            "Good morning everyone! Markets are moving lower today.",
            session_name="U.S. market close",
        )
        self.assertFalse(ok)
        self.assertTrue(any("Saluto/orario" in i for i in issues))

    def test_verifier_catches_dividend_yield_mismatch(self):
        text = (
            "💰 UPCOMING DIVIDEND: $ABT (~2.1% YIELD)\n\n"
            "With an annual yield of ~2.4%, Abbott stays reliable.\n\n"
            "📌 $ABT $SX7PEX.DE $ENI.MI $ENEL.MI"
        )
        ok, issues, _ = post_verifier.verify_post_deterministic(text, primary_ticker="ABT.US")
        self.assertFalse(ok)
        self.assertTrue(any("yield" in i.lower() for i in issues))

    def test_verifier_catches_duplicate_and_bare_footer_tickers(self):
        text = "Dividend update for $ABBV.\n\n📌 $ABBV $SX7PEX.DE $ENI.MI ENEL.MI $ABBV TRIG.L"
        ok, issues, _ = post_verifier.verify_post_deterministic(text)
        self.assertFalse(ok)
        self.assertTrue(any("duplicato" in i or "orfani" in i for i in issues))

    def test_verifier_catches_stale_year_in_outlook(self):
        prev_year = datetime.now(timezone.utc).year - 1
        text = f"Will cybersecurity be the real catalyst for $MRVL in {prev_year}?"
        ok, issues, _ = post_verifier.verify_post_deterministic(text)
        self.assertFalse(ok)
        self.assertTrue(any("Anno obsoleto" in i for i in issues))

    def test_verifier_catches_english_accumulating_etf_dividend_claim(self):
        ok, issues, _ = post_verifier.verify_post_deterministic(
            "$INDO.PA pays a strong dividend yield every quarter for income investors."
        )
        self.assertFalse(ok)
        self.assertTrue(any("ACCUMULAZIONE" in i for i in issues))

    def test_verifier_catches_english_stock_direction_inversion(self):
        ok, issues, _ = post_verifier.verify_post_deterministic(
            "$NVDA surged by +3.40% today on AI chip momentum.",
            session_name="U.S. market close",
            stock_data={"NVDA": {"daily_change": -3.40, "has_traded_today": True}},
        )
        self.assertFalse(ok)
        self.assertTrue(any("Inversione di segno" in i or "Contraddizione direzionale" in i for i in issues))

    def test_build_etoro_post_text_removes_space_before_punctuation(self):
        import etoro_sender
        got = etoro_sender.build_etoro_post_text("Tough week for $VOW3.DE , watch ( $SPX500 +0.71% ) and $NVDA .")
        self.assertEqual(got, "Tough week for $VOW3.DE, watch ($SPX500 +0.71%) and $NVDA.")

    def test_economic_calendar_blocks_italian_leak_and_cta(self):
        import economic_calendar
        leaked = {
            "title": "Eventi Macro della Settimana",
            "options": ["Inflazione USA", "Tassi BCE", "NFP", "Altro"],
            "message": (
                "🗓️ CALENDARIO MACRO DELLA SETTIMANA\n\n"
                "I principali market mover da seguire giorno per giorno:\n"
                "▪️ Lunedì: Avvio\n"
                "Votate nel sondaggio qui sotto con 1 tap! 👇"
            ),
            "tickers": ["SPX500", "NSDQ100"],
        }
        clean = economic_calendar._sanitize_macro_poll(leaked)
        self.assertNotIn("CALENDARIO MACRO", clean["message"])
        self.assertNotIn("👇", clean["message"])
        self.assertIn("MACRO CALENDAR", clean["message"])

    def test_cross_link_and_delayed_and_linkedin_are_english_no_cta(self):
        import cross_link_scheduler
        import delayed_engagement
        import linkedin_sender
        for c in cross_link_scheduler.build_dynamic_cross_link_comments("U.S. market open"):
            self.assertNotIn("FOCUS ASSET", c["text"])
            self.assertNotIn("Ruolo in portafoglio", c["text"])
            self.assertNotIn("👇", c["text"])
        stats_txt = delayed_engagement.get_copier_stats_text()
        self.assertNotIn("TRASPARENZA", stats_txt)
        self.assertIn("TRANSPARENCY", stats_txt)
        li_txt = linkedin_sender._format_professional_post("Sample weekly recap.")
        self.assertNotIn("Questo portfolio è gestito", li_txt)
        self.assertIn("This portfolio is managed on eToro", li_txt)

    def test_cards_infographics_and_metadata_have_no_italian_markers(self):
        import glob
        import json
        import ai_cover_generator
        import meme_generator
        import portfolio_manager
        import stock_focus_card
        import stock_focus_infographic

        banned = [
            "TESI D'INVESTIMENTO",
            "PESO IN PORTAFOGLIO",
            "PERCHÉ INVESTO",
            "MERCATO CRYPTO",
            "PREZZO SPOT",
            "MERCATI IN FESTA",
            "ATTENDENDO IL MERCATO",
            "GIORNATA DI RELAX",
            "DIVIDENDO ANNUALE",
            "SEMESTRALE",
            "TRIMESTRALE",
            "ACCONTO",
            "NESSUN DIVIDENDO",
            "PER AZIONE",
            "APERTURA MERCATI EU",
            "APERTURA WALL STREET",
            "CHIUSURA MERCATI",
            "RECAP SETTIMANALE",
            "CLASSIFICA SETTIMANALE",
            "DISTRIBUZIONE SEMESTRALE",
            "DISTRIBUZIONE TRIMESTRALE",
            "DISTRIBUZIONE ANNUALE",
            "AZIENDA IN PORTAFOGLIO",
            "ADD MORE DIVIDEND DIVIDENDS",
        ]

        def _assert_clean(label: str, text: str):
            upper = (text or "").upper()
            for marker in banned:
                self.assertNotIn(marker, upper, f"{label} still contains Italian marker '{marker}': {text[:160]}")

        for sym, entry in stock_focus_infographic.COMPANY_INFOGRAPHICS.items():
            _assert_clean(f"COMPANY_INFOGRAPHICS[{sym}]", json.dumps(entry, ensure_ascii=False))

        for path in sorted(glob.glob(os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "infographics_cache", "*.json"
        ))):
            with open(path, encoding="utf-8") as fh:
                payload = json.load(fh)
            _assert_clean(os.path.basename(path), json.dumps(payload, ensure_ascii=False))

        for sym, meta in portfolio_manager.PORTFOLIO_ASSETS_METADATA.items():
            _assert_clean(f"PORTFOLIO_ASSETS_METADATA[{sym}]", json.dumps(meta, ensure_ascii=False))

        for sym, prof in dividend_tracker.DIVIDEND_PROFILES.items():
            _assert_clean(f"DIVIDEND_PROFILES[{sym}]", json.dumps(prof, ensure_ascii=False))

        for sym, entries in dividend_tracker.DIVIDEND_CALENDAR.items():
            for _, _, tranche in entries:
                _assert_clean(f"DIVIDEND_CALENDAR[{sym}]", tranche)
                self.assertNotEqual(tranche.upper(), "SALDO", f"DIVIDEND_CALENDAR[{sym}] still uses 'Saldo'")

        for mood, items in meme_generator.MEME_CATALOG.items():
            for item in items:
                _assert_clean(f"MEME_CATALOG[{mood}].title", item.get("title", ""))
                _assert_clean(f"MEME_CATALOG[{mood}].en_top", item.get("en_top", ""))
                _assert_clean(f"MEME_CATALOG[{mood}].en_bottom", item.get("en_bottom", ""))

        for sym, theme in stock_focus_card.TICKER_THEMES.items():
            _assert_clean(f"TICKER_THEMES[{sym}]", json.dumps(theme, ensure_ascii=False))

        for sess, style in ai_cover_generator.SESSION_STYLES.items():
            _assert_clean(f"SESSION_STYLES[{sess}]", style.get("overlay_label", ""))

        # Verify non-equity sector guard terms are preserved for earnings filtering
        for etf_sym in ("INDO.PA", "SX7PEX.DE", "IEUR", "IQQL.DE", "IB01.L"):
            self.assertIn("ETF", portfolio_manager.PORTFOLIO_ASSETS_METADATA[etf_sym]["sector"])
        self.assertIn("Safe Haven", portfolio_manager.PORTFOLIO_ASSETS_METADATA["PPFB.DE"]["sector"])
        self.assertIn("Blockchain", portfolio_manager.PORTFOLIO_ASSETS_METADATA["TRX"]["sector"])


if __name__ == "__main__":
    unittest.main()
