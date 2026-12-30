#!/usr/bin/env python3
"""
Dynamic Cross-Link Comments Generator & Scheduler for eToro
===========================================================
Publishes 3 curated, dynamic cross-link comments on an eToro recap post.
Each comment focuses on EXACTLY ONE SINGLE ASSET from a specific category:
  • Comment 1/3: Single AI & Tech Asset (e.g. $PLTR, $NVDA, $MRVL, $TSM, $MSFT, $GOOG, $AVGO, $AMZN)
  • Comment 2/3: Single Defensive, Healthcare, Energy or Value Asset (e.g. $LLY, $AZN.L, $CCJ, $ENI.MI, $PRY.MI, $ENEL.MI, $VOW3.DE, $ULVR.L)
  • Comment 3/3: Single ETF & Macro Strategy Asset (e.g. $SX7PEX.DE, $INDO.PA, $IEUR)

Features:
  - Rotates dynamically across sessions and days (or picks top movers).
  - Highlights specific portfolio thesis, competitive moat and catalysts.
  - English-only, zero CTAs.
"""

import os
import sys
import time
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

# Load local .env if available
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')):
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ[k.strip()] = v.strip()

import etoro_client
from etoro_sender import _strip_html

# ── 1. ASSET PROFILES BY CATEGORY ─────────────────────────────────────────────

AI_TECH_PROFILES = {
    "PLTR": {
        "name": "Palantir Technologies",
        "emoji": "🛡️",
        "role": "AIP Platform & Government Defense Software",
        "thesis": "Deep footprint in U.S. government and intelligence contracts, with accelerating commercial adoption of its AIP platform.",
        "driver": "Strong Rule-of-40 operating margins (>60%), debt-free balance sheet, net cash cushion, and solid net dollar retention.",
        "question": "How durable is AIP monetization inside large commercial enterprises?"
    },
    "NVDA": {
        "name": "NVIDIA Corporation",
        "emoji": "🤖",
        "role": "Data Center GPU Silicon & AI Architectures",
        "thesis": "De facto leader in AI training and inference GPUs (Blackwell and Vera Rubin roadmap), backed by a deep CUDA software moat.",
        "driver": "Gross margins above 70% and multi-year compute demand anchored by global hyperscaler capex.",
        "question": "Will hyperscaler compute capex continue surprising to the upside over the next few quarters?"
    },
    "AMD": {
        "name": "Advanced Micro Devices",
        "emoji": "💻",
        "role": "Instinct AI Accelerators & EPYC Server CPUs",
        "thesis": "Credible #2 challenger to NVIDIA in accelerated compute with next-gen Instinct accelerators (MI350/MI400) and EPYC server share gains.",
        "driver": "Cloud adoption across Microsoft, Meta, and Oracle alongside a maturing open-source ROCm software stack.",
        "question": "Can AMD capture meaningful share in AI inference workloads?"
    },
    "MRVL": {
        "name": "Marvell Technology",
        "emoji": "📊",
        "role": "Data Center Interconnects & Custom AI Silicon",
        "thesis": "Leader in high-speed PAM4 optical interconnects and custom ASICs enabling large-scale AI clusters.",
        "driver": "Rapidly expanding AI infrastructure revenue driven by electro-optical connectivity and high-performance storage.",
        "question": "Is optical networking the underappreciated bottleneck in scaling AI data centers?"
    },
    "TSM": {
        "name": "Taiwan Semiconductor (TSMC)",
        "emoji": "🏭",
        "role": "Leading-Edge Semiconductor Foundry",
        "thesis": "Manufactures over 90% of the world's most advanced 3nm and 2nm chips with industry-leading yields and execution.",
        "driver": "Operating margins above 42% and geographic fab expansion across the U.S., Japan, and Europe.",
        "question": "How defensible is TSMC's leading-edge process moat over the next five years?"
    },
    "MSFT": {
        "name": "Microsoft Corporation",
        "emoji": "💻",
        "role": "Azure Cloud & Enterprise AI Ecosystem",
        "thesis": "Deep integration of Copilot and Azure OpenAI across Windows, Office 365, and mission-critical enterprise workflows.",
        "driver": "AAA credit rating, massive free cash flow, and steady double-digit cloud growth.",
        "question": "Is Copilot enterprise distribution enough to keep Azure at the center of AI adoption?"
    },
    "GOOG": {
        "name": "Alphabet (Google)",
        "emoji": "🔍",
        "role": "Search, Google Cloud & Gemini AI",
        "thesis": "Global search dominance (>90% share), YouTube video leadership, and accelerating Google Cloud growth powered by Gemini AI.",
        "driver": "Fortress balance sheet with >$100B cash, growing dividend, and large ongoing share buybacks.",
        "question": "How well is Alphabet navigating the shift from traditional search to generative AI?"
    },
    "AVGO": {
        "name": "Broadcom Inc",
        "emoji": "🔌",
        "role": "AI Networking Switches & Hyperscaler Custom Silicon",
        "thesis": "Dominant share in high-speed AI Ethernet switching (Tomahawk) paired with high-margin VMware enterprise software.",
        "driver": "Record EBITDA margins (>60%) and strong pricing power on custom silicon for hyperscalers.",
        "question": "Is custom silicon + networking the cleanest way to play AI infrastructure margins?"
    },
    "AMZN": {
        "name": "Amazon.com Inc",
        "emoji": "📦",
        "role": "AWS Cloud & Global Logistics Backbone",
        "thesis": "AWS cloud and AI backbone paired with rapidly expanding high-margin digital advertising and retail automation.",
        "driver": "Surging free cash flow driven by fulfillment density and robotics efficiency gains.",
        "question": "Can AWS retain its cloud infrastructure edge as enterprise AI workloads scale?"
    },
    "BESI.NV": {
        "name": "BE Semiconductor Industries",
        "emoji": "🔬",
        "role": "Hybrid Bonding & Advanced Packaging Tools",
        "thesis": "Near-monopoly position in die-to-wafer hybrid bonding essential for next-gen AI chiplets and HBM memory.",
        "driver": "Industry-leading operating margins and deep partnerships with TSMC and top global foundries.",
        "question": "Will advanced packaging become as critical as lithography for AI chip scaling?"
    },
    "ETOR": {
        "name": "eToro Group Ltd",
        "emoji": "🏛️",
        "role": "Global Social & Copy Investing Platform",
        "thesis": "Scalable multi-asset fintech spanning equities, ETFs, crypto, and Copy Trading with global network effects.",
        "driver": "Trading volume expansion, regulated market footprint, and sticky retail community engagement.",
        "question": "Which product feature matters most for the next phase of social investing?"
    }
}

DEFENSIVE_VALUE_PROFILES = {
    "LLY": {
        "name": "Eli Lilly & Co",
        "emoji": "💊",
        "role": "Pharma Innovation & GLP-1 Therapies",
        "thesis": "Global leader in obesity and diabetes treatments (Mounjaro and Zepbound) backed by durable secular demand.",
        "driver": "Massive addressable market (>$100B), long patent runway, and heavy manufacturing capacity expansion.",
        "question": "How long can GLP-1 innovation sustain premium healthcare growth rates?"
    },
    "CCJ": {
        "name": "Cameco Corporation",
        "emoji": "⚡",
        "role": "Uranium Mining & Clean Nuclear Fuel",
        "thesis": "Tier-1 low-cost mining assets (McArthur River) backed by multi-year utility supply contracts.",
        "driver": "Structural primary supply deficit and growing 24/7 baseload nuclear power demand for AI data centers.",
        "question": "Is nuclear baseload power becoming unavoidable for grid reliability and AI growth?"
    },
    "ENI.MI": {
        "name": "Eni S.p.A.",
        "emoji": "⛽",
        "role": "Integrated Energy Major & Satellite Strategy",
        "thesis": "Low upstream break-even (<$30 Brent), strong exploration track record, and value unlock via satellite units (Plenitude, Enilive).",
        "driver": "High dividend yield (>6.5%), quarterly distributions, and ongoing share buybacks.",
        "question": "Is Eni's satellite model an effective way to fund decarbonization while returning cash?"
    },
    "PRY.MI": {
        "name": "Prysmian S.p.A.",
        "emoji": "🔌",
        "role": "Electrification, Power Grids & Subsea Cables",
        "thesis": "Global leader in high-voltage subsea cables, offshore wind links, and dense data center cabling.",
        "driver": "Record high-voltage order backlog, high entry barriers, and expanded U.S. scale post-Encore Wire.",
        "question": "Are grid and cable bottlenecks one of the clearest multi-decade themes?"
    },
    "ULVR.L": {
        "name": "Unilever PLC",
        "emoji": "🧴",
        "role": "Consumer Staples & Global Power Brands",
        "thesis": "Portfolio of 30 Power Brands used daily worldwide, combining pricing power with emerging-market reach.",
        "driver": "Predictable defensive cash flows, reliable quarterly dividend, and tighter margin discipline.",
        "question": "Do global staples still play a vital stabilizing role alongside high-beta AI stocks?"
    },
    "ENEL.MI": {
        "name": "Enel S.p.A.",
        "emoji": "💡",
        "role": "Global Utility & Regulated Power Networks",
        "thesis": "Refocused on core Italy/Spain markets with steady deleveraging and a large base of low-volatility regulated grid revenues.",
        "driver": "Stable, growing dividend policy backed by long-term power grid electrification.",
        "question": "Are regulated utilities attractive total-return anchors while rates normalize?"
    },
    "VOW3.DE": {
        "name": "Volkswagen AG",
        "emoji": "🚗",
        "role": "Global Auto Manufacturer & EV Transition",
        "thesis": "Global scale across iconic brands (Porsche, Audi, VW), shifting toward unified software/EV architectures.",
        "driver": "Deep valuation discount, cost-efficiency restructuring plan, and disciplined capital returns.",
        "question": "Can legacy European automakers close the cost gap with Chinese and U.S. EV peers?"
    },
    "ABBV": {
        "name": "AbbVie Inc",
        "emoji": "💉",
        "role": "Immunology, Oncology & Dividends",
        "thesis": "Global pharma leader that successfully navigated the Humira cliff through rapid Skyrizi and Rinvoq growth.",
        "driver": "Durable free cash flow and Dividend King track record of annual payout increases.",
        "question": "In healthcare, do dividend growers like AbbVie balance high-multiple biotech risk well?"
    },
    "AZN.L": {
        "name": "AstraZeneca PLC",
        "emoji": "🧬",
        "role": "Precision Oncology & Rare Diseases",
        "thesis": "One of the deepest oncology pipelines (ADCs and Tagrisso), paired with Alexion rare-disease durability and EM scale.",
        "driver": "Continuous regulatory catalysts and steady long-term top-line expansion.",
        "question": "How attractive is precision oncology as a multi-year core pharma allocation?"
    },
    "GLEN.L": {
        "name": "Glencore PLC",
        "emoji": "⛏️",
        "role": "Copper, Critical Metals & Commodity Trading",
        "thesis": "Direct copper and transition-metal leverage for grids, EVs, and data centers, buffered by counter-cyclical trading.",
        "driver": "Structural copper supply constraints and disciplined shareholder capital returns.",
        "question": "Is copper one of the tightest strategic commodities heading into the next decade?"
    },
    "WMT": {
        "name": "Walmart Inc.",
        "emoji": "🛒",
        "role": "Defensive Retail, E-Commerce & Automation",
        "thesis": "Unmatched U.S. distribution scale, supplier leverage, and rising high-margin digital advertising revenue.",
        "driver": "Counter-cyclical grocery resilience and fulfillment automation lifting operating margins.",
        "question": "Does Walmart's e-commerce and ad pivot justify a higher defensive multiple?"
    }
}

ETF_MACRO_PROFILES = {
    "SX7PEX.DE": {
        "name": "iShares STOXX Europe 600 Banks ETF",
        "emoji": "🏛️",
        "role": "High-Yield European Banking Sector",
        "thesis": "Broad exposure to major European banks with strong CET1 ratios (>15%) and contained credit losses.",
        "driver": "Generous dividends and recurring share buybacks supporting total shareholder yield.",
        "question": "Is a diversified bank ETF preferable to picking individual European lenders?"
    },
    "INDO.PA": {
        "name": "Amundi MSCI Indonesia ETF",
        "emoji": "🌴",
        "role": "Emerging Markets & Critical Minerals",
        "thesis": "Targeted exposure to Southeast Asian demographics and Indonesia's key role in nickel and battery supply chains.",
        "driver": "Resilient real GDP growth and macro diversification outside Western markets.",
        "question": "How much weight belongs in selective Asian emerging markets for long-term diversification?"
    },
    "IEUR": {
        "name": "iShares Core MSCI Europe ETF",
        "emoji": "🌍",
        "role": "Diversified Core European Equities",
        "thesis": "Broad, low-cost exposure to leading European multinationals at historically discounted valuations.",
        "driver": "Wide geographic and sector diversification with minimal management fees.",
        "question": "Do lower European equity multiples provide a meaningful margin of safety vs Wall Street?"
    },
    "PPFB.DE": {
        "name": "iShares Physical Gold ETC",
        "emoji": "🥇",
        "role": "Safe Haven & Inflation / Geopolitical Hedge",
        "thesis": "100% physically backed allocated gold bars helping decorrelate equity risk during macro or currency stress.",
        "driver": "Structural central bank accumulation and hedge against sovereign debt expansion.",
        "question": "What target weight makes sense for physical gold inside a multi-asset portfolio?"
    },
    "IQQL.DE": {
        "name": "iShares Listed Private Equity ETF",
        "emoji": "🔥",
        "role": "Listed Private Equity & Alternative Managers",
        "thesis": "Liquid access to global alternative asset managers (Blackstone, KKR, Apollo, 3i Group) and private markets.",
        "driver": "Recurring fee streams on AUM and cyclical tailwinds from IPO/M&A activity.",
        "question": "Do listed PE ETFs offer a practical way to access private-market returns?"
    },
    "VOF.L": {
        "name": "VinaCapital Vietnam Opportunity Fund",
        "emoji": "🌏",
        "role": "Manufacturing Growth & Frontier Markets",
        "thesis": "Selective exposure to leading Vietnamese businesses benefiting from Asian supply-chain diversification.",
        "driver": "Sustained FDI inflows, solid GDP growth, and expanding domestic middle-class consumption.",
        "question": "Does Vietnam stand out as a top manufacturing-growth market over the next 5 years?"
    }
}


# ── 2. DYNAMIC COMMENT SELECTION & FORMATTING ─────────────────────────────────

def select_dynamic_assets(
    session_name: Optional[str] = None,
    date_seed: Optional[datetime] = None,
    market_data: Optional[Dict[str, Any]] = None
) -> Tuple[str, str, str]:
    """
    Select 1 AI stock, 1 Defensive stock, and 1 ETF.
    Uses daily mover performance if available, falling back to deterministic session rotation.
    """
    now = date_seed or datetime.now(timezone.utc)
    day_of_year = now.timetuple().tm_yday
    
    # Session offset for variety throughout the day
    session_offset = 0
    if session_name:
        s_lower = session_name.lower()
        if "european" in s_lower or "eu_open" in s_lower:
            session_offset = 0
        elif "stock focus" in s_lower or "focus" in s_lower:
            session_offset = 1
        elif "u.s. market open" in s_lower or "us_open" in s_lower:
            session_offset = 2
        elif "u.s. market close" in s_lower or "us_close" in s_lower:
            session_offset = 3
        elif "weekly" in s_lower:
            session_offset = 4

    ai_keys = list(AI_TECH_PROFILES.keys())
    def_keys = list(DEFENSIVE_VALUE_PROFILES.keys())
    etf_keys = list(ETF_MACRO_PROFILES.keys())

    ai_selected = None
    def_selected = None
    etf_selected = None

    if market_data and isinstance(market_data, dict):
        def _best_mover(keys: List[str]) -> Optional[str]:
            valid = []
            for k in keys:
                if k in market_data and isinstance(market_data[k], dict):
                    chg = market_data[k].get("daily_change", 0.0)
                    valid.append((k, abs(chg)))
            if valid:
                valid.sort(key=lambda x: x[1], reverse=True)
                return valid[0][0]
            return None

        ai_selected = _best_mover(ai_keys)
        def_selected = _best_mover(def_keys)
        etf_selected = _best_mover(etf_keys)

    if not ai_selected:
        ai_idx = (day_of_year * 2 + session_offset) % len(ai_keys)
        ai_selected = ai_keys[ai_idx]

    if not def_selected:
        def_idx = (day_of_year * 3 + session_offset + 1) % len(def_keys)
        def_selected = def_keys[def_idx]

    if not etf_selected:
        etf_idx = (day_of_year + session_offset + 2) % len(etf_keys)
        etf_selected = etf_keys[etf_idx]

    return ai_selected, def_selected, etf_selected


def build_dynamic_cross_link_comments(
    session_name: Optional[str] = None,
    date_seed: Optional[datetime] = None,
    market_data: Optional[Dict[str, Any]] = None
) -> List[Dict[str, str]]:
    """
    Generate 3 distinct, concise English comments (zero CTAs).
    Comment 1: Exactly 1 AI/Tech stock
    Comment 2: Exactly 1 Defensive/Value/Energy stock
    Comment 3: Exactly 1 ETF
    """
    ai_ticker, def_ticker, etf_ticker = select_dynamic_assets(
        session_name=session_name,
        date_seed=date_seed,
        market_data=market_data
    )

    p_ai = AI_TECH_PROFILES[ai_ticker]
    p_def = DEFENSIVE_VALUE_PROFILES[def_ticker]
    p_etf = ETF_MACRO_PROFILES[etf_ticker]

    c1_text = f"""💡 1/3 AI & TECH FOCUS: ${ai_ticker} ({p_ai['name']}) {p_ai['emoji']}
↳ Portfolio role: {p_ai['role']}
↳ Core thesis: {p_ai['thesis']}
↳ Key drivers: {p_ai['driver']}"""

    c2_text = f"""🛡️ 2/3 DEFENSIVE & QUALITY FOCUS: ${def_ticker} ({p_def['name']}) {p_def['emoji']}
↳ Portfolio role: {p_def['role']}
↳ Core thesis: {p_def['thesis']}
↳ Key drivers: {p_def['driver']}"""

    c3_text = f"""🏛️ 3/3 ETF & MACRO FOCUS: ${etf_ticker} ({p_etf['name']}) {p_etf['emoji']}
↳ Portfolio role: {p_etf['role']}
↳ Core thesis: {p_etf['thesis']}
↳ Key drivers: {p_etf['driver']}"""

    return [
        {"name": f"AI Focus (${ai_ticker})", "text": c1_text, "ticker": ai_ticker, "category": "AI"},
        {"name": f"Defensive Focus (${def_ticker})", "text": c2_text, "ticker": def_ticker, "category": "Defensive"},
        {"name": f"ETF Focus (${etf_ticker})", "text": c3_text, "ticker": etf_ticker, "category": "ETF"},
    ]


# ── 3. EXECUTION RUNNER ───────────────────────────────────────────────────────

def run_comments_sequence(
    post_id: str,
    interval_seconds: int = 5,
    session_name: Optional[str] = None,
    market_data: Optional[Dict[str, Any]] = None
):
    """
    Publish all 3 specialized comments spaced by `interval_seconds` (default 5s).
    """
    comments = build_dynamic_cross_link_comments(
        session_name=session_name,
        market_data=market_data
    )

    print("=" * 60)
    print(f"🚀 STARTING DYNAMIC 3-COMMENT CROSSLINKING SEQUENCE ON POST: {post_id}")
    print(f"⏱️ Interval between comments: {interval_seconds}s")
    for idx, c in enumerate(comments, 1):
        print(f"   • Comment {idx}: {c['name']}")
    print("=" * 60)

    if not etoro_client.is_configured():
        print("❌ eToro API not configured. Exiting.")
        return

    for idx, c in enumerate(comments, 1):
        clean_msg = _strip_html(c["text"])
        print(f"\n[{datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}] 💬 Publishing Comment {idx}/3 ({c['name']})...")
        
        res = etoro_client.add_post_comment(
            post_id=post_id,
            message=clean_msg,
            language="en"
        )
        
        if res.get("success"):
            print(f"✅ Comment {idx} posted successfully! ID: {res.get('id')}")
        else:
            print(f"❌ Comment {idx} failed: {res.get('error')}")

        if idx < len(comments):
            print(f"⏳ Waiting {interval_seconds}s before next comment...")
            time.sleep(interval_seconds)

    print("\n" + "=" * 60)
    print("🎉 ALL 3 CROSSLINKING COMMENTS COMPLETED SUCCESSFULLY!")
    print("=" * 60)


if __name__ == "__main__":
    target_post = sys.argv[1] if len(sys.argv) > 1 else "41f4c7dc-402a-4ce6-a7fe-49b819f074d2"
    delay = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    
    print("\n📋 PREVIEW OF DYNAMIC 3-TYPE COMMENTS:\n")
    sample_comments = build_dynamic_cross_link_comments(session_name="U.S. market open")
    for i, c in enumerate(sample_comments, 1):
        print(f"--- COMMENT {i} ({c['name']}) ---")
        print(c["text"])
        print()
