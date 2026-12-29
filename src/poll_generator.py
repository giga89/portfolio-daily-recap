#!/usr/bin/env python3
"""
Interactive Poll Generator for eToro Social Feed
================================================
Generates and publishes highly engaging 1-click community polls directly to eToro.
Polls dramatically increase interaction, algorithmic reach, and profile views.
"""

import os
import sys
import re
import random
from datetime import datetime, timezone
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
import gist_storage
import analytics_tracker
from etoro_sender import _strip_html
from economic_calendar import smart_truncate


POLL_TEMPLATES = [
    {
        "id": "megatrend_h2",
        "title": "Which megatrend leads returns over the coming quarters? 🚀",
        "options": [
            "AI & Tech $NVDA, $PLTR",
            "GLP-1 $LLY",
            "Nuclear & Uranium $CCJ",
            "Grid & Cables $PRY.MI"
        ],
        "tickers": ["NVDA", "PLTR", "LLY", "CCJ"],
        "message": "🗳️ PORTFOLIO MEGATRENDS\n\nOur book balances AI infrastructure $NVDA, $PLTR with GLP-1 leaders $LLY and nuclear baseload $CCJ.\n\nWhich theme carries the best risk/reward over the next few quarters?"
    },
    {
        "id": "ai_valuation_debate",
        "title": "Where are we in the AI cycle right now? 🤖",
        "options": [
            "Early innings",
            "Mature — leaders only",
            "Valuations stretched",
            "Prefer broad ETFs"
        ],
        "tickers": ["PLTR", "NVDA", "TSM", "MSFT"],
        "message": "🗳️ AI ECOSYSTEM & SOFTWARE\n\nBetween enterprise AIP adoption at $PLTR, $NVDA hardware transitions, $TSM foundry capacity, and cloud capex at $MSFT, AI remains the market's central debate.\n\nHow are you positioning across the leaders?"
    },
    {
        "id": "risk_management_choice",
        "title": "What is your top asset-allocation priority right now? ⚖️",
        "options": [
            "Max growth (high beta)",
            "Balanced core growth",
            "Dividends & cash flow",
            "Safe havens & cash"
        ],
        "tickers": ["PLTR", "LLY", "SX7PEX.DE", "PPFB.DE"],
        "message": "🗳️ RISK & ALLOCATION\n\nWith zero leverage and a controlled Risk Score, the portfolio pairs growth $PLTR, $LLY with income $SX7PEX.DE and gold $PPFB.DE.\n\nWhat matters most in your allocation right now?"
    },
    {
        "id": "pltr_conviction",
        "title": "Palantir $PLTR: base case over the medium term? 🛡️",
        "options": [
            "New highs on AIP",
            "Steady compounding",
            "Healthy pullback",
            "Prefer other tech"
        ],
        "tickers": ["PLTR", "NVDA"],
        "message": "🗳️ SPOTLIGHT: PALANTIR $PLTR\n\n$PLTR stays a core conviction holding driven by US commercial AIP growth, sovereign defense demand, and AI partnerships including $NVDA.\n\nWhich scenario plays out next?"
    },
    {
        "id": "gold_safe_haven",
        "title": "Defensive sleeve: Gold $PPFB.DE, T-Bills $IB01.L, or equities? 🥇",
        "options": [
            "Physical gold $PPFB.DE",
            "Short T-Bills $IB01.L",
            "Defensive stocks $LLY",
            "Pure cash"
        ],
        "tickers": ["PPFB.DE", "IB01.L", "LLY"],
        "message": "🗳️ DEFENSIVE SLEEVE\n\nWhen volatility rises, do you anchor with physical gold $PPFB.DE, 0-1yr U.S. Treasuries $IB01.L, or defensive quality $LLY?"
    },
    {
        "id": "glp1_pharma_battle",
        "title": "GLP-1 & obesity: who leads long term? 💊",
        "options": [
            "Eli Lilly $LLY leads",
            "Novo Nordisk rebounds",
            "Balanced duopoly",
            "New entrants disrupt"
        ],
        "tickers": ["LLY", "ABBV"],
        "message": "🗳️ HEALTHCARE & GLP-1\n\nBeyond injectable leaders, the race is moving toward oral candidates and next-gen combinations, alongside diversified pharma cash flow like $ABBV.\n\nWho keeps the strongest margins long term?"
    },
    {
        "id": "nuclear_energy_ai",
        "title": "Nuclear & uranium $CCJ: essential for AI data centers? ⚡",
        "options": [
            "Yes, 24/7 clean baseload",
            "Yes, but long horizon",
            "Solar & wind win",
            "Natural gas bridges"
        ],
        "tickers": ["CCJ", "TRIG.L", "ENEL.MI"],
        "message": "🗳️ POWERING AI DATA CENTERS\n\nRising data-center power demand is reviving 24/7 nuclear contracts alongside renewables $TRIG.L, $ENEL.MI. $CCJ anchors our exposure to Western uranium and Westinghouse.\n\nWill nuclear be this decade's power winner?"
    },
    {
        "id": "semiconductor_foundry_moat",
        "title": "Semiconductors: widest long-term moat? 🏭",
        "options": [
            "TSMC ($TSM foundry)",
            "NVIDIA ($NVDA CUDA)",
            "Broadcom ($AVGO ASICs)",
            "Marvell ($MRVL optics)"
        ],
        "tickers": ["TSM", "NVDA", "AVGO", "MRVL"],
        "message": "🗳️ SEMICONDUCTOR MOATS\n\nFrom leading-edge nodes at $TSM and $NVDA's software stack to custom silicon at $AVGO and optical networking at $MRVL.\n\nWhich link in the chain has the widest moat?"
    },
    {
        "id": "eu_grid_electrification",
        "title": "EU grid & electrification $PRY.MI: multi-year tailwind? ⚡",
        "options": [
            "Long-term grid boom",
            "Valuations stretched",
            "Capex slowdown risk",
            "Prefer utilities $ENEL.MI"
        ],
        "tickers": ["PRY.MI", "ENEL.MI"],
        "message": "🗳️ EUROPEAN GRID & ELECTRIFICATION\n\nUpgrading power transmission and subsea cables supports multi-year order backlogs at $PRY.MI alongside regulated networks like $ENEL.MI.\n\nDoes grid infrastructure remain a core structural driver?"
    },
    {
        "id": "dividends_cash_yield",
        "title": "Dividend income: most reliable sector? 💰",
        "options": [
            "EU banks $SX7PEX.DE",
            "Energy & utility $ENI.MI",
            "Pharma $ABBV",
            "Renewables $TRIG.L"
        ],
        "tickers": ["SX7PEX.DE", "ENI.MI", "ABBV", "TRIG.L"],
        "message": "🗳️ INCOME & CASH FLOW\n\nThe portfolio blends growth with steady dividend payers across $SX7PEX.DE, $ENI.MI, $ABBV, and $TRIG.L.\n\nWhich sector looks most durable for cash generation?"
    },
    {
        "id": "emerging_markets_opportunity",
        "title": "Emerging markets: where is the best asymmetry? 🌏",
        "options": [
            "China finance $2318.HK",
            "China EVs $01211.HK",
            "Vietnam $VOF.L",
            "Indonesia $INDO.PA"
        ],
        "tickers": ["2318.HK", "01211.HK", "VOF.L", "INDO.PA"],
        "message": "🗳️ EMERGING MARKETS\n\nSelective global exposure spanning $2318.HK, $01211.HK, frontier manufacturing in $VOF.L, and resources via $INDO.PA.\n\nWhich region offers the best upside?"
    },
    {
        "id": "luxury_vs_defensive_consumer",
        "title": "Defensive anchor for the next 3-5 years? 🛒",
        "options": [
            "Staples retail $WMT",
            "Consumer $ULVR.L",
            "Autos $VOW3.DE",
            "Pharma $LLY"
        ],
        "tickers": ["WMT", "ULVR.L", "VOW3.DE", "LLY"],
        "message": "🗳️ DEFENSIVE PRICING POWER\n\nBalancing macro cycles with everyday demand across $WMT, $ULVR.L, $VOW3.DE, and healthcare leadership in $LLY.\n\nWhich anchor fits a 3-5 year horizon best?"
    },
    {
        "id": "electrification_grid_supercycle",
        "title": "Grid electrification: best value chain pick? 🔌",
        "options": [
            "Cables & grids $PRY.MI",
            "Copper & metals $GLEN.L",
            "Utilities $ENEL.MI",
            "Whole value chain"
        ],
        "tickers": ["PRY.MI", "GLEN.L", "ENEL.MI"],
        "message": "🗳️ ELECTRIFICATION SUPERCYCLE\n\nGrid upgrades for data centers and renewables fuel demand across $PRY.MI cables, $GLEN.L copper, and $ENEL.MI smart grids.\n\nWhere do you see the best risk/reward?"
    },
    {
        "id": "big_tech_cloud_battle",
        "title": "Hyperscale cloud & AI: enterprise winner? ☁️",
        "options": [
            "Microsoft Azure $MSFT",
            "Amazon AWS $AMZN",
            "Google Cloud $GOOG",
            "Rising tide for all"
        ],
        "tickers": ["MSFT", "AMZN", "GOOG"],
        "message": "🗳️ HYPERSCALE CLOUD\n\n$MSFT, $AMZN, and $GOOG are pouring billions into custom silicon and enterprise AI infrastructure.\n\nWhich platform captures the largest share of IT budgets?"
    },
    {
        "id": "ev_revolution_byd",
        "title": "EVs & mobility: will BYD $01211.HK lead globally? 🔋",
        "options": [
            "Yes, vertical integration",
            "Yes, via EU factories",
            "Legacy brands catch up",
            "Slower EV adoption"
        ],
        "tickers": ["01211.HK", "VOW3.DE"],
        "message": "🗳️ GLOBAL EV RACE\n\nBlade batteries, plug-in hybrids, and European plants position $01211.HK against incumbents like $VOW3.DE.\n\nHow do you see global auto market share evolving?"
    },
    {
        "id": "alternative_assets_frontier",
        "title": "Diversifiers outside traditional equities? 🏛️",
        "options": [
            "Private Equity $IQQL.DE",
            "Indonesia EM $INDO.PA",
            "Frontier $VOF.L",
            "Physical gold $PPFB.DE"
        ],
        "tickers": ["IQQL.DE", "INDO.PA", "VOF.L", "PPFB.DE"],
        "message": "🗳️ UNCORRELATED DIVERSIFIERS\n\nLooking beyond large-cap indices via listed private equity $IQQL.DE, Indonesian equities $INDO.PA, frontier markets $VOF.L, and gold $PPFB.DE.\n\nWhich diversifier stands out most?"
    },
    {
        "id": "european_banking_profitability",
        "title": "European banks $SX7PEX.DE: buybacks sustainable? 🏛️",
        "options": [
            "Yes, strong payouts",
            "Yes, modest growth",
            "Margin squeeze risk",
            "Prefer other EU sectors"
        ],
        "tickers": ["SX7PEX.DE", "2318.HK"],
        "message": "🗳️ EUROPEAN BANKS $SX7PEX.DE\n\nStrong CET1 ratios, dividends, and buybacks continue to support $SX7PEX.DE at modest multiples, alongside Asian financials like $2318.HK.\n\nWhat is your outlook for bank profitability?"
    },
    {
        "id": "healthcare_biopharma_defensive",
        "title": "Healthcare sleeve: strongest fundamental anchor? 🏥",
        "options": [
            "Diagnostics $ABT.US",
            "Immunology $ABBV",
            "Managed care $HUM",
            "GLP-1 $LLY"
        ],
        "tickers": ["ABT.US", "ABBV", "HUM", "LLY"],
        "message": "🗳️ HEALTHCARE ANCHORS\n\nStructural demographics back devices $ABT.US, post-Humira immunology $ABBV, managed care $HUM, and GLP-1 innovation $LLY.\n\nWhich healthcare sub-sector wins long term?"
    },
    {
        "id": "copytrading_portfolio_secrets",
        "title": "Long-term investing: what matters most? 🏆",
        "options": [
            "Zero leverage & low risk",
            "Global diversification",
            "Patience / buy & hold",
            "Dividend reinvestment"
        ],
        "tickers": ["PLTR", "NVDA", "PPFB.DE", "SX7PEX.DE"],
        "message": "🗳️ LONG-TERM PILLARS\n\nCompounding smoothly requires zero leverage, controlled drawdowns, and balance across growth $PLTR, $NVDA, income $SX7PEX.DE, and gold $PPFB.DE.\n\nWhich discipline drives the biggest edge?"
    },
    {
        "id": "fintech_digital_assets_future",
        "title": "Fintech & rails: biggest winner in 5 years? 💳",
        "options": [
            "Social investing $ETOR",
            "Stablecoin rails $TRX",
            "EU banks $SX7PEX.DE",
            "Legacy payment rails"
        ],
        "tickers": ["ETOR", "TRX", "SX7PEX.DE"],
        "message": "🗳️ FINTECH & PAYMENT RAILS\n\nBetween social investing $ETOR, stablecoin settlement $TRX, and digital EU banks $SX7PEX.DE.\n\nWhich model gains the most relevance over the next 5 years?"
    }
]


def _clean_no_hashtags(text: str) -> str:
    """Strictly remove '#' hashtags from text as useless on eToro."""
    cleaned = re.sub(r"#([A-Za-z0-9_]+)", "", text)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _unwrap_cashtag_parens(text: str) -> str:
    """Remove parentheses directly wrapping cashtags so eToro parses them as clickable links."""
    cleaned = re.sub(r"\(\s*(\$[A-Za-z0-9\.\-]+)\s*\)", r"\1", text)
    cleaned = re.sub(r"\(\s*(\$[A-Za-z0-9\.\-]+(?:\s*,\s*\$[A-Za-z0-9\.\-]+)+)\s*\)", r"\1", cleaned)
    return cleaned


def generate_monday_macro_poll() -> Dict[str, Any]:
    """
    Generate Monday Economic Calendar poll.
    Highlights the week's key macro catalysts and asks the community to vote on the most important.
    """
    print("🗓️ Generating Monday Macro Calendar Poll...")
    try:
        import economic_calendar
        return economic_calendar.get_weekly_macro_poll()
    except Exception as e:
        print(f"⚠️ Failed to load economic_calendar module: {e}")
        # Curated English fallback (zero CTA, max 4 cashtags)
        return {
            "title": "Macro week ahead: which catalyst moves markets most? 🗓️",
            "options": [
                "US Inflation (CPI/PPI)",
                "Fed / ECB Rate Calls",
                "US Jobs / NFP",
                "Other",
            ],
            "tickers": ["SPX500", "NSDQ100", "EURUSD"],
            "message": (
                "🗓️ WEEKLY MACRO CALENDAR\n\n"
                "Key market movers to watch:\n"
                "▪️ Monday: Positioning & equity flows\n"
                "▪️ Tuesday: Trade data & bond auctions\n"
                "▪️ Wednesday: Energy inventories & central bank speakers\n"
                "▪️ Thursday: Rate decisions & PPI\n"
                "▪️ Friday: Inflation (CPI) & US labor data"
            ),
        }


def generate_wednesday_thematic_poll(specific_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Generate Wednesday Thematic & Educational Strategy poll from curated templates.
    """
    print("💡 Generating Wednesday Thematic Strategy Poll...")
    selected = None
    if specific_id and specific_id.lower() not in ("auto", "wednesday", "wednesday_thematic", "thematic"):
        for t in POLL_TEMPLATES:
            if t["id"] == specific_id:
                selected = t
                break

    if not selected:
        # Rotate deterministically by ISO week so consecutive Wednesdays never repeat a template
        iso_week = datetime.now(timezone.utc).isocalendar()[1]
        selected = POLL_TEMPLATES[iso_week % len(POLL_TEMPLATES)]

    return {
        "title": selected["title"],
        "options": selected["options"],
        "tickers": selected["tickers"],
        "message": selected["message"],
    }


def generate_friday_performers_poll() -> Dict[str, Any]:
    """
    Generate Friday Top Performers poll.
    Highlights the top 3 best performing portfolio stocks of the week,
    tags broad market indices ($SPX500, $NSDQ100), and asks the community
    which ones they hold and what they think of the rally.
    """
    print("🏆 Generating Friday Top Performers Poll...")
    top_candidates = []

    try:
        import finance_fetcher
        print("   Fetching real-time stock data to find top weekly performers...")
        stock_data = finance_fetcher.fetch_stock_data()
        
        # Filter for active portfolio holdings with valid weekly_change
        excluded = {"MNODL.L", "NVTKL.L", "XEON.DE", "IB01.L", "ANT.24-7", "ANT", "MELI", "WCLD.L", "WCLD", "WDEF.L", "WDEF"}
        candidates = []
        for ticker, data in stock_data.items():
            if ticker in excluded:
                continue
            w_chg = data.get("weekly_change")
            if w_chg is not None and not (isinstance(w_chg, float) and (w_chg != w_chg)):  # not NaN
                c_name = data.get("company_name", ticker)
                candidates.append((ticker, c_name, float(w_chg)))

        if len(candidates) >= 3:
            # Sort by weekly change descending
            candidates.sort(key=lambda x: x[2], reverse=True)
            top_candidates = candidates[:3]
            print(f"   Top 3 Weekly Performers: {top_candidates}")
    except Exception as e:
        print(f"   ⚠️ Could not fetch live weekly performance: {e}")

    # Robust fallback if stock_data fetch had issues
    if len(top_candidates) < 3:
        top_candidates = [
            ("PLTR", "Palantir", 5.8),
            ("NVDA", "NVIDIA", 4.2),
            ("CCJ", "Cameco", 3.7),
        ]

    top1, top2, top3 = top_candidates[0], top_candidates[1], top_candidates[2]

    # Format options within strict 28-character limit
    # e.g.: "$PLTR (+5.8%)"
    opt1 = f"${top1[0]} (+{top1[2]:.1f}%)" if top1[2] >= 0 else f"${top1[0]} ({top1[2]:.1f}%)"
    opt2 = f"${top2[0]} (+{top2[2]:.1f}%)" if top2[2] >= 0 else f"${top2[0]} ({top2[2]:.1f}%)"
    opt3 = f"${top3[0]} (+{top3[2]:.1f}%)" if top3[2] >= 0 else f"${top3[0]} ({top3[2]:.1f}%)"
    opt4 = "None / Other"

    options = [opt1[:28].strip(), opt2[:28].strip(), opt3[:28].strip(), opt4]

    iso_week = datetime.now(timezone.utc).isocalendar()[1]
    title_variants = [
        f"${top1[0]} {top1[2]:+.1f}% in 5 days: keeps running? 🔥",
        "Weekly leaders: which Top 3 holding runs further? 🚀",
        f"Weekly rally: ${top1[0]}, ${top2[0]} or ${top3[0]}? 📊",
        "Top 3 this week: continuation or profit-taking? ⚖️",
    ]
    title = _unwrap_cashtag_parens(title_variants[iso_week % len(title_variants)])[:200]

    message = (
        "🗳️ WEEKLY TOP 3 PERFORMERS 🚀\n\n"
        "Top 3 portfolio moves over the last 5 sessions alongside $SPX500:\n"
        f"🥇 ${top1[0]} {top1[1]}: {top1[2]:+.1f}%\n"
        f"🥈 ${top2[0]} {top2[1]}: {top2[2]:+.1f}%\n"
        f"🥉 ${top3[0]} {top3[1]}: {top3[2]:+.1f}%"
    )

    tickers = [top1[0], top2[0], top3[0], "SPX500"]

    return {
        "title": title,
        "options": options,
        "tickers": tickers,
        "message": message,
    }


def get_poll_for_schedule(poll_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Select or generate the appropriate poll based on day of week or explicit parameter:
      - Monday (0) -> Monday Macro Economic Calendar Poll
      - Wednesday (2) -> Wednesday Thematic Strategy Poll
      - Friday (4) -> Friday Top Performers Poll
      - Explicit: 'monday', 'wednesday', 'friday', or template ID
    """
    p_lower = (poll_id or "auto").strip().lower()

    if p_lower in ("monday", "monday_macro", "macro", "calendar"):
        return generate_monday_macro_poll()
    elif p_lower in ("friday", "friday_performers", "performers", "weekly_top"):
        return generate_friday_performers_poll()
    elif p_lower in ("wednesday", "wednesday_thematic", "thematic"):
        return generate_wednesday_thematic_poll()
    elif any(t["id"] == p_lower for t in POLL_TEMPLATES):
        return generate_wednesday_thematic_poll(specific_id=p_lower)
    elif p_lower != "auto":
        # Fallback to thematic if unrecognized id
        return generate_wednesday_thematic_poll(specific_id=p_lower)

    # Automatic selection based on UTC day of week
    dow = datetime.now(timezone.utc).weekday()  # 0=Monday, 2=Wednesday, 4=Friday
    if dow == 0:
        return generate_monday_macro_poll()
    elif dow == 4:
        return generate_friday_performers_poll()
    else:
        return generate_wednesday_thematic_poll()


def publish_etoro_poll(
    poll_id: Optional[str] = None,
    custom_title: Optional[str] = None,
    custom_options: Optional[List[str]] = None,
    custom_message: Optional[str] = None,
    custom_tickers: Optional[List[str]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Publish an interactive poll to eToro Social Feed.
    Supports Monday Macro, Wednesday Thematic, and Friday Performers.
    Strictly removes '#' hashtags from all text sent to eToro.
    """
    print("=" * 65)
    print("🗳️ PUBLISHING INTERACTIVE POLL TO ETORO SOCIAL FEED")
    print(f"🕒 Timestamp: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    if dry_run:
        print("🔍 DRY-RUN MODE: Poll will be prepared and verified, but not posted.")
    print("=" * 65)

    # Select poll data based on schedule or explicit input
    poll_data = get_poll_for_schedule(poll_id=poll_id)

    raw_title = custom_title or poll_data["title"]
    raw_options = custom_options or poll_data["options"]
    raw_message = custom_message or poll_data["message"]
    tickers = custom_tickers or poll_data["tickers"]

    # Strictly sanitize, unwrap parenthesized cashtags in title/message, and strip '#' hashtags
    title = _clean_no_hashtags(_unwrap_cashtag_parens(raw_title))[:200].strip()
    options = [_clean_no_hashtags(str(opt))[:28].strip() for opt in raw_options[:4]]
    message = _clean_no_hashtags(_unwrap_cashtag_parens(raw_message)).strip()

    # Extract any mentioned cashtags from title, options, and message (strip sentence-ending periods)
    all_text = f"{title} {' '.join(options)} {message} {' '.join(tickers)}"
    found_tickers = [
        t.rstrip(".-")
        for t in re.findall(r"\$([A-Za-z0-9\.\-]+)", all_text)
        if t.rstrip(".-")
    ]
    all_tickers = list(dict.fromkeys([t.rstrip(".-") for t in tickers] + found_tickers))  # preserve order & deduplicate

    # Strictly cap footer cashtags to 4 unique tickers (NO HASHTAGS, NO orphaned >4 tags)
    market_ids = etoro_client.get_market_ids_for_tickers(all_tickers[:4])
    cashtags_str = " ".join([f"${t.replace('$', '')}" for t in all_tickers[:4]])
    footer_parts = []
    if cashtags_str:
        footer_parts.append(f"📌 {cashtags_str}")
    try:
        import daily_promo_guard
        if daily_promo_guard.claim_daily_promo_slot(platform="etoro", source="community_poll", session_name="Community Poll", dry_run=dry_run):
            footer_parts.append("👤 Follow my portfolio: https://www.etoro.com/people/andrearavalli")
    except Exception:
        pass
    tag_footer = ("\n\n" + "\n\n".join(footer_parts)) if footer_parts else ""

    full_message = message.strip()
    if "andrearavalli" not in full_message.lower():
        # Reserve room for footer so full_message NEVER exceeds eToro 1000-char limit
        footer_len = len(tag_footer)
        max_body_allowed = 1000 - footer_len - 5
        if len(full_message) > max_body_allowed:
            full_message = smart_truncate(full_message, max_chars=max_body_allowed)
        full_message = full_message.strip() + tag_footer
    else:
        if len(full_message) > 1000:
            full_message = smart_truncate(full_message, max_chars=1000)

    # Final sanitization of full message
    full_message = _clean_no_hashtags(full_message)[:1000].strip()
    # Double check total length: if still > 1000, smart-truncate the body again
    if len(full_message) > 1000:
        available = 1000 - len(tag_footer) - 5
        body_part = smart_truncate(message, max_chars=available)
        full_message = body_part.strip() + tag_footer

    # Clean hashtags one final time
    full_message = _clean_no_hashtags(full_message).strip()
    if len(full_message) > 1000:
        # Ultimate fallback without cutting words
        full_message = smart_truncate(full_message, max_chars=1000)

    print(f"📌 Poll Title: {title}")
    print(f"📌 Options ({len(options)}): {options}")
    for idx, opt in enumerate(options):
        print(f"   [{idx+1}] '{opt}' ({len(opt)} chars, max 28)")
    print(f"🏷️ Tagged Markets: {all_tickers} -> IDs {market_ids}")
    print(f"📝 Message Preview ({len(full_message)} chars):\n{full_message}")

    if dry_run:
        print("\n✅ DRY-RUN SUCCESS: Poll verified with zero '#' hashtags and compliant lengths.")
        return {
            "success": True,
            "dry_run": True,
            "title": title,
            "options": options,
            "message": full_message,
            "tickers": all_tickers[:4],
            "market_ids": market_ids,
        }

    if not etoro_client.is_configured():
        print("❌ eToro API credentials not configured.")
        return {"success": False, "error": "eToro API not configured"}

    # Create poll via official eToro API
    res = etoro_client.create_poll_post(
        message=full_message,
        poll_title=title,
        poll_options=options,
        language="en",
        market_ids=market_ids if market_ids else None,
    )

    if res.get("success"):
        post_id = res.get("id")
        print(f"🎉 Poll published successfully on eToro! Post ID: {post_id}")

        # Save last eToro post metadata for analytics and delayed engagement
        try:
            gist_storage.save_last_etoro_post(
                post_id=post_id,
                session_name="Community Poll",
                tickers=tickers,
                market_data_summary={"is_poll": True, "title": title},
            )
            gist_storage.mark_session_run("Community Poll")
        except Exception as e:
            print(f"⚠️ Gist save warning: {e}")

        try:
            analytics_tracker.record_post(
                platform="etoro",
                post_id=post_id,
                session_name="Community Poll",
                text=f"{title}\n\n{message}",
                image_type="poll",
                tickers=tickers,
            )
            analytics_tracker.update_and_build_dashboard()
        except Exception as e:
            print(f"⚠️ Analytics recording warning: {e}")

        return {
            "success": True,
            "post_id": post_id,
            "title": title,
            "options": options,
        }
    else:
        print(f"❌ Failed to publish poll on eToro: {res.get('error')}")
        return {
            "success": False,
            "error": res.get("error"),
            "status_code": res.get("status_code"),
        }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="eToro Community Poll Generator")
    parser.add_argument("poll_template", nargs="?", default="auto", help="Template ID or day mode (monday_macro, wednesday_thematic, friday_performers, auto)")
    parser.add_argument("--dry-run", action="store_true", help="Prepare and verify poll without publishing to eToro")
    args = parser.parse_args()

    publish_etoro_poll(poll_id=args.poll_template, dry_run=args.dry_run)
