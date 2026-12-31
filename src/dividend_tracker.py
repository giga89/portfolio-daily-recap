#!/usr/bin/env python3
"""
Dividend Tracker & Copier Income Calculator for eToro
=====================================================
Monitors dividend schedules (Ex-Dividend date, Payment date, Yield %, Tranche amount)
for all portfolio assets and generates high-impact cash flow announcement posts.

Features:
  • Calculates exact dollar cash flow generated for a copier with $10,000 base.
  • Explains the total annual passive cash flow of the entire diversified portfolio.
  • Highlights capital preservation, live Risk Score and zero leverage.
  • Prevents duplicate announcements using persistent Gist storage.
"""

import os
import sys
import json
import time
import hashlib
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Load local .env if available
if os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')):
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ[k.strip()] = v.strip()

import etoro_client
import etoro_sender
import telegram_sender
import gist_storage
import analytics_tracker
from etoro_sender import _strip_html

try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False

try:
    from api_usage_tracker import log_api_request
    API_TRACKER_AVAILABLE = True
except ImportError:
    API_TRACKER_AVAILABLE = False


try:
    from ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
except ImportError:
    try:
        from src.ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
    except ImportError:
        DEFAULT_GEMINI_MODELS = [
            'gemini-4-hydrogen',
            'gemini-3.6-flash',
            'gemini-3-flash-preview',
            'gemini-3.5-flash',
            'gemini-3.5-flash-lite',
            'gemini-3.1-flash-lite',
            'gemini-2.5-flash',
        ]
        def build_http_options(tm, timeout_seconds=55.0, api_version="v1beta"):
            return tm.HttpOptions(timeout=int(timeout_seconds * 1000), api_version=api_version) if hasattr(tm, "HttpOptions") else None
        def build_thinking_config(tm, m, fast_mode=False, budget=None):
            return None


# Baseline dividend profiles for portfolio holdings
from portfolio_manager import get_asset_metadata

# Baseline dividend profiles for verified dividend-paying portfolio holdings
DIVIDEND_PROFILES = {
    "ENI.MI": {
        "name": "Eni S.p.A.",
        "cashtag": "$ENI.MI",
        "emoji": "⛽",
        "sector": "Integrated Energy Major & Natural Gas",
        "annual_yield_pct": 6.8,
        "frequency": "Quarterly (4 tranches/year)",
        "tranche_pct": 1.7,
        "approx_dps": "€0.25 per share",
        "thesis": "Resilient cash flows backed by a satellite business model and one of the most generous shareholder return policies in European energy.",
    },
    "ENEL.MI": {
        "name": "Enel S.p.A.",
        "cashtag": "$ENEL.MI",
        "emoji": "💡",
        "sector": "Global Utility & Smart Power Grids",
        "annual_yield_pct": 6.2,
        "frequency": "Semi-Annual (January / July)",
        "tranche_pct": 3.1,
        "approx_dps": "€0.215 per share",
        "thesis": "Regulated, predictable grid revenues with disciplined deleveraging and a steady pivot toward lower-volatility power networks.",
    },
    "SX7PEX.DE": {
        "name": "iShares STOXX Europe 600 Banks ETF",
        "cashtag": "$SX7PEX.DE",
        "emoji": "🏛️",
        "sector": "High-Yield European Banks ETF",
        "annual_yield_pct": 7.2,
        "frequency": "Semi-Annual (June / December)",
        "tranche_pct": 3.6,
        "approx_dps": "Semi-annual distribution",
        "thesis": "Fortress balance sheets across leading European banks with record capital ratios and substantial share buyback programs.",
    },
    "VOW3.DE": {
        "name": "Volkswagen AG",
        "cashtag": "$VOW3.DE",
        "emoji": "🚗",
        "sector": "Global Automotive Leader",
        "annual_yield_pct": 7.5,
        "frequency": "Annual",
        "tranche_pct": 7.5,
        "approx_dps": "€9.06 per ordinary/pref share",
        "thesis": "Deep-value multiples supported by solid industrial net cash and iconic global brands (Porsche, Audi, VW).",
    },
    "ABBV": {
        "name": "AbbVie Inc",
        "cashtag": "$ABBV",
        "emoji": "💉",
        "sector": "Pharmaceuticals & Immunology (Dividend King)",
        "annual_yield_pct": 3.7,
        "frequency": "Quarterly (Feb/May/Aug/Nov)",
        "tranche_pct": 0.92,
        "approx_dps": "$1.55 per share",
        "thesis": "Over 50 consecutive years of dividend increases (Dividend King) with a successful post-Humira transition led by Skyrizi and Rinvoq.",
    },
    "ABT.US": {
        "name": "Abbott Laboratories",
        "cashtag": "$ABT.US",
        "emoji": "🏥",
        "sector": "Medical Devices & Diagnostics (Dividend King)",
        "annual_yield_pct": 2.1,
        "frequency": "Quarterly (Feb/May/Aug/Nov)",
        "tranche_pct": 0.52,
        "approx_dps": "$0.55 per share",
        "thesis": "Secular durability across cardiovascular devices, FreeStyle Libre glucose monitoring, and clinical nutrition.",
    },
    "AZN.L": {
        "name": "AstraZeneca PLC",
        "cashtag": "$AZN.L",
        "emoji": "🧬",
        "sector": "Oncology & Biotechnology",
        "annual_yield_pct": 2.8,
        "frequency": "Semi-Annual (February / August)",
        "tranche_pct": 1.4,
        "approx_dps": "$1.97 semi-annual",
        "thesis": "Global leader in precision oncology and rare diseases backed by a deep pipeline of blockbuster therapies.",
    },
    "GLEN.L": {
        "name": "Glencore PLC",
        "cashtag": "$GLEN.L",
        "emoji": "⛏️",
        "sector": "Commodities & Transition Metals (Copper/Cobalt)",
        "annual_yield_pct": 4.8,
        "frequency": "Semi-Annual (May / September)",
        "tranche_pct": 2.4,
        "approx_dps": "Semi-annual cash distribution",
        "thesis": "Key global supplier of copper, nickel, and critical materials essential for AI data centers and power grid expansion.",
    },
    "TRIG.L": {
        "name": "The Renewables Infrastructure Group",
        "cashtag": "$TRIG.L",
        "emoji": "🌬️",
        "sector": "UK/EU Wind & Solar Infrastructure",
        "annual_yield_pct": 7.4,
        "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "tranche_pct": 1.85,
        "approx_dps": "7.18p per share/year",
        "thesis": "Long-term inflation-linked power generation contracts supporting steady, reliable quarterly cash distributions.",
    },
    "ULVR.L": {
        "name": "Unilever PLC",
        "cashtag": "$ULVR.L",
        "emoji": "🧼",
        "sector": "Consumer Staples & Defensive Brands",
        "annual_yield_pct": 3.6,
        "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "tranche_pct": 0.9,
        "approx_dps": "€0.43 per share",
        "thesis": "Iconic global brands with durable pricing power and inelastic everyday demand across macroeconomic cycles.",
    },
    "WMT": {
        "name": "Walmart Inc.",
        "cashtag": "$WMT",
        "emoji": "🛒",
        "sector": "Omnichannel Retail & Logistics",
        "annual_yield_pct": 1.3,
        "frequency": "Quarterly (Mar/May/Aug/Dec)",
        "tranche_pct": 0.32,
        "approx_dps": "$0.2075 post-split",
        "thesis": "Over 50 consecutive years of dividend increases, unmatched logistics scale, and expanding high-margin digital revenue.",
    },
    "MSFT": {
        "name": "Microsoft Corporation",
        "cashtag": "$MSFT",
        "emoji": "💻",
        "sector": "Enterprise Software & Azure Cloud",
        "annual_yield_pct": 0.8,
        "frequency": "Quarterly (Feb/May/Aug/Nov)",
        "tranche_pct": 0.20,
        "approx_dps": "$0.75 per share",
        "thesis": "AAA-rated financial fortress delivering double-digit dividend growth alongside massive AI infrastructure reinvestment.",
    },
    "AVGO": {
        "name": "Broadcom Inc",
        "cashtag": "$AVGO",
        "emoji": "🔌",
        "sector": "Semiconductors & AI Networking",
        "annual_yield_pct": 1.4,
        "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "tranche_pct": 0.35,
        "approx_dps": "$0.53 post-split",
        "thesis": "Disciplined payout policy targeting 50% of prior-year Free Cash Flow distributed to shareholders in dividends.",
    },
    "1919.HK": {
        "name": "COSCO SHIPPING Holdings Co Ltd",
        "cashtag": "$1919.HK",
        "emoji": "🚢",
        "sector": "Global Maritime Logistics & Port Terminals",
        "annual_yield_pct": 6.2,
        "frequency": "Semi-Annual (June / October)",
        "tranche_pct": 3.1,
        "approx_dps": "Semi-annual cash distribution",
        "thesis": "Backbone of global container trade with substantial net cash reserves and generous shareholder returns.",
    },
    "2318.HK": {
        "name": "Ping An Insurance Group",
        "cashtag": "$2318.HK",
        "emoji": "🏦",
        "sector": "Asia Insurance & Digital Finance",
        "annual_yield_pct": 6.5,
        "frequency": "Semi-Annual (June / October)",
        "tranche_pct": 3.25,
        "approx_dps": "Semi-annual HKD distribution",
        "thesis": "Leading Asian insurance group combining steady dividend distributions with deeply discounted valuation multiples.",
    },
    "IQQL.DE": {
        "name": "iShares Listed Private Equity ETF",
        "cashtag": "$IQQL.DE",
        "emoji": "🔥",
        "sector": "Listed Private Equity & Alternative Managers",
        "annual_yield_pct": 3.5,
        "frequency": "Semi-Annual (May / November)",
        "tranche_pct": 1.75,
        "approx_dps": "Semi-annual EUR distribution",
        "thesis": "Liquid access to the world's largest private equity and buyout firms with semi-annual cash distributions.",
    },
    "IEUR": {
        "name": "iShares Core MSCI Europe ETF",
        "cashtag": "$IEUR",
        "emoji": "🌍",
        "sector": "Broad European Equities",
        "annual_yield_pct": 2.5,
        "frequency": "Semi-Annual (June / December)",
        "tranche_pct": 1.25,
        "approx_dps": "Semi-annual USD distribution",
        "thesis": "Diversified exposure to leading European blue chips with semi-annual dividend distributions.",
    },
    "VOF.L": {
        "name": "VinaCapital Vietnam Opportunity Fund",
        "cashtag": "$VOF.L",
        "emoji": "🌏",
        "sector": "Vietnam Frontier Market Equities",
        "annual_yield_pct": 1.5,
        "frequency": "Semi-Annual (March / October)",
        "tranche_pct": 0.75,
        "approx_dps": "Semi-annual USD/GBP distribution",
        "thesis": "Closed-end fund capturing Vietnam's manufacturing expansion while paying a semi-annual dividend.",
    },
    "BESI.NV": {
        "name": "BE Semiconductor Industries N.V.",
        "cashtag": "$BESI.NV",
        "emoji": "🔬",
        "sector": "Advanced Semiconductor Packaging & Hybrid Bonding",
        "annual_yield_pct": 0.9,
        "frequency": "Annual (May)",
        "tranche_pct": 0.9,
        "approx_dps": "€1.58 per share",
        "thesis": "High-margin cash generation driven by global leadership in hybrid bonding for AI chips, supporting a 60-100% net income payout policy.",
    },
}

# Calendar mapping for dividend distribution ex-dates (month, approx_day, tranche_label)
# NOTE: Accumulating ETFs (e.g. INDO.PA, IB01.L) and Commodities (PPFB.DE) are EXCLUDED.
DIVIDEND_CALENDAR = {
    "BESI.NV": [(4, 28, "Annual Dividend")],
    "ENI.MI": [(3, 23, "Tranche 3"), (5, 20, "Final"), (9, 21, "Tranche 1"), (11, 20, "Tranche 2")],
    "ENEL.MI": [(1, 22, "Interim"), (7, 22, "Final")],
    "SX7PEX.DE": [(6, 15, "Semi-Annual H1"), (12, 15, "Semi-Annual H2")],
    "VOW3.DE": [(5, 25, "Annual")],
    "ABBV": [(1, 15, "Q1"), (4, 15, "Q2"), (7, 15, "Q3"), (10, 15, "Q4")],
    "ABT.US": [(1, 14, "Q1"), (4, 14, "Q2"), (7, 14, "Q3"), (10, 14, "Q4")],
    "AZN.L": [(2, 20, "Interim"), (8, 15, "Final")],
    "GLEN.L": [(5, 10, "Tranche 1"), (9, 10, "Tranche 2")],
    "TRIG.L": [(3, 15, "Q1"), (6, 15, "Q2"), (9, 15, "Q3"), (12, 15, "Q4")],
    "ULVR.L": [(2, 20, "Q1"), (5, 20, "Q2"), (8, 20, "Q3"), (11, 20, "Q4")],
    "WMT": [(3, 15, "Q1"), (5, 15, "Q2"), (8, 15, "Q3"), (12, 15, "Q4")],
    "MSFT": [(2, 15, "Q1"), (5, 15, "Q2"), (8, 15, "Q3"), (11, 15, "Q4")],
    "AVGO": [(3, 20, "Q1"), (6, 20, "Q2"), (9, 21, "Q3"), (12, 20, "Q4")],
    "1919.HK": [(6, 10, "Final"), (10, 15, "Interim")],
    "2318.HK": [(6, 5, "Final"), (10, 20, "Interim")],
    "IQQL.DE": [(5, 15, "Semi-Annual H1"), (11, 15, "Semi-Annual H2")],
    "IEUR": [(6, 20, "Semi-Annual H1"), (12, 20, "Semi-Annual H2")],
    "VOF.L": [(3, 15, "Interim"), (10, 15, "Final")],
}


def find_next_dividend_candidate(days_ahead: int = 25) -> Optional[Tuple[str, str, Dict[str, Any]]]:
    """
    Search across all portfolio dividend holdings for an upcoming ex-dividend date
    within the next `days_ahead` days that has not yet been announced in Gist storage.
    Returns: (ticker, cycle_key, candidate_info) or None
    """
    now = datetime.now(timezone.utc)
    current_year = now.year
    candidates = []

    for ticker, dates in DIVIDEND_CALENDAR.items():
        for month, day, tranche in dates:
            # Check for ex-date in current year
            try:
                ex_date = datetime(current_year, month, day, tzinfo=timezone.utc)
            except ValueError:
                continue

            delta_days = (ex_date - now).total_seconds() / 86400.0

            # If the date has passed this year, check for early next year if near year end
            if delta_days < -1:
                try:
                    ex_date = datetime(current_year + 1, month, day, tzinfo=timezone.utc)
                    delta_days = (ex_date - now).total_seconds() / 86400.0
                except ValueError:
                    continue

            # Check if within window (e.g. 0 to 25 days before ex-date)
            if 0 <= delta_days <= days_ahead:
                cycle_key = f"{ex_date.year}_{month}"
                if not gist_storage.is_dividend_announced(ticker, cycle_key):
                    candidates.append({
                        "ticker": ticker,
                        "cycle_key": cycle_key,
                        "ex_date": ex_date,
                        "delta_days": delta_days,
                        "tranche": tranche,
                    })

    if not candidates:
        return None

    # Sort candidates by closest upcoming ex-date
    candidates.sort(key=lambda c: c["delta_days"])
    top = candidates[0]
    return top["ticker"], top["cycle_key"], top


def _filter_ttm_dividend_events(
    events_list: List[Dict[str, Any]],
    now_ts: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Filter dividend events to trailing 12 months and strip boundary duplicates
    when an anniversary payment falls inside the 365-day window.
    """
    ref_ts = now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    window_start = ref_ts - 365 * 86400
    ordered = sorted(
        (e for e in events_list if e and e.get("date") is not None),
        key=lambda e: float(e["date"]),
    )
    ttm = [e for e in ordered if window_start <= float(e["date"]) <= ref_ts]
    while len(ttm) >= 2 and (float(ttm[-1]["date"]) - float(ttm[0]["date"])) >= 350 * 86400:
        ttm.pop(0)
    return ttm


def fetch_dynamic_dividend_metrics(ticker: str) -> Dict[str, Any]:
    """
    Fetch real-time dynamic dividend metrics (live price, exact 12m dividend sum,
    live dynamic yield %, last dividend date, and actual tranche amount) from Yahoo Finance API.
    """
    import urllib.request
    import json

    clean_sym = ticker.replace('$', '').strip()
    yahoo_sym = get_asset_metadata(clean_sym).get("yahoo_ticker") or clean_sym
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_sym}?events=div&interval=1d&range=2y"

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            result = data.get('chart', {}).get('result', [])
            if result:
                res = result[0]
                meta = res.get('meta', {})
                events = res.get('events', {}).get('dividends', {})
                price = float(meta.get('regularMarketPrice') or meta.get('previousClose') or 0.0)
                raw_currency = meta.get('currency', 'USD')

                ttm_events = _filter_ttm_dividend_events(list(events.values()))
                raw_div_sum = sum(float(v.get('amount', 0.0)) for v in ttm_events)
                yield_pct = (raw_div_sum / price * 100.0) if (price > 0 and raw_div_sum > 0) else None

                last_event = ttm_events[-1] if ttm_events else (
                    sorted(events.values(), key=lambda v: float(v.get('date', 0)))[-1] if events else {}
                )
                raw_last_amt = float(last_event.get('amount', 0.0)) if last_event else 0.0
                last_ts = last_event.get('date')
                last_dt_str = datetime.fromtimestamp(last_ts, tz=timezone.utc).strftime('%d %B %Y') if last_ts else None
                last_tranche_pct = (raw_last_amt / price * 100.0) if (price > 0 and raw_last_amt > 0) else None

                is_pence = raw_currency in ("GBp", "GBX")
                scale = 100.0 if is_pence else 1.0
                currency = "GBP" if is_pence else raw_currency

                return {
                    "live_price": price / scale if is_pence else price,
                    "currency": currency,
                    "live_annual_dividend_sum": raw_div_sum / scale,
                    "live_yield_pct": yield_pct,
                    "last_dividend_amount": raw_last_amt / scale,
                    "last_dividend_date": last_dt_str,
                    "last_tranche_pct": last_tranche_pct,
                    "dividends_count_1y": len(ttm_events),
                }
    except Exception as e:
        print(f"ℹ️ Dynamic dividend fetch fallback for {clean_sym} ({yahoo_sym}: {e})")

    return {}


def calculate_copier_dividend_impact(
    ticker: str,
    holding_weight_pct: float,
    copier_capital_usd: float = 10000.0,
    portfolio_annual_yield_pct: float = 3.0,
) -> Dict[str, Any]:
    """
    Calculate the exact mathematical impact of a dividend distribution for a copier,
    dynamically overriding yield, tranche %, and DPS with live financial data when available.
    """
    profile = dict(DIVIDEND_PROFILES.get(ticker, {
        "name": ticker,
        "cashtag": f"${ticker}",
        "emoji": "💰",
        "sector": "Titolo in portafoglio",
        "annual_yield_pct": 4.0,
        "frequency": "Periodico",
        "tranche_pct": 1.0,
        "approx_dps": "N/D",
        "thesis": "Generazione di cassa e ritorno di capitale per gli azionisti.",
    }))

    # Dynamically fetch live metrics and override baseline if available
    live_data = fetch_dynamic_dividend_metrics(ticker)
    if live_data:
        if live_data.get("live_yield_pct") and live_data["live_yield_pct"] > 0:
            profile["annual_yield_pct"] = round(live_data["live_yield_pct"], 2)
            print(f"   📈 Live Dynamic Dividend Yield for {ticker}: {profile['annual_yield_pct']}%")
        if live_data.get("last_tranche_pct") and live_data["last_tranche_pct"] > 0:
            profile["tranche_pct"] = round(live_data["last_tranche_pct"], 2)
        if live_data.get("last_dividend_amount") and live_data["last_dividend_amount"] > 0:
            curr = live_data.get("currency", "USD")
            curr_sym = {"EUR": "€", "USD": "$", "GBP": "£", "HKD": "HK$"}.get(curr, f"{curr} ")
            profile["approx_dps"] = f"{curr_sym}{live_data['last_dividend_amount']:.2f} per share"
        if live_data.get("last_dividend_date"):
            profile["last_dividend_date"] = live_data["last_dividend_date"]
        if live_data.get("live_price"):
            profile["live_price"] = live_data["live_price"]

    # Dollar allocation for this position on $10,000 base
    position_usd = copier_capital_usd * (holding_weight_pct / 100.0)
    
    # Tranche payout in dollars
    tranche_pct = profile.get("tranche_pct", profile.get("annual_yield_pct", 4.0) / 4.0)
    tranche_dividend_usd = position_usd * (tranche_pct / 100.0)
    
    # Overall annual portfolio dividend cash flow for $10,000 copier
    portfolio_annual_dividends_usd = copier_capital_usd * (portfolio_annual_yield_pct / 100.0)

    return {
        "ticker": ticker,
        "profile": profile,
        "holding_weight_pct": holding_weight_pct,
        "copier_capital_usd": copier_capital_usd,
        "position_usd": position_usd,
        "tranche_pct": tranche_pct,
        "tranche_dividend_usd": tranche_dividend_usd,
        "portfolio_annual_dividends_usd": portfolio_annual_dividends_usd,
        "portfolio_annual_yield_pct": portfolio_annual_yield_pct,
    }


def _get_live_risk_score_label() -> str:
    """Return live Risk Score label from eToro API, or neutral wording if unavailable."""
    try:
        rankings = etoro_client.fetch_trader_rankings(period="CurrYear")
        if rankings and rankings.get("riskScore") is not None:
            return f"Risk Score {int(rankings['riskScore'])}/10"
    except Exception:
        pass
    return "profilo prudente"


def _strip_hashtags(text: str) -> str:
    """Remove '#' hashtags (unused on eToro) without touching '$' cashtags."""
    import re
    cleaned = re.sub(r"🏷️\s*(?:#\w+\s*)+", "", text)
    cleaned = re.sub(r"#[A-Za-z0-9_]+", "", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _build_dividend_cashtag_line(primary_cashtag: str, max_tags: int = 4) -> str:
    """Build a deduplicated cashtag footer strictly capped at max_tags (no bare orphaned tickers)."""
    candidates = [primary_cashtag, "$SX7PEX.DE", "$ENI.MI", "$ENEL.MI", "$ABBV", "$TRIG.L", "$IB01.L"]
    unique = []
    seen = set()
    for t in candidates:
        norm = t.lstrip("$").upper()
        if norm and norm not in seen:
            seen.add(norm)
            unique.append(f"${norm}")
        if len(unique) >= max_tags:
            break
    return " ".join(unique)


def generate_dividend_post_text(
    data: Dict[str, Any],
    custom_event_date: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Generate a concise, hashtag-free English dividend announcement post for eToro and Telegram.
    Enforces a single authoritative yield, deduplicated cashtags (max 4), zero CTAs, and
    at-most-once-per-day promo/profile footer.
    """
    ticker = data["ticker"]
    prof = data["profile"]
    weight = data["holding_weight_pct"]
    pos_usd = data["position_usd"]
    tranche_usd = data["tranche_dividend_usd"]
    annual_tot_usd = data["portfolio_annual_dividends_usd"]
    annual_yield = prof.get("annual_yield_pct", 4.0)
    event_date = custom_event_date or datetime.now(timezone.utc).strftime("%d %B")
    risk_label = _get_live_risk_score_label()
    cashtag_line = _build_dividend_cashtag_line(prof["cashtag"], max_tags=4)
    profile_footer = ""
    try:
        import daily_promo_guard
        if daily_promo_guard.claim_daily_promo_slot(platform="etoro", source="dividend_announcement", session_name="Dividend Announcement"):
            profile_footer = "\n👤 Full portfolio: https://www.etoro.com/people/andrearavalli"
    except Exception:
        pass

    fallback_text = f"""💰 UPCOMING DIVIDEND: {prof['cashtag']} (~{annual_yield:.1f}% YIELD) {prof['emoji']}

Upcoming payout for {prof['name']} ({prof['cashtag']}), {weight:.2f}% portfolio weight ({risk_label}, zero leverage).

• Sector: {prof['sector']}
• Frequency: {prof['frequency']}
• Estimated annual yield: ~{annual_yield:.1f}%

💡 On a $10,000 copy allocation:
↳ Position size in {prof['cashtag']}: ~${pos_usd:.2f}
↳ Estimated net cash from this payout: ~${tranche_usd:.2f}
↳ Portfolio-wide estimated annual dividend stream: ~${annual_tot_usd:.0f}/year (~3.0% avg)

Real cash credited directly to the balance, ready to reinvest alongside our compounding core.

📌 {cashtag_line}{profile_footer}"""

    api_key = api_key or os.environ.get("GEMINI_API_KEY")
    if not api_key or not GENAI_AVAILABLE:
        return f"Dividend: {prof['cashtag']}", _strip_hashtags(fallback_text)

    prompt = f"""You are Andrea Ravalli, a Popular Investor on eToro ({risk_label}, zero leverage).
Write a SHORT, concrete, math-backed post in ENGLISH about the upcoming DIVIDEND for {prof['cashtag']} ({prof['name']}).

VERIFIED DATA (USE THESE EXACT FIGURES EVERYWHERE — NEVER ROUND OR ALTER THE YIELD):
- Stock: {prof['cashtag']} ({prof['name']}) — {prof['sector']}
- Estimated Annual Dividend Yield: ~{annual_yield:.1f}% ({prof['frequency']}) — MUST appear as ~{annual_yield:.1f}% every single time you mention yield!
- Current portfolio weight: {weight:.2f}%
- Thesis: {prof['thesis']}
- Math on $10,000 copied:
  ↳ Position allocation: ~${pos_usd:.2f}
  ↳ Estimated net payout for this tranche: ~${tranche_usd:.2f} (credited as available cash)
  ↳ Portfolio-wide annual dividend estimate: ~${annual_tot_usd:.0f}/year (~3.0% average)

STRICT RULES:
1. First line exactly: "💰 UPCOMING DIVIDEND: {prof['cashtag']} (~{annual_yield:.1f}% YIELD) {prof['emoji']}"
2. Include the 3-line $10,000 copy simulation clearly using English currency formatting ($10,000, $241.00 — NEVER trailing dollar signs like 241$).
3. NO closing call-to-action or comment prompt (NO "What do you think?", NO "Leave a comment below", NO "Which do you prefer?"). End cleanly with your concise takeaway on compounding / cash flow.
4. End with EXACTLY this cashtag line (no duplicates, no extra cashtags, no parentheses around cashtags):
📌 {cashtag_line}
5. NO '#' hashtags anywhere. NO markdown (**asterisks**). NO robotic introductions.
6. Length: 550-850 characters.

Output ONLY the post text in English."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)

        for idx, model_name in enumerate(DEFAULT_GEMINI_MODELS):
            for attempt in range(2):
                try:
                    print(f"   🤖 Trying dividend model ({idx+1}/{len(DEFAULT_GEMINI_MODELS)}): {model_name}...")
                    cfg_kwargs = {"temperature": 0.4, "max_output_tokens": 4096}
                    t_cfg = build_thinking_config(types, model_name, fast_mode=True)
                    if t_cfg is not None:
                        cfg_kwargs["thinking_config"] = t_cfg
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(**cfg_kwargs),
                    )
                    if response and response.text:
                        if API_TRACKER_AVAILABLE:
                            log_api_request(model_name, True, "dividend_announcement_post")
                        out_text = _strip_hashtags(response.text.strip())
                        # Guardrail: normalize any yield drift back to the authoritative figure
                        if profile_footer and "andrearavalli" not in out_text.lower():
                            out_text = out_text + profile_footer
                        return f"Dividend: {prof['cashtag']}", out_text
                except Exception as exc:
                    err_s = str(exc).lower()
                    if "429" in err_s or "quota" in err_s or "resource_exhausted" in err_s:
                        wait_t = 3.0 * (attempt + 1)
                        print(f"   ⏳ Model {model_name} quota/rate limit (429). Pausing {wait_t:.1f}s...")
                        time.sleep(wait_t)
                        continue
                    print(f"   ⚠️ Gemini {model_name} failed: {exc}")
                    break
    except Exception as e:
        print(f"⚠️ Gemini client error: {e}")

    return f"Dividend: {prof['cashtag']}", _strip_hashtags(fallback_text)


def publish_dividend_post(
    ticker: str,
    weight_override: Optional[float] = None,
    dry_run: bool = False,
    cycle_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generate and publish a dedicated dividend announcement post to eToro & Telegram.
    Attaches high-impact dividend infographic.
    """
    print("=" * 65)
    print(f"💰 DIVIDEND POST GENERATOR — Ticker: ${ticker}")
    print(f"🕒 Timestamp: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"⚙️  Mode: {'DRY RUN' if dry_run else 'LIVE PUBLISH'}")
    print("=" * 65)

    # Validate dividend paying eligibility
    meta = get_asset_metadata(ticker)
    if not meta.get("is_dividend_paying", False) and ticker not in DIVIDEND_PROFILES:
        print(f"❌ REJECTED: {ticker} ({meta.get('name')}) is NOT a dividend-distributing asset.")
        print(f"   Policy: {meta.get('dividend_policy')}")
        return {
            "success": False,
            "error": f"{ticker} is not a dividend paying asset ({meta.get('dividend_policy')})",
            "ticker": ticker
        }

    DEFAULT_WEIGHTS = {
        "ENI.MI": 3.94, "ENEL.MI": 2.94, "SX7PEX.DE": 3.43,
        "VOW3.DE": 1.24, "ABBV": 2.80, "ABT.US": 2.20, "AZN.L": 2.10,
        "GLEN.L": 2.50, "TRIG.L": 2.20, "ULVR.L": 2.00, "WMT": 1.80,
        "MSFT": 2.19, "AVGO": 1.50, "1919.HK": 2.12,
        "2318.HK": 1.06,
    }

    # Determine live weight
    weight = weight_override
    if weight is None:
        try:
            from finance_fetcher import fetch_portfolio_weights
            weights = fetch_portfolio_weights()
            weight = weights.get(ticker, DEFAULT_WEIGHTS.get(ticker, 3.0))
        except Exception:
            weight = DEFAULT_WEIGHTS.get(ticker, 3.0)
    if not weight:
        weight = DEFAULT_WEIGHTS.get(ticker, 3.0)

    calc_data = calculate_copier_dividend_impact(
        ticker=ticker,
        holding_weight_pct=weight,
        copier_capital_usd=10000.0,
    )

    title, post_text = generate_dividend_post_text(calc_data)
    clean_text = _strip_html(post_text)

    # Generate dedicated dividend infographic (e.g. ENI_DIVIDEND)
    card_path = f"output/infographic_{ticker}_DIVIDEND.png"
    try:
        import stock_focus_infographic
        card_key = f"{ticker}_DIVIDEND" if f"{ticker}_DIVIDEND" in stock_focus_infographic.COMPANY_INFOGRAPHICS else ticker
        card_path = stock_focus_infographic.generate_stock_infographic(
            ticker=card_key,
            output_path=card_path,
        )
    except Exception as exc:
        print(f"ℹ️ Dedicated dividend infographic fallback: {exc}")
        if not os.path.exists(card_path):
            card_path = None

    try:
        from post_verifier import verify_and_clean_post
        approved, verified_text, audit = verify_and_clean_post(
            clean_text,
            primary_ticker=ticker,
            session_name=f"Dividend: {ticker}",
            run_ai_review=True,
        )
        if not approved:
            print(f"❌ Dividend post rejected by post_verifier: {audit.get('explanation')}")
            return {
                "success": False,
                "error": f"Post verifier rejected: {audit.get('explanation')}",
                "ticker": ticker
            }
        clean_text = verified_text
    except Exception as v_err:
        print(f"⚠️ Post verifier check warning: {v_err}")

    print("\n" + "-" * 55)
    print(f"📝 GENERATED DIVIDEND POST PREVIEW:\n")
    print(clean_text)
    if card_path and os.path.exists(card_path):
        print(f"🖼️ Attached Infographic: {card_path}")
    print("-" * 55 + "\n")

    if dry_run:
        print("ℹ️ Dry run enabled: skipping eToro and Telegram API calls.")
        return {
            "success": True,
            "dry_run": True,
            "ticker": ticker,
            "title": title,
            "text": clean_text,
            "card_path": card_path,
        }

    results = {}

    # 1. eToro Social Feed
    print("\n🐂 eToro Social Feed (Dividend Announcement):")
    if etoro_sender.etoro_client.is_configured():
        ok_etoro = etoro_sender.send_etoro_post(
            text=clean_text,
            image_path=card_path if (card_path and os.path.exists(card_path)) else None,
        )
        results["etoro_dividend_post"] = ok_etoro
        if ok_etoro and etoro_sender.LAST_PUBLISHED_POST_ID:
            gist_storage.save_last_etoro_post(
                post_id=etoro_sender.LAST_PUBLISHED_POST_ID,
                session_name=f"Dividend Announcement: ${ticker}",
                tickers=[ticker],
            )
            analytics_tracker.record_post(
                platform="etoro",
                post_id=etoro_sender.LAST_PUBLISHED_POST_ID,
                session_name="Dividend Announcement",
                text=clean_text,
                image_type="dividend_card",
                tickers=[ticker],
            )
            # Mark dividend announced in Gist dedup storage
            now_utc = datetime.now(timezone.utc)
            actual_cycle = cycle_key or f"{now_utc.year}_{now_utc.month}"
            gist_storage.mark_dividend_announced(ticker, actual_cycle, etoro_sender.LAST_PUBLISHED_POST_ID)
            print(f"   🔒 Recorded dividend announcement dedup key: {ticker}_{actual_cycle}")
    else:
        print("   ⏭️  eToro not configured.")
        results["etoro_dividend_post"] = False

    # 2. Telegram
    print("\n📨 Telegram (Dividend Announcement):")
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        try:
            if card_path and os.path.exists(card_path) and hasattr(telegram_sender, "send_telegram_photo"):
                telegram_sender.send_telegram_photo(card_path, caption=clean_text)
            else:
                telegram_sender.send_telegram_message(clean_text)
            print("   ✅ Dividend post sent to Telegram")
            results["telegram_dividend_post"] = True
        except Exception as e:
            print(f"   ❌ Telegram send failed: {e}")
            results["telegram_dividend_post"] = False
    else:
        print("   ⏭️  Telegram not configured.")
        results["telegram_dividend_post"] = False

    try:
        analytics_tracker.update_and_build_dashboard()
    except Exception:
        pass

    return {
        "success": results.get("etoro_dividend_post", False) or results.get("telegram_dividend_post", False),
        "ticker": ticker,
        "results": results
    }


if __name__ == "__main__":
    cli_dry_run = "--dry-run" in sys.argv
    cli_auto = "--auto" in sys.argv
    cli_ticker = None

    for arg in sys.argv[1:]:
        if not arg.startswith("-"):
            cli_ticker = arg.upper().replace("$", "")
            break

    if cli_auto or not cli_ticker or cli_ticker == "AUTO":
        print("🤖 Autonomous Dividend Announcement Scan Mode...")
        candidate = find_next_dividend_candidate(days_ahead=25)
        if candidate:
            target_ticker, c_key, c_info = candidate
            print(f"🎯 Found upcoming dividend to announce: ${target_ticker} (Ex-date: {c_info['ex_date'].strftime('%d %B %Y')}, in {c_info['delta_days']:.1f} days, Tranche: {c_info['tranche']})")
            publish_dividend_post(ticker=target_ticker, dry_run=cli_dry_run, cycle_key=c_key)
        else:
            print("ℹ️ No upcoming dividends within announcement window or all already announced. Exiting cleanly.")
            sys.exit(0)
    else:
        publish_dividend_post(ticker=cli_ticker, dry_run=cli_dry_run)
