#!/usr/bin/env python3
"""Unit tests for dynamic evergreen referral promo publishing (Pulsar Money & Nomadz)."""

import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import yaml
from PIL import Image

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import referral_promo_card
import referral_promo_publisher as rpp
import schedule_guard
import twitter_sender
from market_calendar import get_easter_date


class TestReferralPromoCard(unittest.TestCase):
    def test_generate_pulsar_and_nomadz_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            for partner, badge, headline, kpi_val, kpi_cap in (
                ("pulsar", "NEW YEAR'S SEASON", "MAKE YOUR NEW YEAR SPENDING PAY BACK", "New Year", "Subscriptions & 2027 plans"),
                ("nomadz", "EASTER & SPRING ESCAPES", "BOOK SMARTER. TRAVEL FURTHER.", "Spring Trips", "Easter · City Breaks · Workations"),
            ):
                out_path = os.path.join(tmp, f"{partner}.png")
                saved = referral_promo_card.generate_referral_card(
                    partner=partner,
                    occasion_badge=badge,
                    headline=headline,
                    kpi_value=kpi_val,
                    kpi_caption=kpi_cap,
                    output_path=out_path,
                )
                self.assertEqual(saved, out_path)
                self.assertTrue(os.path.exists(out_path))
                self.assertGreater(os.path.getsize(out_path), 10000)
                with Image.open(out_path) as img:
                    self.assertEqual(img.size, (1280, 720))

    def test_invalid_partner_raises(self):
        with self.assertRaises(ValueError):
            referral_promo_card.generate_referral_card("unknown", "TEST", "HEADLINE", "KPI", "CAP")


class TestReferralPromoLogic(unittest.TestCase):
    def test_all_fallback_hooks_pass_evergreen_validator(self):
        for yr in (2026, 2027):
            for occ in rpp.get_seasonal_occasions_for_year(yr):
                ok, reason = rpp.validate_promo_post1(occ["fallback_hook"], occ["partner"])
                self.assertTrue(ok, f"Seasonal hook failed for {occ['id']}: {reason}")
        for partner, pool in rpp.EVERGREEN_OCCASIONS.items():
            for occ in pool:
                ok, reason = rpp.validate_promo_post1(occ["fallback_hook"], partner)
                self.assertTrue(ok, f"Evergreen hook failed for {occ['id']}: {reason}")

    def test_evergreen_validator_rejects_volatile_claims(self):
        bad_cases = [
            ("pulsar", "Get 4% cashback in USDC on everyday spend #USDC"),
            ("pulsar", "Earn 5% on your card spend plus +2% boosted #Cashback"),
            ("pulsar", "Up to $25/mo extra cashback with code EDMSX #USDC"),
            ("pulsar", "Get 4,000 pts back on Annual PRO $120/yr #Fintech"),
            ("pulsar", "Use it at Lidl, Netflix, ChatGPT and Uber for boosts #USDC"),
            ("pulsar", "Check out https://pulsar.money/i/EDMSX today #USDC"),
            ("pulsar", "Earn rewards paid in $USDC on everyday spend #Cashback"),
            ("nomadz", "Book stays with $SOL and $BTC discounts #Travel"),
            ("nomadz", "Save 15% on boutique hotels worldwide #Travel"),
            ("nomadz", "Visit nomadz.xyz for curated stays #Solana"),
            ("pulsar", "New Year's..."),
            ("pulsar", "Make everyday card spending pay back in USDC with Pulsar Money and enjoy zero FX markup on EUR and USD."),
            ("nomadz", "Discover curated boutique hotels, villas, and coliving hubs worldwide with an extra checkout discount in $SOL. #Solana #Travel"),
        ]
        for partner, text in bad_cases:
            ok, _ = rpp.validate_promo_post1(text, partner)
            self.assertFalse(ok, f"Expected validator to reject for {partner}: {text}")

        # Allowed evergreen claims including 0% FX for Pulsar and single $SOL for Nomadz
        ok_p, r_p = rpp.validate_promo_post1(
            "Pulsar Money offers a multi-currency EUR & USD card with 0% FX fees and everyday cashback paid in USDC. #Cashback #USDC",
            "pulsar",
        )
        self.assertTrue(ok_p, f"Unexpected reject for valid Pulsar copy: {r_p}")

        ok_n, r_n = rpp.validate_promo_post1(
            "Nomadz curates boutique hotels, villas & coliving hubs worldwide, with an extra checkout discount in $SOL. #Solana #Travel",
            "nomadz",
        )
        self.assertTrue(ok_n, f"Unexpected reject for valid Nomadz copy: {r_n}")

    def test_seasonal_occasion_selection_and_non_repetition(self):
        # Dec 28, 2026 -> Pulsar New Year
        occ_ny = rpp.select_occasion("pulsar", date(2026, 12, 28), recent_occasions=[])
        self.assertEqual(occ_ny["id"], "pulsar_new_year")
        self.assertTrue(occ_ny["is_seasonal"])

        # Same date with pulsar_new_year recently used -> rotates to evergreen
        occ_ny_repeat = rpp.select_occasion("pulsar", date(2026, 12, 28), recent_occasions=["pulsar_new_year"])
        self.assertFalse(occ_ny_repeat["is_seasonal"])
        self.assertNotEqual(occ_ny_repeat["id"], "pulsar_new_year")

        # Easter lookahead for Nomadz (10 days before Easter 2027)
        easter_2027 = get_easter_date(2027)
        occ_easter = rpp.select_occasion("nomadz", date.fromordinal(easter_2027.toordinal() - 10), [])
        self.assertEqual(occ_easter["id"], "nomadz_easter_spring")

        # Black Friday lookahead for Pulsar (2026-11-20 is 7 days before BF 2026-11-27)
        occ_bf = rpp.select_occasion("pulsar", date(2026, 11, 20), [])
        self.assertEqual(occ_bf["id"], "pulsar_black_friday")

        # Summer for Nomadz
        occ_summer = rpp.select_occasion("nomadz", date(2027, 6, 15), [])
        self.assertEqual(occ_summer["id"], "nomadz_summer_booking")

        # Neutral date (March 10, 2027; Easter 2027 is March 28) -> Pulsar evergreen
        occ_neutral = rpp.select_occasion("pulsar", date(2027, 3, 10), [])
        self.assertFalse(occ_neutral["is_seasonal"])

    def test_cooldown_and_alternation(self):
        state = {"last_partner": "pulsar", "last_published_date": "2026-12-28"}
        for day, expected in ((28, False), (29, False), (30, False), (31, True)):
            now = datetime(2026, 12, day, 16, 0, tzinfo=timezone.utc)  # 17:00 CET
            due, _ = rpp.should_publish_today(state, now_utc=now, force=False)
            self.assertEqual(due, expected, f"Day {day}: expected {expected}")

        # Force overrides cooldown
        now_same = datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc)
        self.assertTrue(rpp.should_publish_today(state, now_utc=now_same, force=True)[0])

        # Strict alternation
        self.assertEqual(rpp.get_next_partner({}), "pulsar")
        self.assertEqual(rpp.get_next_partner({"last_partner": "pulsar"}), "nomadz")
        self.assertEqual(rpp.get_next_partner({"last_partner": "nomadz"}), "pulsar")
        self.assertEqual(rpp.get_next_partner({"last_partner": "pulsar"}, override="pulsar"), "pulsar")

    def test_thread_links_codes_and_lengths(self):
        for partner, expected_url, expected_code in (
            ("pulsar", "https://pulsar.money/i/EDMSX", "EDMSX"),
            ("nomadz", "https://nomadz.xyz/sign-up?referralCode=y453MHFA", "y453MHFA"),
        ):
            occ = rpp.select_occasion(partner, date(2026, 12, 28), [])
            x_tweets, bsky_posts = rpp.build_referral_threads(partner, occ)
            self.assertEqual(len(x_tweets), 2)
            self.assertEqual(len(bsky_posts), 2)
            self.assertLessEqual(rpp.twitter_weighted_length(x_tweets[0]), 280)
            self.assertLessEqual(rpp.twitter_weighted_length(x_tweets[1]), 280)
            self.assertLessEqual(len(bsky_posts[0]), 300)
            self.assertLessEqual(len(bsky_posts[1]), 300)
            self.assertIn(expected_url, x_tweets[1])
            self.assertIn(expected_code, x_tweets[1])
            self.assertIn(expected_url, bsky_posts[1])
            self.assertIn(expected_code, bsky_posts[1])
            self.assertNotIn("?s=tg", x_tweets[1])
            self.assertIn("#referrals", x_tweets[1])

    def test_dry_run_does_not_save_state(self):
        with patch.object(rpp, "load_referral_state", return_value={"last_partner": "nomadz", "last_published_date": "2026-12-20"}), \
             patch.object(rpp, "save_referral_state") as mock_save, \
             patch.object(twitter_sender, "send_twitter_thread_with_image") as mock_tw, \
             patch("bluesky_sender.send_bluesky_thread_with_image") as mock_bsky:
            res = rpp.publish_referral_promo(dry_run=True, force=True, target_date=date(2026, 12, 28), skip_ai=True)
            self.assertTrue(res["dry_run"])
            self.assertEqual(res["partner"], "pulsar")
            mock_save.assert_not_called()
            mock_tw.assert_not_called()
            mock_bsky.assert_not_called()
            if os.path.exists(res["card_path"]):
                os.remove(res["card_path"])


class TestTwitterMediaUpload(unittest.TestCase):
    def test_upload_v2_success(self):
        with tempfile.NamedTemporaryFile(suffix=".png") as tf:
            tf.write(b"\x89PNG\r\n\x1a\nfake")
            tf.flush()
            ok_resp = MagicMock(ok=True, status_code=201)
            ok_resp.json.return_value = {"data": {"id": "1234567890"}}
            with patch.object(twitter_sender.requests, "post", return_value=ok_resp) as mock_post:
                mid = twitter_sender.upload_twitter_media(MagicMock(), tf.name)
                self.assertEqual(mid, "1234567890")
                self.assertEqual(mock_post.call_args[0][0], twitter_sender.MEDIA_UPLOAD_URL_V2)

    def test_upload_v2_failure_falls_back_to_v1(self):
        with tempfile.NamedTemporaryFile(suffix=".png") as tf:
            tf.write(b"\x89PNG\r\n\x1a\nfake")
            tf.flush()
            fail_v2 = MagicMock(ok=False, status_code=404, text="not found")
            ok_v1 = MagicMock(ok=True, status_code=200)
            ok_v1.json.return_value = {"media_id_string": "999888777"}
            with patch.object(twitter_sender.requests, "post", side_effect=[fail_v2, ok_v1]) as mock_post:
                mid = twitter_sender.upload_twitter_media(MagicMock(), tf.name)
                self.assertEqual(mid, "999888777")
                self.assertEqual(mock_post.call_count, 2)
                self.assertEqual(mock_post.call_args_list[1][0][0], twitter_sender.MEDIA_UPLOAD_URL_V1)

    def test_send_thread_with_image_falls_back_text_only(self):
        env = {
            "TWITTER_API_KEY": "k",
            "TWITTER_API_SECRET": "s",
            "TWITTER_ACCESS_TOKEN": "t",
            "TWITTER_ACCESS_TOKEN_SECRET": "ts",
        }
        with tempfile.NamedTemporaryFile(suffix=".png") as tf:
            tf.write(b"\x89PNG\r\n\x1a\nfake")
            tf.flush()
            with patch.dict(os.environ, env, clear=False), \
                 patch.object(twitter_sender, "_get_oauth", return_value=MagicMock()), \
                 patch.object(twitter_sender, "upload_twitter_media", return_value=None), \
                 patch.object(twitter_sender, "_post_tweet", side_effect=["t1", "t2"]) as mock_tweet:
                ok = twitter_sender.send_twitter_thread_with_image(["Hello", "Reply"], image_path=tf.name)
                self.assertTrue(ok)
                self.assertEqual(mock_tweet.call_count, 2)
                self.assertIsNone(mock_tweet.call_args_list[0].kwargs.get("media_ids"))
                self.assertEqual(mock_tweet.call_args_list[1].kwargs.get("reply_to_id"), "t1")


class TestScheduleAndWorkflowSync(unittest.TestCase):
    def test_schedule_guard_window(self):
        # 2026-12-28 16:00 UTC = 17:00 CET (inside 16:00-18:30 Rome window)
        ok, _ = schedule_guard.is_schedule_within_window(
            "Referral Promo",
            "schedule",
            now_utc=datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc),
        )
        self.assertTrue(ok)

        # 2026-12-28 12:00 UTC = 13:00 CET (outside window)
        ok_early, _ = schedule_guard.is_schedule_within_window(
            "Referral Promo",
            "schedule",
            now_utc=datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc),
        )
        self.assertFalse(ok_early)

    def test_workflow_and_orangepi_scheduler_synced(self):
        wf_path = os.path.join(BASE_DIR, ".github", "workflows", "publish-referral-promo.yml")
        self.assertTrue(os.path.exists(wf_path))
        with open(wf_path, "r", encoding="utf-8") as f:
            wf = yaml.safe_load(f)
        self.assertIsInstance(wf, dict)

        crontab_path = os.path.join(BASE_DIR, "scripts", "orangepi-scheduler", "crontab.txt")
        with open(crontab_path, "r", encoding="utf-8") as f:
            crontab_txt = f.read()
        self.assertIn("dispatch.sh referral_promo", crontab_txt)

        dispatch_path = os.path.join(BASE_DIR, "scripts", "orangepi-scheduler", "dispatch.sh")
        with open(dispatch_path, "r", encoding="utf-8") as f:
            dispatch_txt = f.read()
        self.assertIn('referral_promo)', dispatch_txt)
        self.assertIn('SESSION_NAME="Referral Promo"', dispatch_txt)

        readme_path = os.path.join(BASE_DIR, "scripts", "orangepi-scheduler", "README.md")
        with open(readme_path, "r", encoding="utf-8") as f:
            readme_txt = f.read()
        self.assertIn("Referral Promo", readme_txt)


if __name__ == "__main__":
    unittest.main()
