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

    def test_sanitize_etoro_cashtags_preserves_currency_amounts(self):
        sample = "Gestisco circa $66,756 (base $10,000.) su $01211.HK, ($ENEL.MI) e $NVDA."
        cleaned = ai_news_generator.sanitize_etoro_cashtags(sample)
        self.assertIn("$66,756", cleaned)
        self.assertNotIn("$66 ,756", cleaned)
        self.assertIn("$10,000.", cleaned)
        self.assertIn("$01211.HK ,", cleaned)
        self.assertIn("$ENEL.MI", cleaned)
        self.assertNotIn("($ENEL.MI)", cleaned)
        self.assertIn("$NVDA .", cleaned)

    def test_poll_rotation_and_gold_reframe(self):
        from datetime import datetime, timezone
        with patch("poll_generator.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
            p1 = poll_generator.generate_wednesday_thematic_poll()
            mock_dt.now.return_value = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
            p2 = poll_generator.generate_wednesday_thematic_poll()
        self.assertNotEqual(p1["title"], p2["title"])

        gold = poll_generator.generate_wednesday_thematic_poll(specific_id="gold_safe_haven")
        self.assertIn("$IB01.L", gold["title"])
        for opt in gold["options"]:
            self.assertLessEqual(len(opt), 28)
            self.assertNotIn("#", opt)

        with patch("finance_fetcher.fetch_stock_data", return_value={
            "AMD": {"company_name": "AMD", "weekly_change": 22.0},
            "MRVL": {"company_name": "Marvell", "weekly_change": 17.7},
            "AVGO": {"company_name": "Broadcom", "weekly_change": 11.5},
        }):
            with patch("poll_generator.datetime") as mock_dt:
                mock_dt.now.return_value = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
                f1 = poll_generator.generate_friday_performers_poll()
                mock_dt.now.return_value = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
                f2 = poll_generator.generate_friday_performers_poll()
        self.assertNotEqual(f1["title"], f2["title"])

    def test_dividend_post_no_hashtags_and_digest_consolidation(self):
        import dividend_tracker
        import event_monitor
        from datetime import datetime, timezone

        with patch("dividend_tracker.etoro_client.fetch_trader_rankings", return_value={"riskScore": 4}):
            _, txt = dividend_tracker.generate_dividend_post_text(
                {
                    "ticker": "ENI.MI",
                    "profile": dividend_tracker.DIVIDEND_PROFILES["ENI.MI"],
                    "holding_weight_pct": 2.17,
                    "position_usd": 217.0,
                    "tranche_dividend_usd": 3.69,
                    "portfolio_annual_dividends_usd": 300.0,
                },
                api_key=None,
            )
        self.assertNotIn("#", txt)
        self.assertIn("Risk Score 4/10", txt)

        fb_past = ai_news_generator._dividend_post_fallback(
            ticker="GOOG", company_name="Alphabet Inc", pay_date="Dec 14, 2026",
            dps_amount="$0.21", div_yield="0.33%", weight_pct=5.02, risk_score=4,
        )
        self.assertNotIn("oggi", fb_past.lower())
        self.assertIn("con valuta Dec 14, 2026", fb_past)
        self.assertIn("Risk Score 4/10", fb_past)

        today_str = datetime.now(timezone.utc).strftime("%b %d, %Y")
        with patch("analytics_tracker.get_cached_dividends_data", return_value=([], [
            {"ticker": "TSM", "type": "Pay Day", "date": today_str, "pay": "$1.06"},
            {"ticker": "GOOG", "type": "Pay Day", "date": today_str, "pay": "$0.21"},
        ])):
            with patch("gist_storage.is_dividend_posted", return_value=False):
                with patch.object(event_monitor, "publish_dividend_digest", return_value={"success": True, "tickers": ["TSM", "GOOG"]}) as mock_digest:
                    with patch.object(event_monitor, "publish_dividend_for_ticker") as mock_single:
                        res = event_monitor.check_and_publish_dividends(dry_run=True)
        mock_digest.assert_called_once()
        mock_single.assert_not_called()
        self.assertEqual(len(res), 1)

    def test_etoro_get_post_metrics_extracts_poll_votes(self):
        import etoro_client
        fake_resp = unittest.mock.MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "id": "poll-1",
            "post": {
                "owner": {"username": "AndreaRavalli", "id": "8029424"},
                "metadata": {"poll": {"totalVotes": 8}},
            },
            "summary": {"likeCount": 1, "commentCount": 0, "sharedCount": 0},
            "emotionsData": {"like": {"emotions": [], "paging": {"totalCount": 1}}},
            "requesterContext": {"hasLiked": False},
        }
        with patch("etoro_client.get_headers", return_value={"x-api-key": "k"}):
            with patch("etoro_client.requests.get", return_value=fake_resp):
                m = etoro_client.get_post_metrics("poll-1")
        self.assertEqual(m["poll_votes"], 8)

    def test_copy_card_no_false_100pct_profit_default(self):
        import copy_trading_card
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
            out = copy_trading_card.generate_copy_card_auto(
                rankings_data={"copiers": 36, "riskScore": 4, "winRatio": 60.25, "weeksSinceRegistration": 472},
                portfolio_perf=167.0,
                style="dashboard",
                output_path=tmp.name,
            )
            self.assertTrue(os.path.exists(out))
        import inspect
        src = inspect.getsource(copy_trading_card.generate_copy_dashboard_card)
        self.assertNotIn("100% COPIATORI IN PROFITTO", src)
        self.assertNotIn("100% PROFITABLE COPIERS", src)

    def test_educational_series_records_analytics(self):
        import educational_series_publisher
        fake_eps = [{"episode": 12, "title": "Test Ep", "tickers": ["MSFT"], "post_content": "Contenuto di test " * 10}]
        with patch.object(educational_series_publisher, "load_series_episodes", return_value=fake_eps):
            with patch.object(educational_series_publisher, "get_series_state", return_value={"last_published_episode": 11, "history": []}):
                with patch.object(educational_series_publisher, "ensure_card_image", return_value="/tmp/fake.png"):
                    with patch.object(educational_series_publisher, "save_series_state"):
                        with patch("etoro_sender.send_etoro_post", return_value=True):
                            with patch("etoro_sender.LAST_PUBLISHED_POST_ID", "edu-123"):
                                with patch("analytics_tracker.record_post") as mock_rec:
                                    with patch("analytics_tracker.update_and_build_dashboard"):
                                        with patch("gist_storage.save_last_etoro_post"):
                                            ok = educational_series_publisher.publish_episode(episode_num=12, force=True)
        self.assertTrue(ok)
        mock_rec.assert_called_once()
        self.assertEqual(mock_rec.call_args.kwargs["session_name"], "Educational Series")

    def test_stock_news_commenter_dedup_etf_skip_and_newest_first(self):
        import stock_news_commenter as snc
        from datetime import datetime, timezone, timedelta

        self.assertEqual(snc._clean_company_query_name("Prysmian S.p.A."), "Prysmian")
        self.assertEqual(snc._clean_company_query_name("COSCO SHIPPING Holdings Co Ltd"), "COSCO SHIPPING")
        self.assertFalse(snc.is_catalyst_headline("If You Had Invested $10,000 in Nvidia Stock 20 Years Ago"))

        now_iso = datetime.now(timezone.utc).isoformat()
        old_iso = (datetime.now(timezone.utc) - timedelta(hours=36)).isoformat()
        commented = {
            "h1": {
                "ticker": "ENEL.MI",
                "headline": "Enel completes acquisition wind park portfolio Spain",
                "commented_at": now_iso,
            }
        }
        self.assertTrue(snc._is_duplicate_story("ENEL.MI", "Enel completes acquisition of wind park portfolio in Spain today", commented))
        self.assertFalse(snc._is_duplicate_story("ENEL.MI", "Italian Antitrust opens probe on Enel billing", commented))
        self.assertFalse(snc._is_duplicate_story("PRY.MI", "Enel completes acquisition wind park portfolio Spain", commented))
        self.assertTrue(snc._ticker_was_commented_recently("ENEL.MI", commented, cooldown_hours=24.0))
        self.assertFalse(snc._ticker_was_commented_recently("PRY.MI", commented, cooldown_hours=24.0))

        tracked = {
            "ENEL.MI": {"post_id": "p-enel", "published_at": old_iso},
            "WDEF.L": {"post_id": "p-wdef", "published_at": now_iso},
            "PRY.MI": {"post_id": "p-pry", "published_at": now_iso},
        }
        checked = []
        def fake_fetch(sym, name, max_items=4):
            checked.append(sym)
            return [{"title": f"{sym} wins contract", "hash": f"hash-{sym}", "pub_date": "", "description": ""}]

        with patch("stock_news_commenter.gist_storage.get_all_stock_focus_posts", return_value=tracked):
            with patch("stock_news_commenter.gist_storage.load_data", return_value={"commented_news_hashes": commented}):
                with patch("stock_news_commenter.gist_storage.is_news_commented", return_value=False):
                    with patch("stock_news_commenter.fetch_recent_stock_news", side_effect=fake_fetch):
                        with patch("stock_news_commenter.generate_catalyst_comment_text", return_value="Update test"):
                            res = snc.run_stock_news_commenter(dry_run=True, max_comments=2)

        self.assertEqual(checked, ["PRY.MI"])
        self.assertEqual(res["comments_published"], 1)


if __name__ == "__main__":
    unittest.main()
