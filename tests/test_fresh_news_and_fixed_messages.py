#!/usr/bin/env python3
"""
Unit tests for Fresh Daily Stock News Screening, Ticker Scrolling, Context Reuse,
and Modernized Fixed Messages (both etoro-engagement-bot and src/).
"""

import os
import sys
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT_DIR, "src"))
sys.path.insert(0, os.path.join(ROOT_DIR, "etoro-engagement-bot"))

import tavily_search
import ai_news_generator
import independent_fact_checker
import delayed_engagement
import bluesky_sender
import poll_generator
import market_calendar
try:
    import engagement_bot
except ImportError:
    engagement_bot = None


class TestFreshNewsScreeningAndScrolling(unittest.TestCase):
    def test_score_fresh_news_article_rejects_noise_stale_and_cross_company(self):
        now = datetime(2026, 12, 10, 15, 0, 0, tzinfo=timezone.utc)
        fresh_ts = (now - timedelta(hours=3)).isoformat()
        stale_ts = (now - timedelta(hours=60)).isoformat()

        # 1. Valid fresh HSBC upgrade on AstraZeneca -> ACCEPT
        ok, score, age = tavily_search.score_fresh_news_article(
            "AZN.L",
            {
                "title": "HSBC upgrades AstraZeneca to Buy on 2027 catalysts, raises target to 165p",
                "url": "https://www.investing.com/news/stock-market-news/hsbc-upgrades-astrazeneca-5078334",
                "published_date": fresh_ts,
                "content": "HSBC upgraded AstraZeneca to Buy from Hold and raised its price target to 165 pounds.",
            },
            max_age_hours=36.0,
            now_utc=now,
        )
        self.assertTrue(ok)
        self.assertGreater(score, 15.0)
        self.assertAlmostEqual(age, 3.0, places=1)

        # 2. Valid fresh Prysmian Nasdaq listing news -> ACCEPT
        ok_pry, _, _ = tavily_search.score_fresh_news_article(
            "PRY.MI",
            {
                "title": "Applied Fundamental Research Urges Prysmian Board to List Existing Ordinary Shares on Nasdaq",
                "url": "https://www.businesswire.com/news/home/prysmian-nasdaq",
                "published_date": fresh_ts,
                "content": "Applied Fundamental Research published an open letter urging Prysmian to pursue a Nasdaq listing.",
            },
            max_age_hours=36.0,
            now_utc=now,
        )
        self.assertTrue(ok_pry)

        # 3. Yahoo Finance quote page -> REJECT
        ok_quote, _, _ = tavily_search.score_fresh_news_article(
            "PRY.MI",
            {
                "title": "Prysmian S.p.A. (PRY.MI) stock price, news, quote and history - Yahoo Finance",
                "url": "https://au.finance.yahoo.com/quote/PRY.MI",
                "published_date": fresh_ts,
                "content": "Prysmian quote page.",
            },
            max_age_hours=36.0,
            now_utc=now,
        )
        self.assertFalse(ok_quote)

        # 4. Knowledge / aggregator spam -> REJECT
        ok_know, _, _ = tavily_search.score_fresh_news_article(
            "NVDA",
            {
                "title": "NVIDIA",
                "url": "https://tavily.com/knowledge/company/TXRhn2TKUD7t",
                "published_date": fresh_ts,
                "content": "NVIDIA is a semiconductor company.",
            },
            max_age_hours=36.0,
            now_utc=now,
        )
        self.assertFalse(ok_know)

        ok_sws, _, _ = tavily_search.score_fresh_news_article(
            "ULVR.L",
            {
                "title": "Is North America Leadership Change Altering The Investment Case For Unilever?",
                "url": "https://simplywall.st/stocks/gb/household/lse-ulvr/unilever-shares/news/test",
                "published_date": fresh_ts,
                "content": "Unilever narrative recap.",
            },
            max_age_hours=36.0,
            now_utc=now,
        )
        self.assertFalse(ok_sws)

        # 5. Stale >36h article -> REJECT
        ok_stale, _, _ = tavily_search.score_fresh_news_article(
            "MRVL",
            {
                "title": "Marvell Technology announces new optical DSP partnership",
                "url": "https://www.reuters.com/technology/marvell-dsp",
                "published_date": stale_ts,
                "content": "Marvell announced an 800G optical DSP partnership.",
            },
            max_age_hours=36.0,
            now_utc=now,
        )
        self.assertFalse(ok_stale)

        # 6. Undated article -> REJECT when require_fresh=True
        ok_undated, _, _ = tavily_search.score_fresh_news_article(
            "NVDA",
            {
                "title": "NVIDIA launches new enterprise AI platform",
                "url": "https://www.reuters.com/technology/nvidia-ai",
                "content": "NVIDIA unveiled new software.",
            },
            max_age_hours=36.0,
            now_utc=now,
            require_fresh=True,
        )
        self.assertFalse(ok_undated)

        # 7. Cross-company mismatch (Disco Corp returned under BESI.NV) -> REJECT
        ok_mismatch, _, _ = tavily_search.score_fresh_news_article(
            "BESI.NV",
            {
                "title": "Disco Corporation reports quarterly chip packaging tool shipments",
                "url": "https://www.reuters.com/technology/disco-corp",
                "published_date": fresh_ts,
                "content": "Disco Corporation reported wafer dicing shipments.",
            },
            max_age_hours=36.0,
            now_utc=now,
        )
        self.assertFalse(ok_mismatch)

    def test_select_tickers_with_fresh_news_scrolls_past_silent_tickers(self):
        candidates = ["SX7PEX.DE", "IQQL.DE", "AZN.L", "PRY.MI", "ENEL.MI"]

        def fake_rss(ticker, company_name=None, max_age_hours=36.0, max_results=5, timeout=6):
            if ticker in ("AZN.L", "PRY.MI"):
                return [{
                    "title": f"{ticker} fresh catalyst today",
                    "url": "https://www.reuters.com/test",
                    "published_date": datetime.now(timezone.utc).isoformat(),
                    "content": "Concrete fresh news snippet with details.",
                    "source": "google_news_rss",
                    "age_hours": 2.5,
                    "score": 18.0,
                }]
            return []

        with patch("tavily_search.fetch_fresh_google_news_for_ticker", side_effect=fake_rss):
            with patch("tavily_search.is_tavily_available", return_value=False):
                selected, news_map = tavily_search.select_tickers_with_fresh_news(
                    ordered_candidates=candidates,
                    count=2,
                    max_scan=5,
                    use_tavily_enrichment=False,
                )

        self.assertEqual(selected, ["AZN.L", "PRY.MI"])
        self.assertIn("AZN.L", news_map)
        self.assertIn("PRY.MI", news_map)
        self.assertNotIn("SX7PEX.DE", selected)
        self.assertNotIn("IQQL.DE", selected)

    def test_get_top_gainers_with_news_does_not_fake_static_metadata_as_news(self):
        stock_data = {
            "GLEN.L": {"daily_change": 4.1, "company_name": "Glencore PLC", "has_traded_today": True},
            "NVDA": {"daily_change": 2.8, "company_name": "NVIDIA Corporation", "has_traded_today": True},
            "MSFT": {"daily_change": 1.9, "company_name": "Microsoft Corporation", "has_traded_today": True},
        }

        def fake_rss(sym, company_name=None, max_age_hours=48.0, max_results=3, timeout=6):
            if sym == "NVDA":
                return [{
                    "title": "NVIDIA wins major sovereign AI compute contract",
                    "url": "https://www.reuters.com/nvda-contract",
                    "published_date": datetime.now(timezone.utc).isoformat(),
                    "content": "NVIDIA signed a multi-billion sovereign AI infrastructure supply deal.",
                    "source": "google_news_rss",
                    "age_hours": 4.0,
                    "score": 20.0,
                }]
            return []

        with patch("tavily_search.fetch_fresh_google_news_for_ticker", side_effect=fake_rss):
            with patch("tavily_search.is_tavily_available", return_value=False):
                gainers = ai_news_generator._get_top_gainers_with_news(
                    stock_data=stock_data,
                    count=2,
                    max_check=5,
                )

        self.assertEqual(len(gainers), 2)
        # NVDA had real fresh news, so it must rank first ahead of silent GLEN.L
        self.assertEqual(gainers[0]["ticker"], "NVDA")
        self.assertFalse(gainers[0].get("is_fallback_no_news", False))
        # Silent gainer GLEN.L must be explicitly marked fallback_no_news rather than faking static catalysts
        self.assertEqual(gainers[1]["ticker"], "GLEN.L")
        self.assertTrue(gainers[1].get("is_fallback_no_news", False))
        self.assertNotIn("Catalizzatore industriale:", gainers[1]["news_snippet"])

    def test_micro_topic_consensus_reuses_pre_fetched_live_news_context(self):
        pre_fetched = "🏢 CATALIZZATORI:\n📊 NOTIZIE E DATI REALI PER $AZN.L: HSBC upgrades AstraZeneca to Buy."
        sample_post = (
            "Buongiorno! Apertura europea:\n\n"
            "🧬 $AZN.L sale dopo l'upgrade di HSBC a Buy con target a 165 sterline.\n\n"
            "Cosa ne pensate? 👇"
        )
        with patch("independent_fact_checker.get_live_market_news_context") as mock_get_news:
            with patch("independent_fact_checker.run_independent_fact_check") as mock_audit:
                mock_audit.return_value = {
                    "decision": "APPROVE",
                    "score": 95,
                    "verified_text": sample_post,
                    "temporal_issues": [],
                    "hallucinations_detected": [],
                    "auditor": "consensus:dual",
                    "explanation": "OK",
                }
                res = independent_fact_checker.run_micro_topic_consensus_fact_check(
                    text=sample_post,
                    session_name="European market open",
                    live_news_context=pre_fetched,
                )
        self.assertFalse(mock_get_news.called)
        self.assertEqual(res["decision"], "APPROVE")


class TestEngagementBotAndFixedMessagesModernization(unittest.TestCase):
    @unittest.skipIf(engagement_bot is None, "private etoro-engagement-bot not present in public CI checkout")
    def test_engagement_bot_detects_amd_and_01211_byd(self):
        amd_post = "Sessione brillante per $AMD grazie alla domanda server EPYC e Instinct."
        ents_amd = engagement_bot.detect_entities(amd_post)
        self.assertIn("AMD", ents_amd)

        byd_post = "Focus su BYD $01211.HK e sulla sua espansione globale."
        ents_byd = engagement_bot.detect_entities(byd_post)
        tickers_byd = engagement_bot.extract_dollar_tickers(byd_post)
        self.assertIn("1211", ents_byd)
        self.assertIn("01211.HK", tickers_byd)
        self.assertIn("1211.HK", tickers_byd)

        # Verify BYD specific comments match $01211.HK posts without falling back
        matched_amd = False
        for _ in range(30):
            c, reason = engagement_bot.select_comment_for_post(amd_post)
            if "ON_TOPIC" in reason and "AMD" in reason:
                matched_amd = True
                break
        self.assertTrue(matched_amd, "Expected AMD post to match AMD-specific comments")

    @unittest.skipIf(engagement_bot is None, "private etoro-engagement-bot not present in public CI checkout")
    def test_engagement_bot_prevents_evening_comments_on_morning_and_poll_posts(self):
        morning_post = "Buongiorno! Apertura mercati europei in corso."
        poll_post = "🗳️ SONDAGGIO COMMUNITY: Quale settore preferite? Votate qui sotto!"
        for _ in range(100):
            c_morn, _ = engagement_bot.select_comment_for_post(morning_post)
            for marker in engagement_bot._EVENING_ONLY_MARKERS:
                self.assertNotIn(marker, c_morn.lower())
            c_poll, _ = engagement_bot.select_comment_for_post(poll_post)
            for marker in engagement_bot._EVENING_ONLY_MARKERS:
                self.assertNotIn(marker, c_poll.lower())

    @unittest.skipIf(engagement_bot is None, "private etoro-engagement-bot not present in public CI checkout")
    def test_engagement_bot_no_outdated_2024_milestones(self):
        outdated_fragments = [
            "l'ingresso di palantir ($pltr) nell's&p 500",
            "avvio delle consegne su larga scala dei sistemi blackwell",
            "joint venture con rivian",
            "separazione dei gelati",
        ]
        for c in engagement_bot.COMMENT_POOL:
            low = c.lower()
            for frag in outdated_fragments:
                self.assertNotIn(frag, low, f"Outdated comment found: {c}")

    def test_fixed_messages_free_of_stale_claims(self):
        # 1. COPY_TRADING_ETORO_THEMES must not falsely claim $BTC/$ETH holdings or hardcode 3/10
        for theme in ai_news_generator.COPY_TRADING_ETORO_THEMES:
            self.assertNotIn("BTC", theme["tickers"])
            self.assertNotIn("ETH", theme["tickers"])
            combined = f"{theme.get('title', '')} {theme.get('angle', '')} {theme.get('hook', '')} {theme.get('body', '')}"
            self.assertNotIn("3/10", combined)
            self.assertNotIn("+7.85%", combined)
            self.assertNotIn("oltre il 75%", combined)

        # 2. get_why_copy_message uses updated accent and honest benchmark delta icon
        msg = ai_news_generator.get_why_copy_message(
            five_year_return=168,
            avg_yearly_return=15,
            benchmark_performance={"SPX500": 123, "NSDQ100": 203},
        )
        self.assertIn("PERCHÉ COPIARE QUESTO PORTAFOGLIO?", msg)
        self.assertIn("✅ VS SPX500: +45% (sovraperformance)", msg)
        self.assertIn("📊 VS NSDQ100: -35%", msg)
        self.assertNotIn("(sottoperformance)", msg)

        # 3. delayed_engagement fallback no longer hardcodes +200% or 3/10
        with patch("etoro_client.fetch_trader_rankings", return_value=None):
            with patch("twitter_sender.compute_copy_strategy_metrics", return_value=("+168%", "~15% CAGR", 4)):
                stats_txt = delayed_engagement.get_copier_stats_text()
        self.assertIn("+168%", stats_txt)
        self.assertIn("4/10", stats_txt)
        self.assertNotIn("+200%", stats_txt)

        # 4. bluesky_sender does not hardcode +200% or 2026
        with patch("twitter_sender.compute_copy_strategy_metrics", return_value=("+168%", "~15% CAGR", 4)):
            bs_posts = bluesky_sender.build_bluesky_thread(
                portfolio_daily=0.85,
                top_performers=[("NVDA", 2.4)],
            )
        self.assertIn("+168% since 2020", bs_posts[0])
        self.assertNotIn("+200%", bs_posts[0])
        self.assertNotIn("play for 2026", bs_posts[0])

        # 5. poll_generator and market_calendar do not hardcode +200% or Risk Score 3/10
        for p in poll_generator.POLL_TEMPLATES:
            self.assertNotIn("+200%", p["message"])
            self.assertNotIn("3/10", p["message"])
            for opt in p["options"]:
                self.assertNotIn("3/10", opt)

        holiday_msg = market_calendar.generate_holiday_post_text("Thanksgiving", market="US")
        self.assertNotIn("Risk Score 3/10", holiday_msg)


if __name__ == "__main__":
    unittest.main()
