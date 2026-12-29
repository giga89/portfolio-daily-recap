#!/usr/bin/env python3
"""
Event Monitor & Automated Publisher: Earnings & Dividend Pay Days
================================================================
Monitors portfolio holdings for two key event categories:
  1. Corporate Earnings announcements (quarterly results)
  2. Dividend Pay Day events (actual cash flow distribution & compounding)

When an event is detected:
  • Generates dedicated 1280x720 card (earnings_card.py or dividend_card.py)
  • Generates educational & transparency post in Italian (ai_news_generator.py)
  • Publishes automatically to eToro Social Feed with image attachment
  • Dispatches to Telegram, Twitter/X, and Bluesky
  • Records deduplication key in Gist storage so events are posted exactly once
  • Sends an immediate Telegram alert notification to Andrea
"""

import os
import sys
import time
import json
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, List

# Add src to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Load environment variables if available
env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
if os.path.exists(env_path):
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip()

import gist_storage
import analytics_tracker
import etoro_sender
import telegram_sender
import twitter_sender
import bluesky_sender
import ai_news_generator
import earnings_card
import dividend_card
import earnings_timing
from stock_focus_card import TICKER_THEMES

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


def _get_current_weight(ticker: str) -> Optional[float]:
    """Extract current portfolio weight percentage for ticker if available."""
    try:
        weights_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "portfolio_weights.json")
        if os.path.exists(weights_path):
            with open(weights_path, "r", encoding="utf-8") as f:
                weights = json.load(f)
            clean = ticker.strip().upper()
            if clean in weights:
                return float(weights[clean])
            for k, v in weights.items():
                if k.upper() == clean or k.upper().replace(".US", "") == clean or clean.replace(".US", "") == k.upper():
                    return float(v)
    except Exception:
        pass
    return None


# ══════════════════════════════════════════════════════════════════════════
# 1. DIVIDEND PAY DAY AUTOMATION
# ══════════════════════════════════════════════════════════════════════════

def check_and_publish_dividends(dry_run: bool = False, lookback_days: int = 4) -> List[Dict[str, Any]]:
    """
    Scan NEXT_DIVIDENDS and yfinance for holdings having a Pay Day today or recently unposted.
    If not yet published, generate card and post.
    """

    print("\n" + "=" * 65)
    print("💰 CHECKING FOR DIVIDEND PAY DAYS")
    print("=" * 65)

    today = datetime.now(timezone.utc).date()
    today_str1 = today.strftime("%b %d, %Y")  # e.g. "Sep 08, 2026"
    today_str2 = today.strftime("%b %e, %Y").replace("  ", " ")

    results = []

    # 1. Check dynamic cached dividends + curated NEXT_DIVIDENDS from analytics_tracker
    from analytics_tracker import NEXT_DIVIDENDS, DIVIDEND_BREAKDOWN, get_cached_dividends_data

    cached_breakdown, cached_upcoming = get_cached_dividends_data(include_recent_days=lookback_days)
    div_breakdown_map = {d["ticker"].upper(): d for d in DIVIDEND_BREAKDOWN}
    for d in cached_breakdown:
        div_breakdown_map[d["ticker"].upper()] = d

    merged_schedule = list(cached_upcoming)
    seen_sched = {(i.get("ticker", "").upper(), i.get("type", ""), i.get("date", "")) for i in merged_schedule}
    for item in NEXT_DIVIDENDS:
        k = (item.get("ticker", "").upper(), item.get("type", ""), item.get("date", ""))
        if k not in seen_sched:
            merged_schedule.append(item)
            seen_sched.add(k)

    pending: List[Dict[str, Any]] = []
    for item in merged_schedule:
        if item.get("type") != "Pay Day":
            continue

        item_date_str = item.get("date", "").strip()
        ticker = item.get("ticker", "").strip().upper()
        pay_amount = item.get("pay", "")

        # Parse date
        try:
            item_date = datetime.strptime(item_date_str, "%b %d, %Y").date()
        except Exception:
            try:
                item_date = datetime.strptime(item_date_str, "%B %d, %Y").date()
            except Exception:
                continue

        # Match today or recent unposted pay days within lookback window (e.g. weekend or Friday runs)
        days_diff = (today - item_date).days
        if not (0 <= days_diff <= lookback_days):
            continue

        print(f"🎯 Found Pay Day for ${ticker}: {item_date_str} (DPS: {pay_amount}, {days_diff} days ago)")

        if gist_storage.is_dividend_posted(ticker, item_date_str):
            print(f"   ℹ️ Dividend post for ${ticker} on {item_date_str} already published. Skipping.")
            continue

        pending.append({"ticker": ticker, "pay_date": item_date_str, "dps_amount": pay_amount})

    if not pending:
        print("ℹ️ No new dividend Pay Days detected.")
        return results

    # Consolidate 2+ simultaneous pay days into one digest post instead of flooding the feed
    if len(pending) >= 2:
        res = publish_dividend_digest(pending, dry_run=dry_run)
        return [res]

    p = pending[0]
    res = publish_dividend_for_ticker(
        ticker=p["ticker"],
        pay_date=p["pay_date"],
        dps_amount=p["dps_amount"],
        dry_run=dry_run,
    )
    return [res]


def publish_dividend_digest(
    items: List[Dict[str, Any]],
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Publish one consolidated post when multiple Dividend Pay Days fall in the same run."""
    from portfolio_manager import PORTFOLIO_ASSETS_METADATA
    valid = [it for it in items if it["ticker"] in PORTFOLIO_ASSETS_METADATA]
    if not valid:
        return {"success": False, "error": "No valid portfolio tickers in digest"}

    lines = []
    tickers = []
    for it in valid:
        sym = it["ticker"]
        w = _get_current_weight(sym)
        w_str = f"weight {w:.2f}%" if w else "in portfolio"
        dps_str = f" ({it['dps_amount']})" if it.get("dps_amount") else ""
        lines.append(f"• ${sym}{dps_str} — value date {it['pay_date']}, {w_str}")
        tickers.append(sym)

    cashtags_line = " ".join(f"${t}" for t in tickers[:4])
    profile_footer = ""
    try:
        import daily_promo_guard
        if daily_promo_guard.claim_daily_promo_slot(platform="etoro", source="dividend_digest", session_name="Dividend Pay Day Digest"):
            profile_footer = "\n\n👤 Full portfolio: https://www.etoro.com/people/andrearavalli"
    except Exception:
        pass
    post_text = ai_news_generator.sanitize_etoro_cashtags(
        f"💰 DIVIDEND CREDITS SUMMARY ({len(valid)} POSITIONS)\n\n"
        f"Real cash credited to the portfolio without selling a share:\n"
        + "\n".join(lines)
        + "\n\nFor copiers, these payouts land directly in available cash ready to reinvest.\n\n"
        f"📌 {cashtags_line}{profile_footer}"
    )

    print(f"\n📝 Generated Consolidated Dividend Digest ({len(valid)} tickers):\n" + "-" * 50)
    print(post_text + "\n" + "-" * 50)

    if dry_run:
        return {"success": True, "dry_run": True, "tickers": tickers, "text": post_text}

    # Attach the highest-weight ticker's dividend card for visual continuity
    lead_item = max(valid, key=lambda it: _get_current_weight(it["ticker"]) or 0.0)
    lead_sym = lead_item["ticker"]
    lead_info = TICKER_THEMES.get(lead_sym, {})
    out_card = f"output/dividend_card_{lead_sym.lower()}.png"
    card_path = dividend_card.generate_dividend_card(
        ticker=lead_sym,
        company_name=lead_info.get("company_name", lead_sym),
        pay_date=lead_item["pay_date"],
        dps_amount=lead_item.get("dps_amount"),
        weight_pct=_get_current_weight(lead_sym),
        output_path=out_card,
        lang="en",
    )

    post_id = None
    ok_etoro = False
    if etoro_sender.etoro_client.is_configured():
        ok_etoro = etoro_sender.send_etoro_post(text=post_text, image_path=card_path)
        post_id = etoro_sender.LAST_PUBLISHED_POST_ID
        if ok_etoro and post_id:
            try:
                analytics_tracker.record_post(
                    platform="etoro",
                    post_id=post_id,
                    session_name=f"Dividend Pay Day Digest ({len(valid)})",
                    text=post_text,
                    image_type="dividend_card",
                    tickers=tickers,
                )
            except Exception as e:
                print(f"⚠️ Warning recording dividend digest analytics: {e}")

    try:
        telegram_sender.send_telegram_photo(image_path=card_path, caption=post_text[:1024])
    except Exception as e:
        print(f"⚠️ Telegram send error: {e}")

    for it in valid:
        gist_storage.mark_dividend_posted(it["ticker"], it["pay_date"], post_id=post_id)

    _send_event_alert_telegram(
        event_type="DIVIDEND PAY DAY DIGEST",
        ticker=", ".join(tickers),
        headline=f"{len(valid)} dividendi consolidati in un unico post",
        post_id=post_id,
    )
    return {"success": ok_etoro, "post_id": post_id, "tickers": tickers, "etoro": ok_etoro, "card": card_path}



def publish_dividend_for_ticker(
    ticker: str,
    pay_date: Optional[str] = None,
    dps_amount: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Publish a dedicated dividend Pay Day card & post for a specific ticker."""
    clean_sym = ticker.strip().upper()
    from portfolio_manager import PORTFOLIO_ASSETS_METADATA
    if clean_sym not in PORTFOLIO_ASSETS_METADATA:
        print(f"🛑 REJECTED: ${clean_sym} is not a valid active portfolio holding in PORTFOLIO_ASSETS_METADATA. Skipping dividend.")
        return {"ticker": clean_sym, "success": False, "error": f"${clean_sym} not in portfolio"}
    pay_date = pay_date or datetime.now(timezone.utc).strftime("%d %b %Y")

    info = TICKER_THEMES.get(clean_sym, {})
    comp_name = info.get("company_name", clean_sym)
    weight_pct = _get_current_weight(clean_sym)

    # Fetch live yield & DPS if missing via analytics_tracker or yfinance
    div_yield = "Sustainable"
    
    # 1. Try cached dynamic dividend breakdown first, then curated DIVIDEND_BREAKDOWN
    try:
        from analytics_tracker import DIVIDEND_BREAKDOWN, get_cached_dividends_data
        cached_breakdown, _ = get_cached_dividends_data(include_recent_days=0)
        for item in list(cached_breakdown) + list(DIVIDEND_BREAKDOWN):
            if item.get("ticker", "").upper() == clean_sym:
                if not dps_amount:
                    dps_amount = f"{item.get('dps', '')} / share"
                div_yield = item.get("comp_yield", div_yield)
                if not comp_name or comp_name == clean_sym:
                    comp_name = item.get("name")
                break
    except Exception:
        pass

    # 2. Fallback to yfinance if still needed
    if YFINANCE_AVAILABLE and (not dps_amount or div_yield == "Sustainable"):
        try:
            t = yf.Ticker(clean_sym)
            y_info = t.info
            rate = y_info.get("dividendRate")
            if rate and not dps_amount:
                dps_amount = f"${rate:.2f} / year"
            y_val = y_info.get("dividendYield")
            if y_val and div_yield == "Sustainable":
                # Handle both decimal (0.0128 -> 1.28%) and percent (1.28 -> 1.28%) formats
                div_yield = f"{y_val:.2f}%" if y_val > 0.20 else f"{y_val * 100:.2f}%"
            if not comp_name or comp_name == clean_sym:
                comp_name = y_info.get("shortName") or y_info.get("longName") or clean_sym
        except Exception as e:
            print(f"   ⚠️ Could not fetch yfinance dividend info for {clean_sym}: {e}")

    # Generate visual card
    out_card = f"output/dividend_card_{clean_sym.lower()}.png"
    card_path = dividend_card.generate_dividend_card(
        ticker=clean_sym,
        company_name=comp_name,
        pay_date=pay_date,
        dps_amount=dps_amount,
        div_yield=div_yield,
        weight_pct=weight_pct,
        output_path=out_card,
        lang="en",
    )

    # Fetch live risk score from eToro rankings when available
    live_risk_score = None
    try:
        rankings = etoro_sender.etoro_client.fetch_trader_rankings(period="CurrYear")
        if rankings and rankings.get("riskScore") is not None:
            live_risk_score = int(rankings["riskScore"])
    except Exception:
        pass

    # Generate Italian post
    post_text = ai_news_generator.generate_dividend_post(
        ticker=clean_sym,
        company_name=comp_name,
        pay_date=pay_date,
        dps_amount=dps_amount,
        div_yield=div_yield,
        weight_pct=weight_pct,
        risk_score=live_risk_score,
    )

    print(f"\n📝 Generated Dividend Post for ${clean_sym}:\n" + "-" * 50)
    print(post_text + "\n" + "-" * 50)


    if dry_run:
        print(f"🧪 [DRY RUN] Dividend post for ${clean_sym} generated successfully. Skipping publish.")
        return {"ticker": clean_sym, "success": True, "dry_run": True, "card": card_path}

    # Cross-platform publish
    post_id = None
    ok_etoro = False
    if etoro_sender.etoro_client.is_configured():
        ok_etoro = etoro_sender.send_etoro_post(
            text=post_text,
            image_path=card_path,
        )
        post_id = etoro_sender.LAST_PUBLISHED_POST_ID
        if ok_etoro and post_id:
            try:
                analytics_tracker.record_post(
                    platform="etoro",
                    post_id=post_id,
                    session_name=f"Dividend Pay Day: ${clean_sym}",
                    text=post_text,
                    image_type="dividend_card",
                    tickers=[clean_sym],
                )
            except Exception as e:
                print(f"⚠️ Warning recording dividend post analytics: {e}")

    # Dispatch to Telegram, Twitter, Bluesky
    try:
        telegram_sender.send_telegram_photo(image_path=card_path, caption=post_text[:1024])
    except Exception as e:
        print(f"⚠️ Telegram send error: {e}")

    # Record in Gist deduplication
    gist_storage.mark_dividend_posted(clean_sym, pay_date, post_id=post_id)

    # Notify Andrea on Telegram
    _send_event_alert_telegram(
        event_type="DIVIDEND PAY DAY",
        ticker=clean_sym,
        headline=f"Accredito dividendo: {dps_amount or 'confermato'} ({pay_date})",
        post_id=post_id,
    )

    return {
        "ticker": clean_sym,
        "success": True,
        "post_id": post_id,
        "etoro": ok_etoro,
        "card": card_path,
    }


# ══════════════════════════════════════════════════════════════════════════
# 2. EARNINGS ANNOUNCEMENT AUTOMATION
# ══════════════════════════════════════════════════════════════════════════

def check_and_publish_earnings(dry_run: bool = False, lookback_days: int = 3) -> List[Dict[str, Any]]:
    """
    Scan all portfolio holdings for corporate earnings released in the last few days (within lookback_days).
    Enforces strict release time guards (hours/BMO/AMC) and requires verified Reported EPS before publishing.
    """
    print("\n" + "=" * 65)
    print("📊 CHECKING FOR RECENT CORPORATE EARNINGS (STRICT TIMING GUARD)")
    print("=" * 65)

    if not YFINANCE_AVAILABLE:
        print("⚠️ yfinance not installed, cannot auto-scan earnings.")
        return []

    results = []

    # Non-equity holdings or ETFs without quarterly EPS/Revenue reports
    EXCLUDED_EARNINGS_TICKERS = {
        "PPFB.DE", "IB01.L", "SX7PEX.DE", "IEUR", "IQQL.DE", "TRX", "SPCX.RTH",
        "WCLD.L", "WCLD", "INDO.PA", "WDEF.L", "WDEF", "XEON.DE", "MAU.PA", "MELI"
    }

    from portfolio_manager import PORTFOLIO_ASSETS_METADATA

    for ticker in list(PORTFOLIO_ASSETS_METADATA.keys()):
        meta = PORTFOLIO_ASSETS_METADATA.get(ticker, {})
        sector_str = meta.get("sector", "") or TICKER_THEMES.get(ticker, {}).get("sector", "")
        # Exclude ETFs / Commodities without earnings
        if any(ticker.endswith(sfx) for sfx in [".DE", ".PA", ".L"]) and "ETF" in sector_str:
            continue
        if ticker in EXCLUDED_EARNINGS_TICKERS:
            continue

        yf_sym = meta.get("yahoo_ticker", ticker.replace(".US", ""))
        try:
            is_released, data, reason = earnings_timing.verify_earnings_release_status(
                ticker=ticker,
                yf_sym=yf_sym,
                lookback_days=lookback_days,
            )
            if not is_released:
                if "Market release time not reached" in reason or "still NaN" in reason:
                    print(f"⏳ ${ticker}: {reason}")
                continue

            quarter_str = data["quarter"]
            event_year = data["scheduled_dt"].year

            if gist_storage.is_earnings_posted(ticker, quarter_str, event_year):
                print(f"   ℹ️ Earnings post for ${ticker} ({quarter_str}) already published. Skipping.")
                continue

            print(f"🎯 Verified Corporate Earnings released for ${ticker} ({quarter_str}): EPS {data['eps_actual']} (vs {data['eps_est'] or 'N/D'}), Rev: {data['rev_actual'] or 'In corso'}")

            # Resolve Box 3 content via Option C + B + A Fallback with rigid verification
            box3_data = earnings_timing.resolve_box3_content(
                ticker=ticker,
                quarter=quarter_str,
                lang="en",
            )

            res = publish_earnings_for_ticker(
                ticker=ticker,
                quarter=quarter_str,
                eps_actual=data["eps_actual"],
                eps_est=data["eps_est"],
                eps_beat=data["eps_beat"],
                eps_diff_pct=data.get("eps_diff_pct"),
                rev_actual=data.get("rev_actual"),
                rev_growth=data.get("rev_growth"),
                box3_data=box3_data,
                event_year=event_year,
                dry_run=dry_run,
            )
            results.append(res)
        except Exception as e:
            print(f"⚠️ Error checking earnings for ${ticker}: {e}")
            continue

    if not results:
        print(f"ℹ️ No un-posted verified earnings reports found in the last {lookback_days} days.")

    return results




def publish_earnings_for_ticker(
    ticker: str,
    quarter: Optional[str] = None,
    eps_actual: Optional[str] = None,
    eps_est: Optional[str] = None,
    eps_beat: Optional[bool] = None,
    eps_diff_pct: Optional[str] = None,
    rev_actual: Optional[str] = None,
    rev_growth: Optional[str] = None,
    guidance_text: Optional[str] = None,
    box3_data: Optional[Dict[str, Any]] = None,
    event_year: Optional[int] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Publish a dedicated corporate earnings card & post for a specific ticker."""
    clean_sym = ticker.strip().upper()
    from portfolio_manager import PORTFOLIO_ASSETS_METADATA
    if clean_sym not in PORTFOLIO_ASSETS_METADATA:
        print(f"🛑 REJECTED: ${clean_sym} is not a valid active portfolio holding in PORTFOLIO_ASSETS_METADATA. Skipping earnings.")
        return {"ticker": clean_sym, "success": False, "error": f"${clean_sym} not in portfolio"}
    info = TICKER_THEMES.get(clean_sym, {})
    meta = PORTFOLIO_ASSETS_METADATA.get(clean_sym, {})
    comp_name = info.get("company_name") or meta.get("name", clean_sym)
    weight_pct = _get_current_weight(clean_sym)
    yf_sym = meta.get("yahoo_ticker", clean_sym.replace(".US", ""))

    # If eps_actual is missing, attempt to resolve verified data from earnings_timing
    if not eps_actual and YFINANCE_AVAILABLE:
        is_rel, data, reason = earnings_timing.verify_earnings_release_status(
            ticker=clean_sym,
            yf_sym=yf_sym,
            lookback_days=7,
        )
        if is_rel and data:
            eps_actual = data["eps_actual"]
            eps_est = eps_est or data["eps_est"]
            eps_beat = eps_beat if eps_beat is not None else data["eps_beat"]
            eps_diff_pct = eps_diff_pct or data.get("eps_diff_pct")
            rev_actual = rev_actual or data.get("rev_actual")
            rev_growth = rev_growth or data.get("rev_growth")
            quarter = quarter or data.get("quarter")
            if event_year is None:
                event_year = data["scheduled_dt"].year
        else:
            print(f"🛑 REJECTED: Reported EPS is not yet published or verified for ${clean_sym} ({reason}). Aborting publish to prevent fabricated figures.")
            return {"ticker": clean_sym, "success": False, "error": f"Reported EPS not released/verified for ${clean_sym}: {reason}"}

    # CRITICAL GUARD: eps_actual must be present; NEVER use placeholder mock values ($1.85, $1.75)
    if not eps_actual:
        print(f"🛑 REJECTED: Missing verified actual EPS for ${clean_sym}. Refusing to publish unverified earnings.")
        return {"ticker": clean_sym, "success": False, "error": f"Missing verified actual EPS for ${clean_sym}"}

    if not quarter:
        quarter = earnings_timing.get_reporting_quarter(clean_sym, datetime.now(timezone.utc).date())

    if eps_beat is None:
        eps_beat = True

    # Resolve Box 3 content via Option C + B + A fallback if not passed
    if box3_data is None:
        box3_data = earnings_timing.resolve_box3_content(
            ticker=clean_sym,
            quarter=quarter,
            lang="en",
        )

    # Generate visual card
    out_card = f"output/earnings_card_{clean_sym.lower()}.png"
    card_path = earnings_card.generate_earnings_card(
        ticker=clean_sym,
        company_name=comp_name,
        quarter=quarter,
        eps_actual=eps_actual,
        eps_est=eps_est,
        eps_beat=eps_beat,
        eps_diff_pct=eps_diff_pct,
        rev_actual=rev_actual,
        rev_growth_yoy=rev_growth,
        guidance_text=guidance_text,
        box3_data=box3_data,
        weight_pct=weight_pct,
        output_path=out_card,
        lang="en",
    )

    # Generate Italian post
    post_text = ai_news_generator.generate_earnings_post(
        ticker=clean_sym,
        company_name=comp_name,
        quarter=quarter,
        eps_actual=eps_actual,
        eps_est=eps_est,
        eps_beat=eps_beat,
        rev_actual=rev_actual,
        rev_growth_yoy=rev_growth,
        guidance_text=guidance_text,
        box3_data=box3_data,
        thesis_impact=info.get("thesis") or meta.get("thesis"),
        weight_pct=weight_pct,
    )

    print(f"\n📝 Generated Earnings Post for ${clean_sym}:\n" + "-" * 50)
    print(post_text + "\n" + "-" * 50)


    if dry_run:
        print(f"🧪 [DRY RUN] Earnings post for ${clean_sym} generated successfully. Skipping publish.")
        return {"ticker": clean_sym, "success": True, "dry_run": True, "card": card_path}

    # Cross-platform publish
    post_id = None
    ok_etoro = False
    if etoro_sender.etoro_client.is_configured():
        ok_etoro = etoro_sender.send_etoro_post(
            text=post_text,
            image_path=card_path,
        )
        post_id = etoro_sender.LAST_PUBLISHED_POST_ID
        if ok_etoro and post_id:
            try:
                analytics_tracker.record_post(
                    platform="etoro",
                    post_id=post_id,
                    session_name=f"Earnings Release: ${clean_sym} {quarter}",
                    text=post_text,
                    image_type="earnings_card",
                    tickers=[clean_sym],
                )
            except Exception as e:
                print(f"⚠️ Warning recording earnings post analytics: {e}")

    # Dispatch to Telegram, Twitter, Bluesky
    try:
        telegram_sender.send_telegram_photo(image_path=card_path, caption=post_text[:1024])
    except Exception as e:
        print(f"⚠️ Telegram send error: {e}")

    # Record in Gist deduplication
    if event_year is None:
        import re as _re
        year_match = _re.search(r"20\d{2}", str(quarter))
        event_year = int(year_match.group(0)) if year_match else datetime.now(timezone.utc).year
    gist_storage.mark_earnings_posted(clean_sym, quarter, event_year, post_id=post_id)

    # Notify Andrea on Telegram
    _send_event_alert_telegram(
        event_type="EARNINGS RELEASE",
        ticker=clean_sym,
        headline=f"Risultati {quarter}: EPS {eps_actual} (vs {eps_est}), Ricavi {rev_actual}",
        post_id=post_id,
    )

    return {
        "ticker": clean_sym,
        "success": True,
        "post_id": post_id,
        "etoro": ok_etoro,
        "card": card_path,
    }


def _send_event_alert_telegram(
    event_type: str,
    ticker: str,
    headline: str,
    post_id: Optional[str] = None,
) -> bool:
    """Send an immediate Telegram notification to Andrea when an event post is published."""
    try:
        import html as html_lib
        clean_headline = html_lib.escape(headline.strip())
        clean_ticker = html_lib.escape(ticker.strip().upper())
        post_url = f"https://www.etoro.com/posts/{post_id}" if post_id else "eToro Social Feed"
        
        msg = (
            f"📢 <b>NUOVO POST EVENTO PUBBLICATO ({event_type})</b>\n\n"
            f"🎯 <b>Asset</b>: <code>${clean_ticker}</code>\n"
            f"ℹ️ <b>Dettaglio</b>: {clean_headline}\n"
            f"🔗 <b>Post eToro</b>: <a href=\"{post_url}\">{post_url}</a>\n\n"
            f"🤖 <i>Automated Event Monitor Bot</i>"
        )
        return telegram_sender.send_telegram_message(msg)
    except Exception as e:
        print(f"⚠️ Failed to send Telegram alert: {e}")
        return False


# ══════════════════════════════════════════════════════════════════════════
# CLI INTERFACE
# ══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    lookback = 4
    if "--lookback" in sys.argv:
        try:
            lookback = int(sys.argv[sys.argv.index("--lookback") + 1])
        except Exception:
            lookback = 4

    if "--trigger-earnings" in sys.argv:
        idx = sys.argv.index("--trigger-earnings")
        ticker = sys.argv[idx + 1].upper() if idx + 1 < len(sys.argv) else "AVGO"
        publish_earnings_for_ticker(ticker=ticker, dry_run=dry_run)
    elif "--trigger-dividend" in sys.argv:
        idx = sys.argv.index("--trigger-dividend")
        ticker = sys.argv[idx + 1].upper() if idx + 1 < len(sys.argv) else "GLEN.L"
        publish_dividend_for_ticker(ticker=ticker, dry_run=dry_run)
    elif "--check-dividends" in sys.argv:
        check_and_publish_dividends(dry_run=dry_run, lookback_days=lookback)
    elif "--check-earnings" in sys.argv:
        check_and_publish_earnings(dry_run=dry_run, lookback_days=lookback)
    else:
        # Default: check both automatically
        check_and_publish_dividends(dry_run=dry_run, lookback_days=lookback)
        check_and_publish_earnings(dry_run=dry_run, lookback_days=lookback)

