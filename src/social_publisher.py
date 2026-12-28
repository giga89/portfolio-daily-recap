#!/usr/bin/env python3
"""
Social Publisher — Orchestrator
Sends the portfolio recap to all configured social platforms.

Session routing:
  Telegram   → every session (unchanged)
  Twitter/X  → US market close (daily, no monthly limit)
  Bluesky    → US market close (daily)
  LinkedIn   → Weekly recap only (Sat/Sun) — professional format
  Threads    → US market close (daily) — pending Meta restriction fix
  Facebook   → US market close (daily) — pending Meta restriction fix
  Instagram  → US market close (daily) — pending Meta restriction fix

eToro profile + referral link appended to all posts.
"""

import os
from datetime import datetime, timezone

import telegram_sender
import twitter_sender
import bluesky_sender
import linkedin_sender
import threads_sender
import facebook_sender
import instagram_sender
import etoro_sender
import stock_focus_card
import stock_focus_infographic
import analytics_tracker
import story_generator
import ai_news_generator
import etoro_history
import gist_storage


# ── eToro & Hub constants ───────────────────────────────────────────────────────────
PORTFOLIO_HUB_URL = "https://giga89.github.io/portfolio-daily-recap/"
ETORO_PROFILE  = "https://www.etoro.com/people/andrearavalli"
ETORO_REFERRAL = "https://med.etoro.com/B10215_A132099_TClick.aspx"
ETORO_PARTNER_BASE = "https://med.etoro.com/B10215_A132099_TClick.aspx"


def build_tracked_hub_url(platform: str = "telegram", campaign: str = "recap", content: str = None) -> str:
    """Generate tracked GitHub Pages Hub URL with platform UTM parameters."""
    plat = platform.replace(" ", "_").lower()
    camp = campaign.replace(" ", "_").lower()
    url = f"{PORTFOLIO_HUB_URL}?utm_source={plat}&utm_medium=social&utm_campaign={camp}"
    if content:
        url += f"&utm_content={content.replace(' ', '_').lower()[:30]}"
    return url


def build_tracked_etoro_url(platform: str = "telegram", campaign: str = "recap") -> str:
    """Generate tracked eToro partner link with SubAffiliateID for official eToro partner reports."""
    sub_id = f"{platform}_{campaign}".replace(" ", "_").lower()[:30]
    return f"{ETORO_PARTNER_BASE}?SubAffiliateID={sub_id}"


def build_etoro_footer_long(platform: str = "telegram", campaign: str = "recap", content: str = None) -> str:
    hub_url = build_tracked_hub_url(platform, campaign, content)
    partner_url = build_tracked_etoro_url(platform, campaign)
    return (
        "\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 Portfolio Hub, dividends & full analytics:\n{hub_url}\n\n"
        f"👤 Follow & copy my portfolio on eToro:\n{ETORO_PROFILE}\n\n"
        f"🎁 New to eToro? Sign up free (Partner Link):\n{partner_url}"
    )


def build_etoro_footer_short(platform: str = "telegram", campaign: str = "recap") -> str:
    hub_url = build_tracked_hub_url(platform, campaign)
    partner_url = build_tracked_etoro_url(platform, campaign)
    return (
        f"\n\n📊 Hub & Data: {hub_url}\n"
        f"👤 {ETORO_PROFILE}\n"
        f"🎁 {partner_url}"
    )


def _get_daily_promo_footer(platform: str = "telegram", source: str = "recap", session_name: str = "") -> str:
    """Return ETORO_FOOTER_LONG at most ONCE per UTC day per platform."""
    try:
        import daily_promo_guard
        if daily_promo_guard.claim_daily_promo_slot(platform=platform, source=source, session_name=session_name):
            return ETORO_FOOTER_LONG
    except Exception:
        pass
    return ""


ETORO_FOOTER_LONG = build_etoro_footer_long("telegram", "recap")
ETORO_FOOTER_SHORT = build_etoro_footer_short("telegram", "recap")

# Session name constants
SESSION_US_CLOSE                 = "U.S. market close"
SESSION_WEEKLY_SAT               = "Weekly recap (Sat)"
SESSION_WEEKLY_SUN               = "Weekly recap (Sun)"
SESSION_MONTHLY                  = "Monthly recap"
SESSION_MONDAY                   = "Monday decision post"
SESSION_STOCK_FOCUS              = "Stock focus"
SESSION_CRYPTO_RECAP             = "Daily crypto recap"
SESSION_WEEKLY_PORTFOLIO_OUTLOOK = "Weekly portfolio outlook"
SESSION_WEEKLY_MACRO_OUTLOOK     = "Weekly macro outlook"
SESSION_COPY_TRADING             = "Copy trading post"


def _strip_html(text: str) -> str:
    """Remove HTML tags and markdown asterisks used by Telegram (other platforms expect plain text)."""
    import re
    text = re.sub(r"<b>(.*?)</b>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<i>(.*?)</i>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<u>(.*?)</u>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<a[^>]*>(.*?)</a>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    # Remove markdown bold/italic asterisks & underscores (**text**, __text__, *text*)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"__(.*?)__", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\w)\*([^\*\n]+)\*(?!\w)", r"\1", text)
    text = text.replace("**", "")
    return text.strip()


def _make_twitter_post(plain_text: str) -> str:
    """Build a Twitter post (max 280 chars) from the recap."""
    MAX = 270  # reserve 10 for the referral link
    lines = [l for l in plain_text.splitlines() if l.strip()]
    teaser = ""
    for line in lines:
        candidate = (teaser + "\n" + line).strip()
        if len(candidate) > MAX:
            break
        teaser = candidate
    teaser = teaser.strip() or plain_text[:MAX]
    return (teaser + f"\n\n{ETORO_REFERRAL}")[:280]


def _extract_top_performers(plain_text: str, stock_data: dict = None) -> list:
    """Extract top 5 performers from stock_data or fallback to text parsing."""
    if stock_data:
        try:
            # Strictly filter first for active, traded instruments with non-zero change
            active_stocks = [
                (sym, float(d.get("daily_change", 0.0)))
                for sym, d in stock_data.items()
                if d.get("has_traded_today", False)
                and d.get("daily_change") is not None
                and abs(d.get("daily_change", 0.0)) > 1e-4
                and sym not in {"MNODL.L", "NVTKL.L"}
            ]
            active_stocks.sort(key=lambda x: x[1], reverse=True)
            return active_stocks[:5]
        except Exception:
            pass

    # Fallback: parse text
    import re
    pattern = re.compile(r"[^\s]+\s+(\$?\w[\w.]+)\s+([+-]?\d+\.\d+)%")
    performers = []
    for line in plain_text.splitlines():
        m = pattern.search(line)
        if m:
            performers.append((m.group(1).replace("$", ""), float(m.group(2))))
    return performers[:5]


def check_cooldown_and_similarity(session_name: str, min_cooldown_minutes: int = 75) -> tuple[bool, str]:
    """
    Prevent publishing posts too similar or too close in time (< 75 minutes),
    which leads to algorithmic suppression and feed cannibalization on eToro.
    Can be bypassed by setting FORCE_RUN=true.
    """
    if os.environ.get("FORCE_RUN", "false").lower() == "true":
        return True, "FORCE_RUN is enabled, bypassing cooldown check."

    now = datetime.now(timezone.utc)
    last_dt = None
    last_session = ""

    # 1. Check Gist storage
    try:
        last_post_gist = gist_storage.get_last_etoro_post()
        if last_post_gist and last_post_gist.get("created_at"):
            raw_ts = str(last_post_gist["created_at"]).replace("Z", "+00:00")
            last_dt = datetime.fromisoformat(raw_ts)
            last_session = last_post_gist.get("session_name", "")
    except Exception as e:
        print(f"   ⚠️ Error checking Gist last post for cooldown: {e}")

    # 2. Check local analytics database as supplement
    try:
        analytics_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "post_analytics.json")
        if os.path.exists(analytics_file):
            import json
            with open(analytics_file, "r", encoding="utf-8") as f:
                p_data = json.load(f)
                posts = p_data.get("posts", [])
                if posts:
                    latest_p = posts[-1]
                    for p in posts:
                        p_date = p.get("published_at", "")
                        if p_date and p_date > latest_p.get("published_at", ""):
                            latest_p = p
                    pub_str = latest_p.get("published_at")
                    if pub_str:
                        dt = datetime.fromisoformat(str(pub_str).replace("Z", "+00:00"))
                        if last_dt is None or dt > last_dt:
                            last_dt = dt
                            last_session = latest_p.get("session", "")
    except Exception as e:
        print(f"   ⚠️ Error checking local analytics for cooldown: {e}")

    CORE_SCHEDULED_KEYWORDS = [
        "recap",
        "daily",
        "market open",
        "market close",
        "stock focus",
        "crypto",
        "copy trading",
        "outlook",
    ]

    if last_dt:
        elapsed_mins = (now - last_dt).total_seconds() / 60.0
        is_current_core = any(k in session_name.strip().lower() for k in CORE_SCHEDULED_KEYWORDS)
        is_last_core = any(k in str(last_session).strip().lower() for k in CORE_SCHEDULED_KEYWORDS)
        is_same_session = session_name.strip().lower() == str(last_session).strip().lower()

        # 1. Duplicate session guard: never run the exact same session within 3 hours (180m)
        if elapsed_mins < 180 and is_same_session:
            reason = (f"DUPLICATE SESSION GUARD: Session '{session_name}' ran {elapsed_mins:.1f} minutes ago (< 180m). "
                      f"Aborting to avoid duplicate post.")
            return False, reason

        # 2. Core scheduled market sessions (EU Open, US Open, US Close, Daily recap, etc.):
        # Never blocked by auxiliary event posts (e.g. Dividend Announcement, polls, single-stock comments).
        # Only blocked if another core session ran less than 20 minutes ago to prevent rapid multi-dispatch collisions.
        if is_current_core:
            if is_last_core and elapsed_mins < 20:
                reason = (f"COOLDOWN ACTIVE: Previous core session ('{last_session}') was published {elapsed_mins:.1f} minutes ago "
                          f"(minimum interval between distinct core sessions is 20m). Aborting to prevent feed cannibalization.")
                return False, reason
            # Core scheduled session is authorized
            return True, "Cooldown check passed (core scheduled session authorized)."
        else:
            # 3. Auxiliary / event-driven posts (e.g. dividend alerts, community polls) respect the full cooldown interval
            if elapsed_mins < min_cooldown_minutes:
                reason = (f"COOLDOWN ACTIVE: Last post ('{last_session}') was published only {elapsed_mins:.1f} minutes ago "
                          f"(minimum interval is {min_cooldown_minutes}m). Aborting to prevent feed cannibalization.")
                return False, reason

    return True, "Cooldown check passed."


def publish_all(
    recap_file_path: str,
    image_path: str = None,
    pie_chart_path: str = None,
    ai_cover_path: str = None,
    engagement_card_path: str = None,
    data: dict = None,
) -> dict:
    """
    Read the recap and publish to all enabled platforms.

    Args:
        recap_file_path:      Path to recap.txt
        image_path:           Optional path to the performance chart PNG
        pie_chart_path:       Optional path to a pie chart PNG (alternates each session)
        ai_cover_path:        Optional path to the AI/PIL cover image
        engagement_card_path: Optional path to the square engagement question card
        data: {"portfolio_daily": float, "stock_data": dict, "portfolio_weights": dict,
               "portfolio_perf": float, "portfolio_weekly": float}

    Returns:
        dict: {platform: True/False}
    """
    results = {}
    data = data or {}
    portfolio_daily   = data.get("portfolio_daily", 0.0)
    stock_data        = data.get("stock_data", {})
    portfolio_weights = data.get("portfolio_weights", {})
    portfolio_perf    = data.get("portfolio_perf", 0.0)
    portfolio_weekly  = data.get("portfolio_weekly", None)

    market_session = os.environ.get("MARKET_SESSION", "Daily recap")

    # Anti-Spam / Cooldown Guard
    can_publish, cooldown_reason = check_cooldown_and_similarity(market_session, min_cooldown_minutes=75)
    if not can_publish:
        print("\n" + "🛑" * 30)
        print(f"🛑 PUBLISHING BLOCKED BY ANTI-SPAM & COOLDOWN GUARD")
        print(f"   {cooldown_reason}")
        print("   Set FORCE_RUN=true to bypass if this was an intentional manual trigger.")
        print("🛑" * 30 + "\n")
        return {"blocked_by_cooldown": True, "reason": cooldown_reason}
    is_us_close          = SESSION_US_CLOSE.lower() in market_session.lower()
    is_weekly            = any(s.lower() in market_session.lower()
                               for s in [SESSION_WEEKLY_SAT, SESSION_WEEKLY_SUN, "weekly"])
    is_monthly           = SESSION_MONTHLY.lower() in market_session.lower()
    is_monday            = SESSION_MONDAY.lower() in market_session.lower()
    is_stock_focus       = SESSION_STOCK_FOCUS.lower() in market_session.lower()
    is_crypto_recap      = SESSION_CRYPTO_RECAP.lower() in market_session.lower() or "crypto" in market_session.lower()
    is_portfolio_outlook = SESSION_WEEKLY_PORTFOLIO_OUTLOOK.lower() in market_session.lower()
    is_macro_outlook     = SESSION_WEEKLY_MACRO_OUTLOOK.lower() in market_session.lower()
    is_copy_trading      = SESSION_COPY_TRADING.lower() in market_session.lower()

    # ── Special Sessions ──────────────────────────────────────────────────
    if is_monday:
        print("\n" + "=" * 60)
        print(f"📅 MONDAY SESSION — Decision & Empathy Post")
        print("=" * 60)
        results.update(_publish_monday_posts(
            portfolio_perf=portfolio_perf,
            portfolio_weekly=portfolio_weekly,
            portfolio_weights=portfolio_weights,
            pie_chart_path=pie_chart_path,
            engagement_card_path=engagement_card_path,
        ))
        return results

    if is_stock_focus:
        specified_ticker = None
        if ":" in market_session:
            specified_ticker = market_session.split(":", 1)[1].strip()
        print("\n" + "=" * 60)
        print(f"🔍 DAILY SESSION — Single Stock Focus Deep-Dive (Ticker: {specified_ticker or 'Auto-Rotate'})")
        print("=" * 60)
        results.update(_publish_stock_focus_post(specified_ticker))
        return results

    if is_crypto_recap:
        print("\n" + "=" * 60)
        print(f"🪙 DAILY SESSION — Crypto Market & Sentiment Recap")
        print("=" * 60)
        results.update(_publish_crypto_recap_post())
        return results

    if is_portfolio_outlook:
        print("\n" + "=" * 60)
        print(f"📅 SATURDAY SESSION — Weekly Portfolio Outlook")
        print("=" * 60)
        results.update(_publish_weekly_portfolio_outlook(
            engagement_card_path=engagement_card_path,
        ))
        return results

    if is_macro_outlook:
        print("\n" + "=" * 60)
        print(f"🌍 SATURDAY SESSION — Weekly Global Macro Outlook")
        print("=" * 60)
        results.update(_publish_weekly_macro_outlook(
            engagement_card_path=engagement_card_path,
        ))
        return results

    if is_copy_trading:
        print("\n" + "=" * 60)
        print(f"🔁 WEEKLY SESSION — Copy Trading Education Post (Saturday)")
        print("=" * 60)
        results.update(_publish_copy_trading_post(
            portfolio_perf=data.get("portfolio_perf", None),
        ))
        return results

    print("\n" + "=" * 60)
    print(f"🌐 SOCIAL PUBLISHER — Session: '{market_session}'")
    print(f"   → Telegram:          always")
    print(f"   → Twitter / Bluesky: {'✅ YES' if is_us_close else '⏭️  only at US close'}")
    print(f"   → LinkedIn:          {'✅ YES' if is_weekly else '⏭️  only on weekly recap'}")
    print(f"   → Threads/FB/IG:     {'✅ YES' if is_us_close else '⏭️  only at US close'}")
    print(f"   → Pie chart:         {'✅ ' + pie_chart_path if pie_chart_path else '⏭️  not generated'}")
    print("=" * 60)

    # ── Read recap ──────────────────────────────────────────────────
    try:
        with open(recap_file_path, "r", encoding="utf-8") as f:
            full_recap = f.read()
    except Exception as e:
        print(f"❌ Could not read recap file: {e}")
        return results

    plain_recap = _strip_html(full_recap)
    tg_promo_footer = _get_daily_promo_footer(platform="telegram", source="recap", session_name=market_session)
    plain_with_footer = plain_recap + tg_promo_footer
    top_performers = _extract_top_performers(plain_recap, stock_data)

    # ── 1. Telegram (every session) — sends AI cover + recap + charts ──
    print("\n📨 Telegram:")
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        # Send AI cover as primary visual (if available)
        if ai_cover_path and os.path.exists(ai_cover_path):
            try:
                telegram_sender.send_telegram_photo(ai_cover_path, caption="")
                print("   🎨 AI cover image sent to Telegram")
            except Exception as exc:
                print(f"   ⚠️ AI cover send failed: {exc}")

        # Send text recap + performance chart
        ok = telegram_sender.send_recap_to_telegram(recap_file_path, image_path=image_path)
        results["telegram"] = ok
        # Also send pie chart as a separate photo when available
        if pie_chart_path and os.path.exists(pie_chart_path):
            try:
                caption = "📊 Portfolio breakdown — alternating views each session"
                telegram_sender.send_telegram_photo(pie_chart_path, caption=caption)
                print("   🥧 Pie chart sent to Telegram")
            except Exception as exc:
                print(f"   ⚠️ Pie chart send failed: {exc}")
        # Send engagement card to boost interaction
        if ok and engagement_card_path and os.path.exists(engagement_card_path):
            try:
                is_meme = "meme" in os.path.basename(engagement_card_path).lower()
                caption = "🎭 Market Meme of the day" if is_meme else "📊 Top & Flop snapshot"
                telegram_sender.send_telegram_photo(
                    engagement_card_path,
                    caption=caption,
                )
                print(f"   {'🎭 Meme card' if is_meme else '💬 Engagement card'} sent to Telegram")
            except Exception as exc:
                print(f"   ⚠️ Engagement card send failed: {exc}")
    else:
        print("   ⏭️  Not configured.")
        results["telegram"] = False

    # ── 2. Twitter/X (US close — 2-tweet thread) ─────────────────────
    print("\n🐦 Twitter/X:")
    if not is_us_close:
        print(f"   ⏭️  Only at US close.")
        results["twitter"] = False
    elif os.environ.get("TWITTER_API_KEY") and os.environ.get("TWITTER_ACCESS_TOKEN"):
        tweets = twitter_sender.build_twitter_thread(
            portfolio_daily=portfolio_daily,
            top_performers=top_performers,
            session_name=market_session,
            plain_recap=plain_recap,
        )
        ok = twitter_sender.send_twitter_thread(tweets)
        results["twitter"] = ok
    else:
        print("   ⏭️  Not configured.")
        results["twitter"] = False

    # ── 3. Bluesky (US close — 2-post thread with engagement image) ────────────
    print("\n🦋 Bluesky:")
    if not is_us_close:
        print(f"   ⏭️  Only at US close.")
        results["bluesky"] = False
    elif os.environ.get("BLUESKY_HANDLE") and os.environ.get("BLUESKY_APP_PASS"):
        bsky_posts = bluesky_sender.build_bluesky_thread(
            portfolio_daily=portfolio_daily,
            top_performers=top_performers,
            session_name=market_session,
        )
        if engagement_card_path and os.path.exists(engagement_card_path):
            ok = bluesky_sender.send_bluesky_thread_with_image(
                bsky_posts,
                image_path=engagement_card_path,
                image_alt="Portfolio daily performance — lascia un commento!",
            )
        else:
            ok = bluesky_sender.send_bluesky_thread(bsky_posts)
        results["bluesky"] = ok
    else:
        print("   ⏭️  Not configured.")
        results["bluesky"] = False

    # ── 4. LinkedIn (weekly only — professional format) ───────────────
    print("\n💼 LinkedIn:")
    if not is_weekly:
        print(f"   ⏭️  Only on weekly recap.")
        results["linkedin"] = False
    elif os.environ.get("LINKEDIN_ACCESS_TOKEN"):
        ok = linkedin_sender.send_linkedin_post(plain_recap)
        results["linkedin"] = ok
    else:
        print("   ⏭️  Not configured.")
        results["linkedin"] = False

    # ── 5. Threads (US close — pending Meta restriction fix) ──────────
    print("\n📱 Threads:")
    if not is_us_close:
        print(f"   ⏭️  Only at US close.")
        results["threads"] = False
    elif os.environ.get("THREADS_ACCESS_TOKEN") and os.environ.get("THREADS_USER_ID"):
        ok = threads_sender.send_threads_post(plain_with_footer)
        results["threads"] = ok
    else:
        print("   ⏭️  Not configured (pending Meta restriction fix).")
        results["threads"] = False

    # ── 6. Facebook (US close — pending Meta restriction fix) ─────────
    print("\n📘 Facebook:")
    if not is_us_close:
        print(f"   ⏭️  Only at US close.")
        results["facebook"] = False
    elif os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN") and os.environ.get("FACEBOOK_PAGE_ID"):
        ok = facebook_sender.send_facebook_post(plain_with_footer, image_path=image_path)
        results["facebook"] = ok
    else:
        print("   ⏭️  Not configured (pending Meta restriction fix).")
        results["facebook"] = False

    # ── 7. Instagram (US close — Story + carousel) ────────────────────
    print("\n📸 Instagram:")
    if not is_us_close:
        print(f"   ⏭️  Only at US close.")
        results["instagram_story"] = False
        results["instagram_post"] = False
    elif os.environ.get("INSTAGRAM_ACCESS_TOKEN") and os.environ.get("INSTAGRAM_USER_ID"):
        ig = _publish_instagram(
            plain_recap=plain_recap,
            plain_with_footer=plain_with_footer,
            portfolio_daily=portfolio_daily,
            top_performers=top_performers,
            chart_path=image_path,
            market_session=market_session,
        )
        results.update(ig)
    else:
        print("   ⏭️  Not configured (pending Meta restriction fix).")
        results["instagram_story"] = False
        results["instagram_post"] = False

    # ── 8. eToro Social Feed (Every session — with Winners & Losers card) ────
    print("\n🐂 eToro Social Feed:")
    if etoro_sender.etoro_client.is_configured():
        # Always prefer the Winners & Losers (Top & Flop) card as requested
        card_to_upload = engagement_card_path if (engagement_card_path and os.path.exists(engagement_card_path)) else image_path
        etoro_text = etoro_sender.build_etoro_post_text(
            plain_recap=plain_recap,
            portfolio_daily=portfolio_daily,
            top_performers=top_performers,
            session_name=market_session,
        )
        ok = etoro_sender.send_etoro_post(
            text=etoro_text,
            image_path=card_to_upload,
            session_name=market_session,
            stock_data=stock_data,
        )
        results["etoro"] = ok
        if ok:
            real_pid = etoro_sender.LAST_PUBLISHED_POST_ID or f"recap_{market_session.replace(' ', '_').lower()}_{datetime.utcnow().strftime('%Y%m%d_%H%M')}"
            card_is_meme = bool(card_to_upload and "meme" in os.path.basename(card_to_upload).lower())
            analytics_tracker.record_post(
                platform="etoro",
                post_id=real_pid,
                session_name=market_session,
                text=etoro_text,
                image_type="meme_card" if card_is_meme else ("winners_losers_card" if card_to_upload == engagement_card_path else "chart"),
                tickers=[s[0] for s in top_performers] if top_performers else [],
            )
            if etoro_sender.LAST_PUBLISHED_POST_ID:
                try:
                    gist_storage.save_last_etoro_post(
                        post_id=etoro_sender.LAST_PUBLISHED_POST_ID,
                        session_name=market_session,
                        tickers=[s[0] for s in top_performers] if top_performers else [],
                        market_data_summary={"portfolio_daily": portfolio_daily}
                    )
                except Exception as g_err:
                    print(f"⚠️ Failed to save last eToro post to Gist: {g_err}")
    else:
        print("   ⏭️  Not configured (ETORO_USER_KEY missing).")
        results["etoro"] = False

    # Update and regenerate analytics dashboard HTML for GitHub Pages
    try:
        analytics_tracker.update_and_build_dashboard()
    except Exception as exc:
        print(f"⚠️ Analytics dashboard update warning: {exc}")

    # ── Summary ──────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("📊 SOCIAL PUBLISH SUMMARY:")
    for platform, success in results.items():
        icon = "✅" if success else "❌"
        print(f"   {icon} {platform.replace('_', ' ').capitalize()}")
    print("=" * 60 + "\n")

    return results


def _publish_monday_posts(
    portfolio_perf: float,
    portfolio_weekly: float = None,
    portfolio_weights: dict = None,
    pie_chart_path: str = None,
    engagement_card_path: str = None,
) -> dict:
    """
    Generate and send Monday decision + empathy posts to Telegram.
    Also sends the current pie chart.

    Returns:
        dict: {platform: True/False}
    """
    results = {}

    if not (os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        print("   ⏭️  Telegram not configured.")
        results["telegram_decision"] = False
        results["telegram_empathy"] = False
        return results

    # Load eToro history for context
    history = etoro_history.get_history_from_gist()
    history_stats_text  = etoro_history.get_stats_summary_text(history)
    recent_closes_text  = etoro_history.get_recent_closes_text(history, days=30)

    # 1. Decision post
    print("\n📋 Generating decision post...")
    decision_text = ai_news_generator.generate_decision_post(
        recent_closes_text=recent_closes_text,
        current_weights=portfolio_weights,
        history_stats_text=history_stats_text,
    )
    if decision_text:
        header = "<b>📋 DECISION OF THE WEEK</b>\n\n"
        footer = _get_daily_promo_footer(platform="telegram", source="decision", session_name="Monday decision post")
        full_msg = header + decision_text + footer
        ok = telegram_sender.send_telegram_message(full_msg[:4096])
        results["telegram_decision"] = ok
        print(f"   {'✅' if ok else '❌'} Decision post sent")
    else:
        print("   ⚠️  Decision post generation failed")
        results["telegram_decision"] = False

    # 2. Empathy post
    print("\n💬 Generating empathy post...")
    empathy_text = ai_news_generator.generate_empathy_post(
        portfolio_perf=portfolio_perf,
        weekly_perf=portfolio_weekly,
        history_stats_text=history_stats_text,
    )
    if empathy_text:
        header = "<b>💬 A NOTE TO COPIERS</b>\n\n"
        footer = _get_daily_promo_footer(platform="telegram", source="empathy", session_name="Monday empathy post")
        full_msg = header + empathy_text + footer
        ok = telegram_sender.send_telegram_message(full_msg[:4096])
        results["telegram_empathy"] = ok
        print(f"   {'✅' if ok else '❌'} Empathy post sent")
    else:
        print("   ⚠️  Empathy post generation failed")
        results["telegram_empathy"] = False

    # 3. eToro Social Feed for Empathy Post
    print("\n🐂 eToro Social Feed (Empathy Post):")
    if etoro_sender.etoro_client.is_configured() and empathy_text:
        card_to_upload = engagement_card_path if (engagement_card_path and os.path.exists(engagement_card_path)) else ("output/winners_losers.png" if os.path.exists("output/winners_losers.png") else None)
        ok_etoro = etoro_sender.send_etoro_post(
            text=empathy_text,
            image_path=card_to_upload,
        )
        results["etoro_empathy"] = ok_etoro
        if ok_etoro:
            card_is_meme = bool(card_to_upload and "meme" in os.path.basename(card_to_upload).lower())
            analytics_tracker.record_post(
                platform="etoro",
                post_id=f"empathy_{datetime.utcnow().strftime('%Y%m%d_%H%M')}",
                session_name="Monday decision / Empathy",
                text=empathy_text,
                image_type="meme_card" if card_is_meme else "winners_losers_card",
            )
    else:
        results["etoro_empathy"] = False

    # 4. Pie chart (if available)
    if pie_chart_path and os.path.exists(pie_chart_path):
        try:
            caption = "📊 Come è composto il portfolio questa settimana — aggiornato in tempo reale da eToro."
            telegram_sender.send_telegram_photo(pie_chart_path, caption=caption)
            results["telegram_pie_chart"] = True
            print("   ✅ Pie chart sent to Telegram")
        except Exception as exc:
            print(f"   ⚠️  Pie chart send failed: {exc}")
            results["telegram_pie_chart"] = False

    return results


def _publish_instagram(
    plain_recap, plain_with_footer, portfolio_daily,
    top_performers, chart_path, market_session
) -> dict:
    """Handle Instagram Story + carousel post."""
    results = {}

    story_path = None
    try:
        story_path = story_generator.generate_story_image(
            portfolio_daily=portfolio_daily,
            top_performers=top_performers,
            output_path="output/ig_story.png",
        )
    except Exception as e:
        print(f"   ❌ Story generation error: {e}")

    post_image_path = None
    try:
        post_image_path = story_generator.generate_post_image(
            portfolio_daily=portfolio_daily,
            top_performers=top_performers,
            session_name=market_session,
            output_path="output/ig_post.png",
        )
    except Exception as e:
        print(f"   ❌ Post image generation error: {e}")

    results["instagram_story"] = (
        instagram_sender.send_instagram_story(story_path)
        if story_path else False
    )

    carousel_images = [p for p in [post_image_path, chart_path]
                       if p and os.path.exists(p)]
    ig_caption = plain_with_footer[:2197] + "..." \
        if len(plain_with_footer) > 2200 else plain_with_footer

    if len(carousel_images) >= 2:
        results["instagram_post"] = instagram_sender.send_instagram_carousel(
            carousel_images, ig_caption)
    elif len(carousel_images) == 1:
        results["instagram_post"] = instagram_sender.send_instagram_post(
            ig_caption, image_path=carousel_images[0])
    else:
        print("   ⚠️  No images — Instagram post skipped.")
        results["instagram_post"] = False

    return results


# ── Artifact Saving & Special Session Publishers ──────────────────────────────

def _save_post_to_artifacts(filename: str, title: str, content: str):
    """
    Save generated post content into output/ and the AGY conversation artifacts folder.
    """
    os.makedirs("output", exist_ok=True)
    out_path = os.path.join("output", filename)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"💾 Saved post to {out_path}")

    # Also attempt to copy to conversation artifacts directory if explicitly configured
    brain_dir = os.environ.get("CONVERSATION_ARTIFACTS_DIR")
    if brain_dir and os.path.isdir(brain_dir):
        art_dir = os.path.join(brain_dir, "generated_posts")
        os.makedirs(art_dir, exist_ok=True)
        art_path = os.path.join(art_dir, filename)
        with open(art_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"📦 Saved post artifact to {art_path}")


def _publish_stock_focus_post(ticker: str = None) -> dict:
    """Publish Daily Stock Focus post to Telegram & eToro with 16:9 Stock Focus Card."""
    results = {}
    stock_focus_res = ai_news_generator.generate_stock_focus_post(ticker)
    if not stock_focus_res or not isinstance(stock_focus_res, (tuple, list)) or len(stock_focus_res) < 2:
        print("⚠️ Stock focus generation returned invalid result, skipping publish.")
        return {"telegram_stock_focus": False, "etoro_stock_focus": False}

    ticker_sym, post_text = stock_focus_res
    if not post_text:
        print("⚠️ Stock focus post text empty, skipping publish.")
        return {"telegram_stock_focus": False, "etoro_stock_focus": False}

    try:
        from post_verifier import verify_post_deterministic
        is_clean, issues, post_text = verify_post_deterministic(post_text, primary_ticker=ticker_sym)
        if not is_clean:
            print(f"🛑 Stock focus post blocked from publishing: {issues}")
            return {"telegram_stock_focus": False, "etoro_stock_focus": False}
    except Exception as v_err:
        print(f"⚠️ Verifier check warning: {v_err}")

    full_text = post_text + _get_daily_promo_footer(platform="telegram", source="stock_focus", session_name="Stock focus")
    _save_post_to_artifacts(f"stock_focus_{ticker_sym}.txt", f"Stock Focus - {ticker_sym}", full_text)

    # 1. Generate High-End Investor Infographic (Hitachi Style)
    card_path = f"output/infographic_{ticker_sym}.png"
    try:
        card_path = stock_focus_infographic.generate_stock_infographic(
            ticker=ticker_sym,
            output_path=card_path,
        )
    except Exception as exc:
        print(f"⚠️ Infographic generation warning: {exc}")
        # Fallback to stock_focus_card if needed
        try:
            from portfolio_manager import load_config
            config = load_config()
            comp_name = config.get("tickers", {}).get(ticker_sym, [None, ticker_sym])[1]
            card_path = stock_focus_card.generate_stock_focus_card(
                ticker=ticker_sym,
                company_name=comp_name,
                output_path=f"output/stock_focus_{ticker_sym}.png",
            )
        except Exception:
            card_path = None

    # 2. eToro Social Feed
    print("\n🐂 eToro Social Feed (Stock Focus):")
    if etoro_sender.etoro_client.is_configured():
        ok_etoro = etoro_sender.send_etoro_post(
            text=post_text,
            image_path=card_path if (card_path and os.path.exists(card_path)) else None,
        )
        results["etoro_stock_focus"] = ok_etoro
        if ok_etoro:
            real_pid = etoro_sender.LAST_PUBLISHED_POST_ID or f"focus_{ticker_sym}_{datetime.utcnow().strftime('%Y%m%d_%H%M')}"
            analytics_tracker.record_post(
                platform="etoro",
                post_id=real_pid,
                session_name="Stock focus",
                text=post_text,
                image_type="stock_focus_card",
                tickers=[ticker_sym],
            )
            if etoro_sender.LAST_PUBLISHED_POST_ID:
                try:
                    gist_storage.save_last_etoro_post(
                        post_id=etoro_sender.LAST_PUBLISHED_POST_ID,
                        session_name="Stock focus",
                        tickers=[ticker_sym],
                    )
                    gist_storage.save_stock_focus_post_id(
                        ticker=ticker_sym,
                        post_id=etoro_sender.LAST_PUBLISHED_POST_ID,
                        title=f"Stock Focus: ${ticker_sym}",
                    )
                except Exception as e:
                    print(f"⚠️ Gist stock focus save warning: {e}")
    else:
        print("   ⏭️  eToro not configured.")
        results["etoro_stock_focus"] = False

    # 3. Telegram send
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        try:
            telegram_sender.send_telegram_message(full_text)
            if card_path and os.path.exists(card_path):
                telegram_sender.send_telegram_photo(card_path, caption=f"🔍 Stock Focus: ${ticker_sym}")
            print(f"✅ Stock Focus post for {ticker_sym} published to Telegram")
            results["telegram_stock_focus"] = True
        except Exception as e:
            print(f"❌ Telegram send failed for Stock Focus: {e}")
            results["telegram_stock_focus"] = False
    else:
        print("   ⏭️  Telegram not configured.")
        results["telegram_stock_focus"] = False

    # 4. Bluesky send (FinSky Asset Deep Dive thread with Infographic)
    if os.environ.get("BLUESKY_HANDLE") and os.environ.get("BLUESKY_APP_PASS"):
        try:
            from portfolio_manager import load_config
            cfg = load_config()
            comp_name = cfg.get("tickers", {}).get(ticker_sym, [None, ticker_sym])[1]
            bsky_posts = bluesky_sender.build_bluesky_stock_focus_thread(
                ticker=ticker_sym,
                company_name=comp_name,
                thesis=post_text[:150],
            )
            if card_path and os.path.exists(card_path):
                ok_bsky = bluesky_sender.send_bluesky_thread_with_image(
                    bsky_posts,
                    image_path=card_path,
                    image_alt=f"Stock Focus Deep Dive - ${ticker_sym}",
                )
            else:
                ok_bsky = bluesky_sender.send_bluesky_thread(bsky_posts)
            results["bluesky_stock_focus"] = ok_bsky
            print(f"   {'✅' if ok_bsky else '❌'} Stock Focus sent to Bluesky (#FinSky)")
        except Exception as exc:
            print(f"   ⚠️ Bluesky stock focus send failed: {exc}")
            results["bluesky_stock_focus"] = False

    try:
        analytics_tracker.update_and_build_dashboard()
    except Exception:
        pass

    return results


def _publish_weekly_portfolio_outlook(engagement_card_path: str = None) -> dict:
    """Publish Saturday Portfolio Outlook post to Telegram and eToro."""
    results = {}
    post_text = ai_news_generator.generate_weekly_portfolio_outlook()
    if not post_text:
        print("⚠️ Weekly portfolio outlook post text empty, skipping publish.")
        return {"telegram_portfolio_outlook": False, "etoro_portfolio_outlook": False}

    full_text = post_text + _get_daily_promo_footer(platform="telegram", source="portfolio_outlook", session_name="Weekly portfolio outlook")
    _save_post_to_artifacts("weekly_portfolio_outlook.txt", "Weekly Portfolio Outlook", full_text)

    # eToro send with Meme / Winners & Losers card if available
    if etoro_sender.etoro_client.is_configured():
        card_to_upload = engagement_card_path if (engagement_card_path and os.path.exists(engagement_card_path)) else ("output/winners_losers.png" if os.path.exists("output/winners_losers.png") else None)
        ok_etoro = etoro_sender.send_etoro_post(
            text=post_text,
            image_path=card_to_upload,
        )
        results["etoro_portfolio_outlook"] = ok_etoro
        if ok_etoro:
            card_is_meme = bool(card_to_upload and "meme" in os.path.basename(card_to_upload).lower())
            analytics_tracker.record_post(
                platform="etoro",
                post_id=f"outlook_{datetime.utcnow().strftime('%Y%m%d_%H%M')}",
                session_name="Weekly portfolio outlook",
                text=post_text,
                image_type="meme_card" if card_is_meme else "winners_losers_card",
            )
    else:
        results["etoro_portfolio_outlook"] = False

    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        try:
            telegram_sender.send_telegram_message(full_text)
            print("✅ Weekly Portfolio Outlook published to Telegram")
            results["telegram_portfolio_outlook"] = True
        except Exception as e:
            print(f"❌ Telegram send failed for Portfolio Outlook: {e}")
            results["telegram_portfolio_outlook"] = False
    else:
        print("   ⏭️  Telegram not configured.")
        results["telegram_portfolio_outlook"] = False

    return results


def _publish_weekly_macro_outlook(engagement_card_path: str = None) -> dict:
    """Publish Saturday Global Macro Outlook post to Telegram and eToro."""
    results = {}
    post_text = ai_news_generator.generate_weekly_macro_outlook()
    if not post_text:
        print("⚠️ Weekly macro outlook post text empty, skipping publish.")
        return {"telegram_macro_outlook": False, "etoro_macro_outlook": False}

    full_text = post_text + _get_daily_promo_footer(platform="telegram", source="macro_outlook", session_name="Weekly macro outlook")
    _save_post_to_artifacts("weekly_macro_outlook.txt", "Weekly Macro Outlook", full_text)

    # eToro send
    if etoro_sender.etoro_client.is_configured():
        card_to_upload = engagement_card_path if (engagement_card_path and os.path.exists(engagement_card_path)) else ("output/winners_losers.png" if os.path.exists("output/winners_losers.png") else None)
        ok_etoro = etoro_sender.send_etoro_post(
            text=post_text,
            image_path=card_to_upload,
        )
        results["etoro_macro_outlook"] = ok_etoro
        if ok_etoro:
            card_is_meme = bool(card_to_upload and "meme" in os.path.basename(card_to_upload).lower())
            analytics_tracker.record_post(
                platform="etoro",
                post_id=f"macro_{datetime.utcnow().strftime('%Y%m%d_%H%M')}",
                session_name="Weekly macro outlook",
                text=post_text,
                image_type="meme_card" if card_is_meme else "winners_losers_card",
            )
    else:
        results["etoro_macro_outlook"] = False

    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        try:
            telegram_sender.send_telegram_message(full_text)
            print("✅ Weekly Global Macro Outlook published to Telegram")
            results["telegram_macro_outlook"] = True
        except Exception as e:
            print(f"❌ Telegram send failed for Macro Outlook: {e}")
            results["telegram_macro_outlook"] = False
    else:
        print("   ⏭️  Telegram not configured.")
        results["telegram_macro_outlook"] = False

    return results


def _publish_crypto_recap_post() -> dict:
    """Publish Daily Crypto Recap post to eToro & Telegram with 16:9 Crypto Card."""
    import crypto_fetcher
    import crypto_card_generator

    results = {}
    crypto_data = crypto_fetcher.fetch_crypto_daily_data()
    title, post_text = ai_news_generator.generate_crypto_daily_post(crypto_data)
    if not post_text:
        print("⚠️ Crypto post text empty, skipping publish.")
        return {"telegram_crypto_recap": False, "etoro_crypto_recap": False}

    full_text = post_text + _get_daily_promo_footer(platform="telegram", source="crypto_recap", session_name="Daily crypto recap")
    _save_post_to_artifacts("crypto_daily_recap.txt", "Crypto Daily Recap", full_text)

    # 1. Generate 16:9 Crypto Card
    card_path = "output/crypto_recap.png"
    try:
        card_path = crypto_card_generator.generate_crypto_card(crypto_data, card_path)
    except Exception as exc:
        print(f"⚠️ Crypto card generation warning: {exc}")
        card_path = None

    # 2. eToro Social Feed
    print("\n🐂 eToro Social Feed (Crypto Daily Recap):")
    if etoro_sender.etoro_client.is_configured():
        ok_etoro = etoro_sender.send_etoro_post(
            text=post_text,
            image_path=card_path if (card_path and os.path.exists(card_path)) else None,
        )
        results["etoro_crypto_recap"] = ok_etoro
        if ok_etoro:
            real_pid = etoro_sender.LAST_PUBLISHED_POST_ID or f"crypto_{datetime.utcnow().strftime('%Y%m%d_%H%M')}"
            analytics_tracker.record_post(
                platform="etoro",
                post_id=real_pid,
                session_name="Daily crypto recap",
                text=post_text,
                image_type="crypto_card",
                tickers=["BTC", "ETH", "SOL", "TRX"],
            )
            if etoro_sender.LAST_PUBLISHED_POST_ID:
                try:
                    gist_storage.save_last_etoro_post(
                        post_id=etoro_sender.LAST_PUBLISHED_POST_ID,
                        session_name="Daily crypto recap",
                        tickers=["BTC", "ETH", "SOL", "TRX"],
                    )
                except Exception:
                    pass
    else:
        print("   ⏭️  eToro not configured.")
        results["etoro_crypto_recap"] = False

    # 3. Telegram
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        try:
            telegram_sender.send_telegram_message(full_text)
            if card_path and os.path.exists(card_path):
                telegram_sender.send_telegram_photo(card_path, caption="⚡ Flash Crypto del Giorno & Sentiment 🪙")
            print("✅ Crypto Daily Recap post published to Telegram")
            results["telegram_crypto_recap"] = True
        except Exception as e:
            print(f"❌ Telegram send failed for Crypto Recap: {e}")
            results["telegram_crypto_recap"] = False
    else:
        print("   ⏭️  Telegram not configured.")
        results["telegram_crypto_recap"] = False

    try:
        analytics_tracker.update_and_build_dashboard()
    except Exception:
        pass

    return results


def _publish_copy_trading_post(portfolio_perf: float = None) -> dict:
    """
    Generate and publish a weekly Copy Trading education + persuasion post (Saturday).
    Fetches real eToro history (P&L, win rate, monthly gains) and sends to
    eToro Social Feed, Telegram, Bluesky, and Twitter/X.

    Returns:
        dict: {platform: True/False}
    """
    results = {}

    # Load real eToro history for credibility data
    history = etoro_history.get_history_from_gist()
    history_stats_text = etoro_history.get_stats_summary_text(history)

    # Try to fetch monthly gain history and live trader rankings/copiers from official eToro API
    gain_history = None
    rankings_data = None
    try:
        import etoro_client as _ec
        import etoro_gain_guard as _egg
        if _ec.is_configured():
            gain_history = _ec.fetch_gain_history(granularity="monthly")
            if gain_history:
                gain_history, sanitized, s_reason = _egg.sanitize_gain_history_entries(
                    gain_history,
                    date_key="date",
                )
                if sanitized:
                    print(f"WARNING: Sanitized gain_history for copy trading post: {s_reason}")
            rankings_data = _ec.fetch_trader_rankings(period="CurrYear")
            if rankings_data and "gain" in rankings_data:
                rk_gain_pct = float(rankings_data["gain"]) * 100.0
                is_bad, bad_reason = _egg.is_etoro_gain_anomalous(
                    rk_gain_pct,
                    period="CurrYear",
                    allow_network=True,
                )
                if is_bad:
                    print(f"WARNING: Anomalous rankings gain in copy trading post ({rk_gain_pct:+.2f}%): {bad_reason}")
                    clean_ytd = None
                    if gain_history:
                        from datetime import datetime as _dt
                        curr_y_str = str(_dt.utcnow().year)
                        comp = 1.0
                        has_m = False
                        for entry in gain_history:
                            d_str = str(entry.get("date") or entry.get("start") or "")
                            if d_str.startswith(curr_y_str):
                                comp *= 1.0 + float(entry.get("gain", 0.0)) / 100.0
                                has_m = True
                        if has_m:
                            clean_ytd = round((comp - 1.0) * 100.0, 2)
                    if clean_ytd is None:
                        import finance_fetcher as _ff
                        clean_ytd = _ff.fetch_portfolio_ytd_from_etoro()
                    if clean_ytd is not None:
                        rankings_data = dict(rankings_data)
                        rankings_data["gain"] = clean_ytd / 100.0
    except Exception as exc:
        print(f"⚠️  Could not fetch live eToro data for copy trading post: {exc}")

    # Generate post text with live copiers, AUM, risk score and performance
    print("\n✍️  Generating Copy Trading post with live eToro copier & performance stats...")
    post_text = ai_news_generator.generate_copy_trading_post(
        history_stats_text=history_stats_text,
        gain_history=gain_history,
        portfolio_perf=portfolio_perf,
        rankings_data=rankings_data,
    )

    if not post_text:
        print("⚠️  Copy trading post generation returned empty text.")
        results["etoro_copy_trading"] = False
        results["telegram_copy_trading"] = False
        return results

    # Ensure prominent cashtags for eToro feeds (strictly capped at 4, NO # hashtags)
    core_cashtags = ["$PLTR", "$NVDA", "$MSFT", "$AMZN"]
    tag_suffix = ""
    if not any(tag.lower() in post_text.lower() for tag in core_cashtags):
        tag_suffix += "\n\n📌 " + " ".join(core_cashtags)

    if tag_suffix:
        post_text = post_text.strip() + tag_suffix

    tg_footer = _get_daily_promo_footer(platform="telegram", source="copy_trading", session_name="Copy trading post")
    full_text = post_text + tg_footer
    _save_post_to_artifacts("copy_trading_post.txt", "Copy Trading Post", full_text)

    # Generate dedicated Copy Trading visual card with live eToro metrics & rotation
    visual_path = None
    try:
        import copy_trading_card
        visual_path = copy_trading_card.generate_copy_card_auto(
            rankings_data=rankings_data,
            portfolio_perf=portfolio_perf,
            output_path="output/copy_trading_card.png",
        )
        print(f"   🖼️  Generated dedicated Copy Trading Card: {visual_path}")
    except Exception as exc:
        print(f"   ⚠️  Could not generate dedicated copy trading card: {exc}")
        for candidate in ["output/winners_losers.png", "output/pie_chart.png"]:
            if os.path.exists(candidate):
                visual_path = candidate
                break

    # 1. eToro Social Feed
    print("\n🐂 eToro Social Feed (Copy Trading Post):")
    if etoro_sender.etoro_client.is_configured():
        ok_etoro = etoro_sender.send_etoro_post(
            text=post_text,
            image_path=visual_path,
        )
        results["etoro_copy_trading"] = ok_etoro
        if ok_etoro:
            real_pid = etoro_sender.LAST_PUBLISHED_POST_ID or f"copytrading_{datetime.utcnow().strftime('%Y%m%d_%H%M')}"
            analytics_tracker.record_post(
                platform="etoro",
                post_id=real_pid,
                session_name="Copy trading post",
                text=post_text,
                image_type="copy_trading_card",
                tickers=["PLTR", "NVDA", "CCJ", "MSFT", "AMZN", "SX7PEX.DE", "TSM"],
            )
            if etoro_sender.LAST_PUBLISHED_POST_ID:
                try:
                    gist_storage.save_last_etoro_post(
                        post_id=etoro_sender.LAST_PUBLISHED_POST_ID,
                        session_name="Copy trading post",
                        tickers=["PLTR", "NVDA", "CCJ", "MSFT", "AMZN", "SX7PEX.DE", "TSM"],
                    )
                except Exception:
                    pass
            print("   ✅ Copy trading post sent to eToro")
    else:
        print("   ⏭️  eToro not configured.")
        results["etoro_copy_trading"] = False

    # 2. Telegram
    print("\n📨 Telegram (Copy Trading Post):")
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        try:
            header = "<b>🔁 COPY TRADING — MY PORTFOLIO ON ETORO</b>\n\n"
            full_tg_text = (header + post_text + tg_footer)
            telegram_sender.send_telegram_message(full_tg_text[:4096])
            if visual_path and os.path.exists(visual_path):
                telegram_sender.send_telegram_photo(visual_path, caption="📊 Copy Trading Strategy Card")
            print("   ✅ Copy trading post sent to Telegram")
            results["telegram_copy_trading"] = True
        except Exception as exc:
            print(f"   ❌ Telegram send failed: {exc}")
            results["telegram_copy_trading"] = False
    else:
        print("   ⏭️  Telegram not configured.")
        results["telegram_copy_trading"] = False

    # 3. Bluesky (Copy Trading Educational Thread in English)
    if os.environ.get("BLUESKY_HANDLE") and os.environ.get("BLUESKY_APP_PASS"):
        try:
            bsky_posts = bluesky_sender.build_bluesky_copy_trading_thread(
                portfolio_perf=portfolio_perf,
                rankings_data=rankings_data,
                gain_history=gain_history,
            )
            if visual_path and os.path.exists(visual_path):
                ok_bsky = bluesky_sender.send_bluesky_thread_with_image(
                    bsky_posts,
                    image_path=visual_path,
                    image_alt="Andrea Ravalli - eToro Copy Trading Portfolio",
                )
            else:
                ok_bsky = bluesky_sender.send_bluesky_thread(bsky_posts)
            results["bluesky_copy_trading"] = ok_bsky
            print(f"   {'✅' if ok_bsky else '❌'} Copy trading thread sent to Bluesky (#FinSky)")
        except Exception as exc:
            print(f"   ⚠️ Bluesky copy trading send failed: {exc}")
            results["bluesky_copy_trading"] = False

    # 4. Twitter / X (Copy Trading Educational Thread)
    if os.environ.get("TWITTER_API_KEY") and os.environ.get("TWITTER_ACCESS_TOKEN"):
        try:
            tweets = twitter_sender.build_twitter_copy_trading_thread(
                portfolio_perf=portfolio_perf,
                rankings_data=rankings_data,
                gain_history=gain_history,
            )
            ok_tw = twitter_sender.send_twitter_thread(tweets)
            results["twitter_copy_trading"] = ok_tw
            print(f"   {'✅' if ok_tw else '❌'} Copy trading thread sent to Twitter/X")
        except Exception as exc:
            print(f"   ⚠️ Twitter copy trading send failed: {exc}")
            results["twitter_copy_trading"] = False

    try:
        analytics_tracker.update_and_build_dashboard()
    except Exception:
        pass

    return results
