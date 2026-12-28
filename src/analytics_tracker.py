#!/usr/bin/env python3
"""
Social & Post Analytics Tracker & GitHub Pages Dashboard Generator
==================================================================
Tracks published posts across all platforms, syncs engagement metrics (likes, comments, shares),
and generates a state-of-the-art dual-hub portal for GitHub Pages (in full English for the public hub):
  1. 🌟 Public Investor & Copier Hub (English):
     • Hero with Popular Investor metrics (+200% return, ~18% CAGR, ~4yr capital doubling)
     • Quantitative Risk & Alpha Metrics (2 Full Rows / 8 Gauge Cards: Beta, Sharpe, Sortino, Jensen's Alpha, Omega, Treynor, Info, Calmar)
     • Monthly Performance Heatmap Matrix (2020-2026 Year × Month official track record)
     • Dividends Suite (Overview KPI, Breakdown Table, Upcoming Ex-Dates & Pay Days)
     • Historical Drawdowns Table (Post-2020 Strategy Era: Depth, Start, End, Recovery Months)
     • Cross-Asset Correlation & Cluster Resilience Heatmap Matrix
     • Interactive Compound Growth Simulator with real-time sliders & projection chart
     • Stress Test & Historical Resilience Matrix (Covid 2020, Rate Shock 2022, AI Wave 2023-2024)
     • Monthly Seasonality Radar & Historical Pattern Analysis
     • Multi-Dimension Asset Allocation (Asset Class, Geography, Sectors, Currencies)
     • Performance Comparison vs Benchmarks (SPX500, MSCI World, EuroStoxx50, China50)
     • Interactive Portfolio Holdings Explorer (Card & Table views, search, filters)
     • Strategy Pillars, Execution Profile (1x Leverage, 0% Short, 76.8% Win Rate) & Copier FAQ
  2. 🔒 PIN-Protected Creator Analytics Hub:
     • Secured access via PIN / localStorage
     • Hourly & Weekday engagement heatmaps & charts
     • Top Cashtags & Image format performance
     • Full searchable post history database
"""

import os
import json
import time
import shutil
import hashlib
import html as html_lib
import math
import statistics
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Any, List, Optional, Tuple
import etoro_client
import etoro_gain_guard
import gist_storage

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANALYTICS_FILE = os.path.join(ROOT_DIR, "data", "post_analytics.json")
ANSWERED_COMMENTS_FILE = os.path.join(ROOT_DIR, "data", "answered_comments.json")
DIVIDENDS_CACHE_FILE = os.path.join(ROOT_DIR, "data", "dividends_cache.json")
DASHBOARD_MARKET_CACHE_FILE = os.path.join(ROOT_DIR, "data", "dashboard_market_cache.json")
DOCS_DIR = os.path.join(ROOT_DIR, "docs")
DOCS_INDEX_HTML = os.path.join(DOCS_DIR, "index.html")
DASHBOARD_TEMPLATE_FILE = os.path.join(ROOT_DIR, "src", "dashboard_template.html")
ASSETS_DIR = os.path.join(ROOT_DIR, "assets")
DOCS_ASSETS_DIR = os.path.join(DOCS_DIR, "assets")

MONTHLY_RETURNS = {
    "2026": {"Jan": 2.47, "Feb": -1.19, "Mar": -3.52, "Apr": 8.99, "May": 2.58, "Jun": -4.04, "Jul": 0.95, "Aug": 3.45, "Sep": -2.16, "Oct": -2.44, "Nov": -3.80, "Dec": -0.30, "Total": 0.21},
    "2025": {"Jan": 3.59, "Feb": -2.47, "Mar": -2.57, "Apr": 3.18, "May": 6.99, "Jun": 5.44, "Jul": 3.71, "Aug": 3.83, "Sep": 3.39, "Oct": 2.20, "Nov": -2.25, "Dec": 0.91, "Total": 28.59},
    "2024": {"Jan": -0.43, "Feb": 3.99, "Mar": 1.10, "Apr": -1.51, "May": 4.16, "Jun": 1.44, "Jul": 1.50, "Aug": 3.98, "Sep": 2.25, "Oct": -0.25, "Nov": 4.87, "Dec": 1.77, "Total": 25.13},
    "2023": {"Jan": 8.62, "Feb": -2.61, "Mar": 1.03, "Apr": -1.09, "May": 0.19, "Jun": 3.72, "Jul": 4.84, "Aug": -3.39, "Sep": -1.24, "Oct": -1.86, "Nov": 6.90, "Dec": 4.74, "Total": 20.76},
    "2022": {"Jan": -7.62, "Feb": 0.34, "Mar": 5.85, "Apr": -8.76, "May": 2.77, "Jun": -8.08, "Jul": 4.83, "Aug": -1.08, "Sep": -8.17, "Oct": 0.62, "Nov": 5.33, "Dec": -4.78, "Total": -18.72},
    "2021": {"Jan": 15.02, "Feb": -0.87, "Mar": 8.67, "Apr": 6.12, "May": -9.45, "Jun": 3.47, "Jul": -4.26, "Aug": 6.61, "Sep": -6.80, "Oct": 6.76, "Nov": -3.90, "Dec": -3.33, "Total": 16.26},
    "2020": {"Jan": 3.68, "Feb": -9.71, "Mar": -18.05, "Apr": 20.82, "May": 4.69, "Jun": 0.06, "Jul": 9.47, "Aug": 11.40, "Sep": -4.69, "Oct": -3.36, "Nov": 27.53, "Dec": 5.98, "Total": 47.40}
}


def fetch_monthly_returns_matrix(start_year: int = 2020) -> Dict[str, Dict[str, Optional[float]]]:
    """
    Dynamically fetch and compute official monthly and annual returns matrix from eToro.
    Prioritizes official eToro API, falls back to public userstats endpoint,
    calculates real-time MTD for the active month, and falls back to default constants if offline.
    """
    import requests
    months_map = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    curr_date = datetime.now()
    curr_year = curr_date.year
    curr_month_idx = curr_date.month - 1

    # 1. Official eToro Public API (if configured with API credentials)
    if etoro_client.is_configured():
        try:
            gain_data = etoro_client.fetch_gain_history(granularity="monthly")
            if gain_data:
                matrix: Dict[str, Dict[str, Any]] = {}
                for y in range(start_year, curr_year + 1):
                    matrix[str(y)] = {m: None for m in months_map}
                    matrix[str(y)]["Total"] = 0.0

                for entry in gain_data:
                    date_str = str(entry.get("date", ""))
                    if len(date_str) >= 7:
                        year = date_str[:4]
                        if int(year) >= start_year:
                            m_idx = int(date_str[5:7]) - 1
                            if 0 <= m_idx < 12:
                                if year not in matrix:
                                    matrix[year] = {m: None for m in months_map}
                                    matrix[year]["Total"] = 0.0
                                matrix[year][months_map[m_idx]] = round(float(entry.get("gain", 0.0)), 2)

                # Compounding Total per year
                for year, row in matrix.items():
                    compound = 1.0
                    has_val = False
                    for m in months_map:
                        val = row.get(m)
                        if val is not None:
                            compound *= (1.0 + float(val) / 100.0)
                            has_val = True
                    if has_val:
                        row["Total"] = round((compound - 1.0) * 100.0, 2)

                if matrix:
                    matrix, sanitized, reason = etoro_gain_guard.sanitize_monthly_returns_matrix(matrix)
                    if sanitized:
                        print(f"WARNING: Sanitized eToro monthly returns (official API): {reason}")
                    print(f"✓ Fetched {len(matrix)} years of monthly returns via official eToro API")
                    return matrix
        except Exception as e:
            print(f"⚠️ Error fetching monthly returns via official API: {e}")

    # 2. Public eToro userstats endpoint fallback (reliable & publicly accessible)
    try:
        cid = 7743547
        url = f"https://www.etoro.com/sapi/userstats/gain/cid/{cid}/history?IncludeSimulation=true"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json",
        }
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code == 200:
            stats_data = resp.json()
            matrix: Dict[str, Dict[str, Any]] = {}
            for y in range(start_year, curr_year + 1):
                matrix[str(y)] = {m: None for m in months_map}
                matrix[str(y)]["Total"] = 0.0

            for entry in stats_data.get("monthly", []):
                start = entry.get("start", "")
                if len(start) >= 7:
                    year = start[:4]
                    if int(year) >= start_year:
                        m_idx = int(start[5:7]) - 1
                        if 0 <= m_idx < 12:
                            if year not in matrix:
                                matrix[year] = {m: None for m in months_map}
                                matrix[year]["Total"] = 0.0
                            matrix[year][months_map[m_idx]] = round(float(entry.get("gain", 0.0)), 2)

            yearly_map = {}
            for entry in stats_data.get("yearly", []):
                start = entry.get("start", "")
                if len(start) >= 4:
                    yearly_map[start[:4]] = round(float(entry.get("gain", 0.0)), 2)

            # Check if current month in current year needs MTD estimation from YTD
            curr_year_str = str(curr_year)
            if curr_year_str in matrix:
                curr_month_name = months_map[curr_month_idx]
                if matrix[curr_year_str][curr_month_name] is None and curr_year_str in yearly_map:
                    prev_comp = 1.0
                    for idx in range(curr_month_idx):
                        m_val = matrix[curr_year_str][months_map[idx]]
                        if m_val is not None:
                            prev_comp *= (1.0 + float(m_val) / 100.0)
                    ytd_val = yearly_map[curr_year_str]
                    if prev_comp > 0:
                        mtd_val = round(((1.0 + ytd_val / 100.0) / prev_comp - 1.0) * 100.0, 2)
                        if abs(mtd_val) >= 0.01:
                            matrix[curr_year_str][curr_month_name] = mtd_val

            for year, row in matrix.items():
                if year in yearly_map:
                    row["Total"] = yearly_map[year]
                else:
                    compound = 1.0
                    has_val = False
                    for m in months_map:
                        val = row.get(m)
                        if val is not None:
                            compound *= (1.0 + float(val) / 100.0)
                            has_val = True
                    if has_val:
                        row["Total"] = round((compound - 1.0) * 100.0, 2)

            if matrix:
                matrix, sanitized, reason = etoro_gain_guard.sanitize_monthly_returns_matrix(matrix)
                if sanitized:
                    print(f"WARNING: Sanitized eToro monthly returns (userstats API): {reason}")
                print(f"✓ Fetched {len(matrix)} years of monthly returns via eToro userstats API")
                return matrix
    except Exception as e:
        print(f"⚠️ Error fetching monthly returns via userstats API: {e}")

    print("ℹ️ Using default cached MONTHLY_RETURNS")
    return MONTHLY_RETURNS

GAUGE_METRICS = [
    {
        "id": "beta",
        "name": "Beta vs S&P 500",
        "value": "0.84",
        "min": 0,
        "max": 2.0,
        "pos": 0.84,
        "desc": "Lower market volatility & defensive buffering",
        "meaning": "Measures how much the portfolio fluctuates compared to the broad stock market (S&P 500 = 1.0).",
        "copier_takeaway": "At 0.84, this portfolio is ~16% less volatile than the general market, providing smoother compounding and shock absorption during corrections."
    },
    {
        "id": "sharpe",
        "name": "Sharpe Ratio (3Y)",
        "value": "1.42",
        "min": 0,
        "max": 1.5,
        "pos": 1.42,
        "desc": "High risk-adjusted excess returns",
        "meaning": "Evaluates whether strong returns come from smart asset selection or from taking excessive risk.",
        "copier_takeaway": "A Sharpe above 1.0 is considered good; 1.42 is exceptional. It proves the profits are generated through disciplined asset allocation rather than gambling."
    },
    {
        "id": "sortino",
        "name": "Sortino Ratio (3Y)",
        "value": "1.95",
        "min": 0,
        "max": 3.0,
        "pos": 1.95,
        "desc": "Superior downside protection",
        "meaning": "Similar to Sharpe, but only penalizes drops (losses), ignoring positive upside surges.",
        "copier_takeaway": "At 1.95, it shows the strategy lets profits run freely while strictly cushioning and managing downside drawdowns."
    },
    {
        "id": "alpha",
        "name": "Jensen's Alpha",
        "value": "+7.85%",
        "min": -10,
        "max": 10,
        "pos": 7.85,
        "desc": "Annualized outperformance vs benchmark",
        "meaning": "The extra annualized return generated purely by active strategy above what the broad market delivered.",
        "copier_takeaway": "Generating +7.85% annual Alpha means copying this portfolio provided ~8% extra gain per year vs passive market indexing."
    },
    {
        "id": "omega",
        "name": "Omega Ratio",
        "value": "1.85",
        "min": 0,
        "max": 2.5,
        "pos": 1.85,
        "desc": "Strong probability of gain vs loss",
        "meaning": "Compares the sum of all winning periods directly against the sum of all losing periods.",
        "copier_takeaway": "At 1.85, total positive gains heavily outweigh total historical losses, tilting compounding probability strongly in your favor."
    },
    {
        "id": "treynor",
        "name": "Treynor Ratio",
        "value": "0.18",
        "min": 0,
        "max": 0.4,
        "pos": 0.18,
        "desc": "Excess return per unit of systematic risk",
        "meaning": "Measures how much excess return is achieved for each unit of market exposure (Beta).",
        "copier_takeaway": "Proves that high performance does not depend on taking extreme bets or riding hype waves."
    },
    {
        "id": "info",
        "name": "Information Ratio",
        "value": "0.72",
        "min": -1.0,
        "max": 1.0,
        "pos": 0.72,
        "desc": "Consistent active management alpha",
        "meaning": "Measures how consistently and reliably the portfolio outperforms its reference benchmark over time.",
        "copier_takeaway": "A ratio of 0.72 indicates steady, repeatable annual outperformance rather than single lucky trades."
    },
    {
        "id": "calmar",
        "name": "Calmar Ratio",
        "value": "1.15",
        "min": 0,
        "max": 2.0,
        "pos": 1.15,
        "desc": "Annual return relative to max drawdown",
        "meaning": "Compares annual return directly to the deepest peak-to-trough historical drop (Max Drawdown).",
        "copier_takeaway": "A ratio > 1.0 means average annual gains are larger than the entire worst historical drawdown, demonstrating swift recovery power."
    },
]

DIVIDEND_BREAKDOWN = [
    {"ticker": "TRIG.L", "name": "Renewables Infrastructure", "port_yield": "0.22%", "comp_yield": "9.65%", "dps": "£0.08"},
    {"ticker": "ENI.MI", "name": "Eni S.p.A.", "port_yield": "0.15%", "comp_yield": "6.70%", "dps": "€1.53"},
    {"ticker": "1919.HK", "name": "COSCO SHIPPING Holdings", "port_yield": "0.14%", "comp_yield": "5.99%", "dps": "HK$1.00"},
    {"ticker": "IEUR", "name": "iShares Core MSCI Europe ETF", "port_yield": "0.13%", "comp_yield": "2.88%", "dps": "$2.00"},
    {"ticker": "SX7PEX.DE", "name": "iShares STOXX Europe 600 Banks", "port_yield": "0.13%", "comp_yield": "4.20%", "dps": "€1.51"},
    {"ticker": "ABBV", "name": "AbbVie Inc", "port_yield": "0.09%", "comp_yield": "2.43%", "dps": "$6.92"},
    {"ticker": "ULVR.L", "name": "Unilever PLC", "port_yield": "0.09%", "comp_yield": "3.20%", "dps": "£1.60"},
    {"ticker": "ENEL.MI", "name": "Enel S.p.A.", "port_yield": "0.07%", "comp_yield": "4.92%", "dps": "€0.49"},
    {"ticker": "2318.HK", "name": "Ping An Insurance Group", "port_yield": "0.07%", "comp_yield": "6.35%", "dps": "HK$3.14"},
    {"ticker": "VOW3.DE", "name": "Volkswagen AG", "port_yield": "0.06%", "comp_yield": "8.16%", "dps": "€5.26"},
    {"ticker": "ABT.US", "name": "Abbott Laboratories", "port_yield": "0.06%", "comp_yield": "2.40%", "dps": "$2.52"},
    {"ticker": "IQQL.DE", "name": "iShares Listed Private Equity", "port_yield": "0.06%", "comp_yield": "4.16%", "dps": "€1.11"},
    {"ticker": "AZN.L", "name": "AstraZeneca PLC", "port_yield": "0.05%", "comp_yield": "1.77%", "dps": "£2.39"},
    {"ticker": "VOF.L", "name": "VinaCapital Vietnam Fund", "port_yield": "0.03%", "comp_yield": "2.68%", "dps": "£0.11"},
    {"ticker": "HUM", "name": "Humana Inc", "port_yield": "0.03%", "comp_yield": "0.83%", "dps": "$3.54"},
    {"ticker": "AVGO", "name": "Broadcom Inc", "port_yield": "0.03%", "comp_yield": "0.72%", "dps": "$2.60"},
    {"ticker": "GLEN.L", "name": "Glencore PLC", "port_yield": "0.03%", "comp_yield": "2.72%", "dps": "£0.13"},
    {"ticker": "MSFT", "name": "Microsoft Corporation", "port_yield": "0.03%", "comp_yield": "0.88%", "dps": "$3.71"},
    {"ticker": "PRY.MI", "name": "Prysmian S.p.A.", "port_yield": "0.02%", "comp_yield": "0.86%", "dps": "€0.90"},
    {"ticker": "TSM", "name": "Taiwan Semiconductor", "port_yield": "0.02%", "comp_yield": "1.22%", "dps": "$4.08"},
    {"ticker": "LLY", "name": "Eli Lilly and Co", "port_yield": "0.02%", "comp_yield": "0.52%", "dps": "$6.92"},
    {"ticker": "NVDA", "name": "NVIDIA Corporation", "port_yield": "0.02%", "comp_yield": "0.62%", "dps": "$0.76"},
    {"ticker": "WMT", "name": "Walmart Inc", "port_yield": "0.02%", "comp_yield": "0.83%", "dps": "$0.99"},
    {"ticker": "GOOG", "name": "Alphabet Inc (Google)", "port_yield": "0.02%", "comp_yield": "0.33%", "dps": "$0.87"},
    {"ticker": "CCJ", "name": "Cameco Corporation", "port_yield": "0.01%", "comp_yield": "0.26%", "dps": "$0.17"},
    {"ticker": "01211.HK", "name": "BYD Co Ltd", "port_yield": "0.01%", "comp_yield": "0.74%", "dps": "HK$0.41"},
    {"ticker": "BESI.NV", "name": "BE Semiconductor Industries", "port_yield": "0.00%", "comp_yield": "1.11%", "dps": "€1.58"},
    {"ticker": "MRVL", "name": "Marvell Technology", "port_yield": "0.00%", "comp_yield": "0.15%", "dps": "$0.24"},
]

NEXT_DIVIDENDS = [
    {"ticker": "IEUR", "type": "Pay Day", "date": "Dec 21, 2026", "pay": "$0.46"},
    {"ticker": "WMT", "type": "Pay Day", "date": "Jan 04, 2027", "pay": "$0.25"},
    {"ticker": "ABBV", "type": "Ex-Dividend", "date": "Jan 15, 2027", "pay": "$1.73"},
    {"ticker": "ABT.US", "type": "Ex-Dividend", "date": "Jan 15, 2027", "pay": "$0.63"},
    {"ticker": "SX7PEX.DE", "type": "Ex-Dividend", "date": "Jan 15, 2027", "pay": "€0.21"},
    {"ticker": "ENEL.MI", "type": "Ex-Dividend", "date": "Jan 18, 2027", "pay": "€0.26"},
    {"ticker": "ABBV", "type": "Pay Day", "date": "Feb 16, 2027", "pay": "$1.73"},
    {"ticker": "ABT.US", "type": "Pay Day", "date": "Feb 16, 2027", "pay": "$0.63"},
]

HISTORICAL_DRAWDOWNS = [
    {"depth": "-18.72%", "start": "Jan 2022", "end": "Dec 2022", "months": "12", "context": "Global Rate Hike & Inflation Bear Market (Contained vs Nasdaq -33.1%)"},
    {"depth": "-18.05%", "start": "Feb 2020", "end": "Mar 2020", "months": "2", "context": "Covid-19 Global Panic Crash (Swiftly recovered by May 2020)"},
    {"depth": "-9.45%", "start": "May 2021", "end": "Jun 2021", "months": "1", "context": "Post-Pandemic Growth to Value Rotation"},
    {"depth": "-4.04%", "start": "Jun 2026", "end": "Jul 2026", "months": "1", "context": "Summer FX & Multiples Consolidation"},
    {"depth": "-3.52%", "start": "Mar 2026", "end": "Apr 2026", "months": "1", "context": "Mid-Cycle Technology Sector Pullback"},
]

CORRELATION_CLUSTERS = [
    {"cluster": "AI & Tech", "tech": 1.00, "pharma": 0.28, "energy": 0.14, "consumer": 0.42, "safe_haven": -0.15},
    {"cluster": "Pharma & GLP-1", "tech": 0.28, "pharma": 1.00, "energy": 0.18, "consumer": 0.35, "safe_haven": 0.05},
    {"cluster": "Energy & Nuclear", "tech": 0.14, "pharma": 0.18, "energy": 1.00, "consumer": 0.22, "safe_haven": 0.24},
    {"cluster": "Consumer & Luxury", "tech": 0.42, "pharma": 0.35, "energy": 0.22, "consumer": 1.00, "safe_haven": -0.08},
    {"cluster": "Safe Haven & Cash", "tech": -0.15, "pharma": 0.05, "energy": 0.24, "consumer": -0.08, "safe_haven": 1.00},
]

SEASONALITY_DATA = {
    "Jan": 3.62,
    "Feb": -1.79,
    "Mar": -1.07,
    "Apr": 3.96,
    "May": 1.70,
    "Jun": 0.29,
    "Jul": 3.01,
    "Aug": 3.54,
    "Sep": -2.54,
    "Oct": 0.69,
    "Nov": 6.41,
    "Dec": 0.88
}


def compute_seasonality(monthly_data: Dict[str, Dict[str, Optional[float]]]) -> Dict[str, float]:
    """Dynamically compute average historical monthly returns across all years."""
    months_map = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    seasonality = {}
    for mon in months_map:
        vals = [monthly_data[y][mon] for y in monthly_data if monthly_data.get(y, {}).get(mon) is not None]
        seasonality[mon] = round(sum(vals) / len(vals), 2) if vals else 0.0
    return seasonality


HOLDINGS_DATA = [
    # ── US Tech & AI Megatrend ───────────────────────────────────────────────
    {"ticker": "NVDA", "name": "NVIDIA Corporation", "emoji": "🤖", "asset_class": "Stock", "curr": "USD", "sector": "AI & Semiconductors", "geo": "USA", "tier": "Core Growth", "desc": "Undisputed global leader in accelerated computing GPUs and full-stack AI enterprise infrastructure."},
    {"ticker": "AMD", "name": "Advanced Micro Devices", "emoji": "💻", "asset_class": "Stock", "curr": "USD", "sector": "Semiconductors & AI Compute", "geo": "USA", "tier": "Core Growth", "desc": "High-performance server CPUs (EPYC) and Instinct AI accelerators (MI300X/MI325X) challenging NVIDIA in data center compute."},
    {"ticker": "MSFT", "name": "Microsoft Corporation", "emoji": "💻", "asset_class": "Stock", "curr": "USD", "sector": "Software & Cloud AI", "geo": "USA", "tier": "Core Holding", "desc": "Enterprise software titan, Azure hyperscale cloud, and exclusive foundational partnership with OpenAI."},
    {"ticker": "AMZN", "name": "Amazon.com Inc", "emoji": "📦", "asset_class": "Stock", "curr": "USD", "sector": "E-Commerce & AWS Cloud", "geo": "USA", "tier": "Core Holding", "desc": "Global e-commerce monopoly, cloud computing infrastructure leader (AWS), and high-margin digital advertising."},
    {"ticker": "GOOG", "name": "Alphabet Inc (Google)", "emoji": "🔍", "asset_class": "Stock", "curr": "USD", "sector": "Search, Cloud & AI", "geo": "USA", "tier": "Core Holding", "desc": "Unrivaled global search monopoly, YouTube streaming ecosystem, Android OS, and Gemini multimodal AI."},
    {"ticker": "PLTR", "name": "Palantir Technologies", "emoji": "🛡️", "asset_class": "Stock", "curr": "USD", "sector": "Defense & Enterprise AI", "geo": "USA", "tier": "High Growth", "desc": "Mission-critical AIP data intelligence platforms deployed across US defense, intelligence, and major global enterprises."},
    {"ticker": "AVGO", "name": "Broadcom Inc", "emoji": "🔌", "asset_class": "Stock", "curr": "USD", "sector": "Semiconductors & Networking", "geo": "USA", "tier": "Core Growth", "desc": "Custom ASIC AI accelerator chips, high-speed data center networking silicon, and VMware enterprise software."},
    {"ticker": "TSM", "name": "Taiwan Semiconductor", "emoji": "🏭", "asset_class": "Stock", "curr": "USD", "sector": "Global Chip Foundry", "geo": "Asia", "tier": "Core Holding", "desc": "The world's most advanced semiconductor foundry, sole manufacturing partner for Apple, NVIDIA, and AMD."},
    {"ticker": "MRVL", "name": "Marvell Technology", "emoji": "📊", "asset_class": "Stock", "curr": "USD", "sector": "Custom Silicon & Optical", "geo": "USA", "tier": "Growth", "desc": "Custom AI processors for cloud hyperscalers and electro-optics interconnects enabling high-bandwidth clusters."},
    {"ticker": "BESI.NV", "name": "BE Semiconductor Industries", "emoji": "🔬", "asset_class": "Stock", "curr": "EUR", "sector": "Advanced Packaging & Hybrid Bonding", "geo": "Europe", "tier": "AI Hardware Leader", "desc": "Leading Dutch semiconductor assembly equipment manufacturer, dominating sub-micron hybrid bonding critical for next-gen HBM4 and advanced AI chip packaging."},

    # ── Healthcare & GLP-1 Megatrend ──────────────────────────────────────────
    {"ticker": "LLY", "name": "Eli Lilly and Co", "emoji": "💊", "asset_class": "Stock", "curr": "USD", "sector": "Pharma & GLP-1 Therapeutics", "geo": "USA", "tier": "Core Growth", "desc": "Global pioneer in revolutionary GLP-1/GIP treatments (Mounjaro, Zepbound) for diabetes, obesity, and oncology."},
    {"ticker": "ABBV", "name": "AbbVie Inc", "emoji": "💉", "asset_class": "Stock", "curr": "USD", "sector": "Biopharma & Immunology", "geo": "USA", "tier": "Dividend Aristocrat", "desc": "High-yield dividend champion with next-gen blockbuster immunology drugs (Skyrizi, Rinvoq) and robust oncology pipeline."},
    {"ticker": "ABT.US", "name": "Abbott Laboratories", "emoji": "🏥", "asset_class": "Stock", "curr": "USD", "sector": "Medical Devices & Diagnostics", "geo": "USA", "tier": "Core Defensive", "desc": "Essential medical technologies leader (FreeStyle Libre continuous glucose monitoring) and adult clinical nutrition."},
    {"ticker": "HUM", "name": "Humana Inc", "emoji": "🏥", "asset_class": "Stock", "curr": "USD", "sector": "US Health Insurance", "geo": "USA", "tier": "Value / Healthcare", "desc": "Leading US healthcare provider specialized in Medicare Advantage programs for the aging baby-boomer demographic."},
    {"ticker": "AZN.L", "name": "AstraZeneca PLC", "emoji": "🧬", "asset_class": "Stock", "curr": "GBP", "sector": "Oncology & Biopharmaceuticals", "geo": "Europe", "tier": "Core Growth", "desc": "Anglo-Swedish global pharma powerhouse with industry-leading targeted oncology and cardiovascular therapies."},

    # ── Energy, Utilities, Commodities & Nuclear ──────────────────────────────
    {"ticker": "CCJ", "name": "Cameco Corporation", "emoji": "⚡", "asset_class": "Stock", "curr": "USD", "sector": "Uranium & Clean Nuclear", "geo": "USA / Canada", "tier": "Nuclear Megatrend", "desc": "The Western world's largest uranium miner, strategically powering zero-carbon nuclear renaissance and AI data centers."},
    {"ticker": "ENEL.MI", "name": "Enel S.p.A.", "emoji": "🔋", "asset_class": "Stock", "curr": "EUR", "sector": "Utilities & Clean Energy", "geo": "Europe", "tier": "High Dividend", "desc": "European smart grid and clean energy distribution leader with a dependable and generous dividend yield."},
    {"ticker": "ENI.MI", "name": "Eni S.p.A.", "emoji": "⛽", "asset_class": "Stock", "curr": "EUR", "sector": "Integrated Energy & Biofuels", "geo": "Europe", "tier": "High Dividend", "desc": "Integrated energy major generating resilient free cash flow, scaling bio-refining (Enilive) and renewables (Plenitude)."},
    {"ticker": "PRY.MI", "name": "Prysmian S.p.A.", "emoji": "🔌", "asset_class": "Stock", "curr": "EUR", "sector": "Cables & Grid Infrastructure", "geo": "Europe", "tier": "Industrial Leader", "desc": "Worldwide number one in subsea and underground power cables critical for global electrification and offshore wind."},
    {"ticker": "GLEN.L", "name": "Glencore PLC", "emoji": "⛏️", "asset_class": "Stock", "curr": "GBP", "sector": "Transition Metals & Trading", "geo": "Europe", "tier": "Commodities", "desc": "Global mining and marketing leader in copper, cobalt, and nickel essential for electric vehicles and power grids."},
    {"ticker": "TRIG.L", "name": "Renewables Infrastructure Grp", "emoji": "🌬️", "asset_class": "Stock", "curr": "GBP", "sector": "Wind & Solar Infrastructure", "geo": "Europe", "tier": "High Yield Green", "desc": "UK clean energy infrastructure investment trust holding an operational portfolio of European wind and solar assets."},

    # ── Consumer, Retail & Luxury ─────────────────────────────────────────────
    {"ticker": "WMT", "name": "Walmart Inc", "emoji": "🛒", "asset_class": "Stock", "curr": "USD", "sector": "Omnichannel Retail Leader", "geo": "USA", "tier": "Core Defensive", "desc": "World's largest retailer by revenue, accelerating automated fulfillment, e-commerce scale, and retail media network."},
    {"ticker": "VOW3.DE", "name": "Volkswagen AG", "emoji": "🚗", "asset_class": "Stock", "curr": "EUR", "sector": "Automotive & EV Platforms", "geo": "Europe", "tier": "Deep Value", "desc": "Global automotive conglomerate (Porsche, Audi, VW) with massive industrial manufacturing scale in transition."},
    {"ticker": "ULVR.L", "name": "Unilever PLC", "emoji": "🧼", "asset_class": "Stock", "curr": "GBP", "sector": "Consumer Staples & Household", "geo": "Europe", "tier": "Core Defensive", "desc": "Portfolio of 400+ household consumer staple brands used daily by over 3.4 billion people worldwide."},

    # ── Asia & Emerging Markets ───────────────────────────────────────────────
    {"ticker": "01211.HK", "name": "BYD Co Ltd", "emoji": "🔋", "asset_class": "Stock", "curr": "HKD", "sector": "Electric Vehicles & Batteries", "geo": "Asia", "tier": "Global EV Leader", "desc": "Worldwide leader in EV production and vertical integration, proprietary Blade Battery safety architecture."},
    {"ticker": "1919.HK", "name": "COSCO SHIPPING Holdings", "emoji": "🚢", "asset_class": "Stock", "curr": "HKD", "sector": "Marine Shipping & Logistics", "geo": "Asia", "tier": "Cyclical / High Yield", "desc": "Global maritime shipping conglomerate operating premier container vessel fleets and critical terminal ports."},
    {"ticker": "2318.HK", "name": "Ping An Insurance Group", "emoji": "🏦", "asset_class": "Stock", "curr": "HKD", "sector": "Insurance & Digital Finance", "geo": "Asia", "tier": "Asia Value", "desc": "China's leading tech-driven financial services and insurance conglomerate with deep value fundamentals."},
    {"ticker": "VOF.L", "name": "VinaCapital Vietnam Fund", "emoji": "🌏", "asset_class": "Fund / Closed-End", "curr": "GBP", "sector": "Vietnam Frontier Growth", "geo": "Asia / Frontier", "tier": "High Growth Explorer", "desc": "Specialist fund capturing the secular industrialization and consumption boom in Vietnam's high-growth economy."},
    {"ticker": "INDO.PA", "name": "Amundi MSCI Indonesia ETF", "emoji": "🌴", "asset_class": "ETF", "curr": "EUR", "sector": "Emerging Markets ETF", "geo": "Asia / Emerging", "tier": "Emerging Market", "desc": "Targeted exposure to Indonesia's booming economy, backed by vast nickel reserves and demographic expansion."},

    # ── Strategic ETFs, Metals & Cash Reserves ────────────────────────────────
    {"ticker": "PPFB.DE", "name": "iShares Physical Gold ETC", "emoji": "🥇", "asset_class": "Commodities", "curr": "EUR", "sector": "Physical Gold Safe Haven", "geo": "Global", "tier": "Safe Haven Hedge", "desc": "Direct structural hedge against currency debasement and geopolitical turmoil, 100% physically backed in London vaults."},
    {"ticker": "SX7PEX.DE", "name": "iShares STOXX Europe 600 Banks", "emoji": "🏛️", "asset_class": "ETF", "curr": "EUR", "sector": "European Banking ETF", "geo": "Europe", "tier": "Value & High Yield", "desc": "Basket of top European financial institutions benefiting from sustained net interest margins and share buybacks."},
    {"ticker": "IEUR", "name": "iShares Core MSCI Europe ETF", "emoji": "🌍", "asset_class": "ETF", "curr": "USD", "sector": "Broad European Equities", "geo": "Europe", "tier": "Core Diversifier", "desc": "Low-cost broad market exposure to 400+ leading multinational corporations across developed Europe."},
    {"ticker": "IQQL.DE", "name": "iShares Listed Private Equity", "emoji": "🔥", "asset_class": "ETF", "curr": "EUR", "sector": "Listed Private Equity", "geo": "Global", "tier": "Alternative Asset", "desc": "Liquid access to the world's premier alternative asset managers and buyout leaders (Blackstone, KKR, Carlyle)."},
    {"ticker": "IB01.L", "name": "iShares $ Treasury 0-1yr ETF", "emoji": "💵", "asset_class": "Fixed Income", "curr": "USD", "sector": "Ultra-Short US Treasuries", "geo": "USA", "tier": "Cash Yield & Dry Powder", "desc": "Ultra-short US government paper yielding risk-free USD interest while preserving dry powder for market corrections."},
    {"ticker": "WDEF.L", "name": "WisdomTree Europe Defence", "emoji": "🛡️", "asset_class": "ETF", "curr": "GBP", "sector": "European Defence Equity", "geo": "Europe", "tier": "Strategic Defence ETF", "desc": "Targeted exposure to leading European aerospace and defence companies benefiting from structural NATO rearmament."},

    # ── Private / Space & Crypto Assets ───────────────────────────────────────
    {"ticker": "ETOR", "name": "eToro Group Ltd", "emoji": "🏛️", "asset_class": "Stock", "curr": "USD", "sector": "Social Investing Platform", "geo": "Global", "tier": "Fintech Ecosystem", "desc": "Pioneering global social investing and multi-asset trading platform with millions of active global users."},
    {"ticker": "TRX", "name": "TRON Network", "emoji": "🪙", "asset_class": "Crypto", "curr": "USD", "sector": "Stablecoin Settlement Rails", "geo": "Global", "tier": "Digital Assets", "desc": "World's leading high-throughput blockchain network processing the highest volume of USDT stablecoin transfers."},
]

PORTFOLIO_WEIGHTS_FILE = os.path.join(os.path.dirname(ANALYTICS_FILE), "portfolio_weights.json")

BASELINE_WEIGHTS: Dict[str, float] = {
    # US Tech & AI Megatrend (30.0%)
    "NVDA": 4.0,
    "AMD": 1.5,
    "MSFT": 4.5,
    "AMZN": 4.0,
    "GOOG": 4.0,
    "PLTR": 3.5,
    "AVGO": 3.5,
    "TSM": 3.0,
    "MRVL": 2.0,
    "BESI.NV": 0.5,
    # Healthcare & GLP-1 (13.5%)
    "LLY": 4.5,
    "ABBV": 3.0,
    "AZN.L": 2.5,
    "ABT.US": 2.0,
    "HUM": 1.5,
    # Energy, Nuclear, Utilities & Industrials (15.5%)
    "CCJ": 3.5,
    "ENEL.MI": 3.0,
    "ENI.MI": 2.5,
    "PRY.MI": 2.5,
    "GLEN.L": 2.0,
    "TRIG.L": 2.0,
    # Strategic ETFs, Gold & Treasuries (25.0%)
    "PPFB.DE": 5.0,
    "IB01.L": 5.0,
    "SX7PEX.DE": 3.0,
    "IEUR": 7.0,
    "WDEF.L": 3.0,
    "IQQL.DE": 2.0,
    # Asia & Emerging Markets (8.0%)
    "01211.HK": 2.0,
    "1919.HK": 1.5,
    "2318.HK": 1.5,
    "VOF.L": 1.5,
    "INDO.PA": 1.5,
    # Consumer, Retail & Luxury (5.0%)
    "WMT": 2.0,
    "ULVR.L": 2.0,
    "VOW3.DE": 1.0,
    # Alternative & Crypto (2.5%)
    "TRX": 1.5,
    "ETOR": 1.0,
}


def load_portfolio_weights() -> Dict[str, float]:
    """
    Fetch exact portfolio weights from eToro API or BullAware if available,
    fall back to cached data/portfolio_weights.json,
    and guarantee normalized 100.0% coverage across all active HOLDINGS_DATA.
    """
    weights = {}
    try:
        if etoro_client.is_configured():
            weights = etoro_client.fetch_portfolio_weights()
    except Exception as e:
        print(f"ℹ️ Could not fetch weights directly from etoro_client: {e}")

    if not weights:
        try:
            from finance_fetcher import fetch_portfolio_weights_from_bullaware
            weights = fetch_portfolio_weights_from_bullaware() or {}
        except Exception:
            pass

    if not weights and os.path.exists(PORTFOLIO_WEIGHTS_FILE):
        try:
            with open(PORTFOLIO_WEIGHTS_FILE, "r", encoding="utf-8") as f:
                weights = json.load(f)
        except Exception as e:
            print(f"⚠️ Error reading {PORTFOLIO_WEIGHTS_FILE}: {e}")

    ALIAS_MAP = {
        "1211.HK": "01211.HK",
        "BESI": "BESI.NV",
        "GOOGL": "GOOG",
        "ABT": "ABT.US",
    }
    PURGED_ASSETS = {"XEON.DE", "XEON", "MAU.PA", "MAU", "SPCX.RTH", "SPCX", "VWCE.L", "IEMG", "NET", "ENI", "DB1.DE", "PYPL", "WCLD", "WCLD.L", "ANT.24-7", "ANT", "MELI", "RACE", "MNODL.L", "NVTKL.L"}
    weights = {
        ALIAS_MAP.get(k, k): v
        for k, v in weights.items()
        if ALIAS_MAP.get(k, k) not in PURGED_ASSETS and (not isinstance(v, (int, float)) or v > 0.0)
    }

    if weights:
        try:
            os.makedirs(os.path.dirname(PORTFOLIO_WEIGHTS_FILE), exist_ok=True)
            with open(PORTFOLIO_WEIGHTS_FILE, "w", encoding="utf-8") as f:
                json.dump(weights, f, indent=2)
        except Exception:
            pass

    final_raw = {}
    total_raw = 0.0
    for h in HOLDINGS_DATA:
        ticker = h["ticker"]
        w = weights.get(ticker)
        if w is None:
            # Check alternative symbols (e.g. without dot)
            base = ticker.split(".")[0]
            w = weights.get(base, BASELINE_WEIGHTS.get(ticker, 1.0))
        final_raw[ticker] = float(w)
        total_raw += float(w)

    if total_raw > 0:
        normalized = {t: round((w / total_raw) * 100.0, 2) for t, w in final_raw.items()}
        diff = round(100.0 - sum(normalized.values()), 2)
        top_ticker = max(normalized, key=normalized.get)
        normalized[top_ticker] = round(normalized[top_ticker] + diff, 2)
        return normalized

    return BASELINE_WEIGHTS


def compute_allocation_distributions(holdings_with_weights: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Dynamically compute aggregated allocations by Geography, Sector, Asset Class, and Currency
    derived from real position weights.
    """
    from collections import defaultdict
    geo_totals: Dict[str, float] = defaultdict(float)
    sector_totals: Dict[str, float] = defaultdict(float)
    asset_class_totals: Dict[str, float] = defaultdict(float)
    currency_totals: Dict[str, float] = defaultdict(float)

    for h in holdings_with_weights:
        w = float(h.get("weight", 0.0))
        geo = h.get("geo", "Global")
        sector = h.get("sector", "Other")
        ac = h.get("asset_class", "Stock")
        curr = h.get("curr", "USD")

        # Geography grouping
        if "USA" in geo or "Canada" in geo:
            geo_key = "North America (USA / Canada)"
        elif geo == "Europe":
            geo_key = "Europe (UK, DE, IT, NL)"
        elif any(k in geo for k in ["Asia", "Emerging", "Frontier"]):
            geo_key = "Asia & Emerging Markets"
        else:
            geo_key = "Global / Alternative Assets"
        geo_totals[geo_key] += w

        # Sector grouping
        if any(s in sector for s in ["AI", "Semiconductor", "Software", "Cloud", "Silicon", "Defense"]):
            sec_key = "AI, Cloud & Tech"
        elif any(s in sector for s in ["Pharma", "GLP-1", "Bio", "Medical", "Health", "Oncology"]):
            sec_key = "Healthcare & GLP-1"
        elif any(s in sector for s in ["Energy", "Nuclear", "Uranium", "Utilities", "Cables", "Metals", "Solar", "Wind"]):
            sec_key = "Energy, Nuclear & Grid"
        elif any(s in sector for s in ["Gold", "Banks", "Europe Equities", "Private Equity", "Defence Equity", "ETF", "Treasuries"]):
            sec_key = "Strategic ETFs & Gold"
        elif any(s in sector for s in ["Retail", "Automotive", "Luxury", "E-Commerce", "Staples"]):
            sec_key = "Consumer, Retail & Luxury"
        else:
            sec_key = "Fintech, Space & Crypto"
        sector_totals[sec_key] += w

        # Asset Class grouping
        if ac == "Stock":
            ac_key = "Individual Equities"
        elif ac in ["ETF", "Fund / Closed-End"]:
            ac_key = "Equity ETFs & Funds"
        elif ac == "Commodities":
            ac_key = "Physical Gold Safe Haven"
        elif ac == "Fixed Income":
            ac_key = "US Treasuries & Cash"
        elif ac == "Crypto":
            ac_key = "Digital Assets (Crypto)"
        elif ac == "Private Equity":
            ac_key = "Private Equity"
        else:
            ac_key = "Alternative Assets"
        asset_class_totals[ac_key] += w

        # Currency grouping
        currency_totals[curr] += w

    return {
        "geo": {k: round(v, 2) for k, v in sorted(geo_totals.items(), key=lambda x: x[1], reverse=True)},
        "sector": {k: round(v, 2) for k, v in sorted(sector_totals.items(), key=lambda x: x[1], reverse=True)},
        "asset_class": {k: round(v, 2) for k, v in sorted(asset_class_totals.items(), key=lambda x: x[1], reverse=True)},
        "currency": {k: round(v, 2) for k, v in sorted(currency_totals.items(), key=lambda x: x[1], reverse=True)},
    }


def _format_currency_amount(amount: float, currency: str) -> str:
    """Format a dividend-per-share amount in its native currency, normalizing GBp/GBX pence to £."""
    curr = (currency or "USD").strip()
    val = float(amount or 0.0)
    if curr in ("GBp", "GBX"):
        val /= 100.0
        curr = "GBP"
    sym = {"USD": "$", "EUR": "€", "GBP": "£", "HKD": "HK$"}.get(curr, f"{curr} ")
    return f"{sym}{val:.2f}"


def _shift_weekend_to_monday(d: date) -> date:
    """Shift Saturday or Sunday dates forward to the following Monday."""
    if d.weekday() == 5:
        return d + timedelta(days=2)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def _coerce_calendar_date(val: Any) -> Optional[date]:
    """Convert yfinance calendar date values (date, datetime, or ISO string) to date."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, str):
        try:
            return date.fromisoformat(val[:10])
        except ValueError:
            return None
    return None


def _fetch_single_holding_dividends(
    ticker: str,
    yahoo_sym: str,
    asset_class: str,
    fallback_curr: str,
    today_date: date,
) -> Optional[Dict[str, Any]]:
    """
    Fetch trailing-12-month dividend yield, DPS, and upcoming calendar dates
    for a single portfolio holding from Yahoo Finance Chart API (and yfinance for Stocks).
    """
    import urllib.request

    try:
        from dividend_tracker import _filter_ttm_dividend_events
    except ImportError:
        def _filter_ttm_dividend_events(events_list, now_ts=None):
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

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_sym}?events=div&interval=1d&range=2y"

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        result = payload.get("chart", {}).get("result", [])
        if not result:
            return None
        res = result[0]
        meta = res.get("meta", {})
        events_dict = res.get("events", {}).get("dividends", {}) or {}
        price = float(meta.get("regularMarketPrice") or meta.get("previousClose") or 0.0)
        raw_currency = meta.get("currency") or fallback_curr or "USD"

        now_ts = datetime.combine(today_date, datetime.max.time(), tzinfo=timezone.utc).timestamp()
        ttm_events = _filter_ttm_dividend_events(list(events_dict.values()), now_ts=now_ts)
        raw_div_sum = sum(float(e.get("amount", 0.0)) for e in ttm_events)
        comp_yield_pct = round((raw_div_sum / price) * 100.0, 2) if (price > 0 and raw_div_sum > 0) else 0.0

        is_pence = raw_currency in ("GBp", "GBX")
        scale = 100.0 if is_pence else 1.0
        display_curr = "GBP" if is_pence else raw_currency

        annual_dps = round(raw_div_sum / scale, 4)
        all_sorted = sorted(
            (e for e in events_dict.values() if e and e.get("date") is not None),
            key=lambda e: float(e["date"]),
        )
        last_event = ttm_events[-1] if ttm_events else (all_sorted[-1] if all_sorted else {})
        last_tranche_dps = round(float(last_event.get("amount", 0.0)) / scale, 4) if last_event else 0.0
        last_ex_date = (
            datetime.fromtimestamp(float(last_event["date"]), tz=timezone.utc).date().isoformat()
            if last_event and last_event.get("date") is not None
            else None
        )
        recent_ex_dates = [
            datetime.fromtimestamp(float(e["date"]), tz=timezone.utc).date().isoformat()
            for e in ttm_events
            if e.get("date") is not None
        ]

        confirmed_ex_date: Optional[str] = None
        confirmed_pay_date: Optional[str] = None
        if asset_class == "Stock":
            try:
                import yfinance as yf
                cal = yf.Ticker(yahoo_sym).calendar
                if isinstance(cal, dict):
                    ex_d = _coerce_calendar_date(cal.get("Ex-Dividend Date"))
                    if ex_d and ex_d >= today_date:
                        confirmed_ex_date = ex_d.isoformat()
                    pay_d = _coerce_calendar_date(cal.get("Dividend Date"))
                    if pay_d and pay_d >= today_date:
                        confirmed_pay_date = pay_d.isoformat()
            except Exception:
                pass

        return {
            "yahoo_ticker": yahoo_sym,
            "comp_yield_pct": comp_yield_pct,
            "annual_dps": annual_dps,
            "last_tranche_dps": last_tranche_dps,
            "currency": display_curr,
            "last_ex_date": last_ex_date,
            "recent_ex_dates": recent_ex_dates,
            "confirmed_ex_date": confirmed_ex_date,
            "confirmed_pay_date": confirmed_pay_date,
        }
    except Exception as e:
        print(f"ℹ️ Live dividend fetch skipped for {ticker} ({yahoo_sym}): {e}")
        return None


def _project_upcoming_events(
    ticker: str,
    entry: Dict[str, Any],
    min_date: date,
    today_date: date,
) -> List[Dict[str, Any]]:
    """
    Build confirmed and projected Ex-Dividend / Pay Day items (formatted as '%b %d, %Y')
    for a dividend-paying holding starting at `min_date`.
    """
    curr = entry.get("currency", "USD")
    tranche_val = float(entry.get("last_tranche_dps") or entry.get("annual_dps") or 0.0)
    if tranche_val <= 0:
        return []
    pay_str = _format_currency_amount(tranche_val, curr)

    events: List[Dict[str, Any]] = []
    confirmed_ex = _coerce_calendar_date(entry.get("confirmed_ex_date"))
    confirmed_pay = _coerce_calendar_date(entry.get("confirmed_pay_date"))

    if confirmed_ex and confirmed_ex >= min_date:
        events.append({
            "ticker": ticker,
            "type": "Ex-Dividend",
            "date": confirmed_ex.strftime("%b %d, %Y"),
            "pay": pay_str,
        })

    if confirmed_pay and confirmed_pay >= min_date:
        events.append({
            "ticker": ticker,
            "type": "Pay Day",
            "date": confirmed_pay.strftime("%b %d, %Y"),
            "pay": pay_str,
        })

    last_ex = _coerce_calendar_date(entry.get("last_ex_date"))
    if last_ex and 0 <= (today_date - last_ex).days <= 10:
        est_pay = _shift_weekend_to_monday(last_ex + timedelta(days=6))
        has_recent_pay = confirmed_pay is not None and 0 <= (confirmed_pay - last_ex).days <= 45
        if est_pay >= min_date and not has_recent_pay:
            events.append({
                "ticker": ticker,
                "type": "Pay Day",
                "date": est_pay.strftime("%b %d, %Y"),
                "pay": pay_str,
            })

    if not (confirmed_ex and confirmed_ex >= min_date):
        projected_candidates: List[date] = []
        for raw_dt in entry.get("recent_ex_dates") or []:
            hist_dt = _coerce_calendar_date(raw_dt)
            if not hist_dt:
                continue
            try:
                nxt = hist_dt.replace(year=hist_dt.year + 1)
            except ValueError:
                nxt = hist_dt.replace(year=hist_dt.year + 1, day=28)
            nxt = _shift_weekend_to_monday(nxt)
            if nxt >= min_date:
                projected_candidates.append(nxt)

        if not projected_candidates:
            try:
                from dividend_tracker import DIVIDEND_CALENDAR
                for month, day, _ in DIVIDEND_CALENDAR.get(ticker, []):
                    for yr in (today_date.year, today_date.year + 1):
                        try:
                            cand = _shift_weekend_to_monday(date(yr, month, day))
                        except ValueError:
                            continue
                        if cand >= min_date:
                            projected_candidates.append(cand)
                            break
            except Exception:
                pass

        if projected_candidates:
            next_ex = min(projected_candidates)
            events.append({
                "ticker": ticker,
                "type": "Ex-Dividend",
                "date": next_ex.strftime("%b %d, %Y"),
                "pay": pay_str,
            })

    return events


def build_dynamic_dividend_suite(
    holdings_with_weights: List[Dict[str, Any]],
    use_live_fetch: bool = True,
    cache_ttl_hours: float = 12.0,
    upcoming_lookback_days: int = 0,
) -> Dict[str, Any]:
    """
    Build the complete dynamic Dividends Suite (KPI summary, all dividend-paying
    holdings breakdown, and rolling upcoming Ex-Dividend / Pay Day schedule),
    backed by `data/dividends_cache.json` and live Yahoo Finance data.
    """
    from portfolio_manager import get_asset_metadata

    now_utc = datetime.now(timezone.utc)
    today_date = now_utc.date()
    min_event_date = today_date - timedelta(days=max(0, upcoming_lookback_days))

    dividend_holdings: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for h in holdings_with_weights:
        meta = get_asset_metadata(h["ticker"])
        if meta.get("is_dividend_paying", False):
            dividend_holdings.append((h, meta))

    cache_payload: Dict[str, Any] = {}
    if os.path.exists(DIVIDENDS_CACHE_FILE):
        try:
            with open(DIVIDENDS_CACHE_FILE, "r", encoding="utf-8") as f:
                cache_payload = json.load(f) or {}
        except Exception as e:
            print(f"⚠️ Could not read {DIVIDENDS_CACHE_FILE}: {e}")

    cached_tickers: Dict[str, Dict[str, Any]] = dict(cache_payload.get("tickers", {}))
    cache_is_fresh = False
    updated_at_raw = cache_payload.get("updated_at")
    if updated_at_raw:
        try:
            updated_dt = datetime.fromisoformat(updated_at_raw.replace("Z", "+00:00"))
            age_hours = (now_utc - updated_dt).total_seconds() / 3600.0
            cache_is_fresh = age_hours <= cache_ttl_hours
        except Exception:
            cache_is_fresh = False

    tickers_to_fetch = [
        (h, meta)
        for h, meta in dividend_holdings
        if not cache_is_fresh or h["ticker"] not in cached_tickers
    ]

    if use_live_fetch and tickers_to_fetch:
        fetched_any = False
        with ThreadPoolExecutor(max_workers=6) as pool:
            future_map = {
                pool.submit(
                    _fetch_single_holding_dividends,
                    h["ticker"],
                    meta.get("yahoo_ticker") or h["ticker"],
                    h.get("asset_class", "Stock"),
                    h.get("curr", "USD"),
                    today_date,
                ): h["ticker"]
                for h, meta in tickers_to_fetch
            }
            for fut in as_completed(future_map):
                t_key = future_map[fut]
                try:
                    res = fut.result()
                    if res:
                        cached_tickers[t_key] = res
                        fetched_any = True
                except Exception as exc:
                    print(f"⚠️ Dividend worker failed for {t_key}: {exc}")

        if fetched_any:
            try:
                os.makedirs(os.path.dirname(DIVIDENDS_CACHE_FILE), exist_ok=True)
                with open(DIVIDENDS_CACHE_FILE, "w", encoding="utf-8") as f:
                    json.dump(
                        {"updated_at": now_utc.isoformat(), "tickers": cached_tickers},
                        f,
                        indent=2,
                        ensure_ascii=False,
                    )
            except Exception as e:
                print(f"⚠️ Could not write {DIVIDENDS_CACHE_FILE}: {e}")

    static_bd_map = {item["ticker"]: item for item in DIVIDEND_BREAKDOWN}
    rows_with_nums: List[Tuple[float, float, Dict[str, Any]]] = []
    upcoming_raw: List[Dict[str, Any]] = []

    for h, meta in dividend_holdings:
        ticker = h["ticker"]
        weight = float(h.get("weight", 0.0))
        entry = cached_tickers.get(ticker)

        if entry and float(entry.get("comp_yield_pct", 0.0)) > 0:
            comp_yield_pct = float(entry["comp_yield_pct"])
            curr = entry.get("currency") or h.get("curr", "USD")
            annual_dps = float(entry.get("annual_dps") or 0.0)
            dps_str = _format_currency_amount(annual_dps, curr) if annual_dps > 0 else "N/A"
        else:
            fallback_bd = static_bd_map.get(ticker, {})
            comp_yield_pct = float(meta.get("annual_yield_pct") or 0.0)
            dps_str = fallback_bd.get("dps", "N/A")
            entry = {
                "currency": h.get("curr", "USD"),
                "annual_dps": 0.0,
                "last_tranche_dps": 0.0,
                "recent_ex_dates": [],
            }

        port_yield_pct = (weight / 100.0) * comp_yield_pct
        row = {
            "ticker": ticker,
            "name": h.get("name", ticker),
            "port_yield": f"{port_yield_pct:.2f}%",
            "comp_yield": f"{comp_yield_pct:.2f}%",
            "dps": dps_str,
        }
        rows_with_nums.append((port_yield_pct, comp_yield_pct, row))
        upcoming_raw.extend(_project_upcoming_events(ticker, entry, min_event_date, today_date))

    rows_with_nums.sort(key=lambda item: (item[0], item[1]), reverse=True)
    breakdown = [item[2] for item in rows_with_nums]

    # Deduplicate and sort upcoming dividends chronologically
    seen_events = set()
    deduped_events: List[Tuple[date, Dict[str, Any]]] = []
    for ev in upcoming_raw:
        key = (ev["ticker"], ev["type"], ev["date"])
        if key in seen_events:
            continue
        seen_events.add(key)
        try:
            ev_dt = datetime.strptime(ev["date"], "%b %d, %Y").date()
        except ValueError:
            continue
        if ev_dt >= min_event_date:
            deduped_events.append((ev_dt, ev))

    deduped_events.sort(key=lambda x: (x[0], x[1]["ticker"], x[1]["type"]))
    horizon_90 = today_date + timedelta(days=90)
    horizon_180 = today_date + timedelta(days=180)
    in_90 = [ev for dt, ev in deduped_events if dt <= horizon_90]
    if len(in_90) >= 8:
        upcoming = in_90
    else:
        upcoming = [ev for dt, ev in deduped_events if dt <= horizon_180][:12]

    # Fallback if completely uncached & offline
    if not upcoming:
        for ev in NEXT_DIVIDENDS:
            try:
                ev_dt = datetime.strptime(ev["date"], "%b %d, %Y").date()
            except ValueError:
                continue
            if ev_dt >= min_event_date:
                upcoming.append(ev)

    total_port_yield = sum(item[0] for item in rows_with_nums)
    horizon_30 = today_date + timedelta(days=30)
    next_30d_count = 0
    for ev in upcoming:
        try:
            ev_dt = datetime.strptime(ev["date"], "%b %d, %Y").date()
            if today_date <= ev_dt <= horizon_30:
                next_30d_count += 1
        except ValueError:
            pass

    top_by_comp = sorted(rows_with_nums, key=lambda item: item[1], reverse=True)[:3]
    top_yields_html = ", ".join(
        f"<strong>${item[2]['ticker']} ({item[2]['comp_yield']})</strong>"
        for item in top_by_comp
    )

    return {
        "breakdown": breakdown,
        "upcoming": upcoming,
        "portfolio_yield_str": f"{total_port_yield:.2f}%",
        "payers_count": len(breakdown),
        "total_holdings": len(holdings_with_weights),
        "next_30d_count": next_30d_count,
        "top_yields_html": top_yields_html,
    }


def get_cached_dividends_data(include_recent_days: int = 7) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Return `(breakdown, upcoming_and_recent)` derived from `data/dividends_cache.json`
    without performing blocking live HTTP fetches (safe fallback to static constants).
    """
    try:
        weights_map = load_portfolio_weights()
        holdings_with_weights = [
            dict(h, weight=weights_map.get(h["ticker"], 1.0))
            for h in HOLDINGS_DATA
        ]
        suite = build_dynamic_dividend_suite(
            holdings_with_weights,
            use_live_fetch=False,
            upcoming_lookback_days=include_recent_days,
        )
        return suite["breakdown"], suite["upcoming"]
    except Exception:
        return list(DIVIDEND_BREAKDOWN), list(NEXT_DIVIDENDS)


def load_local_analytics() -> Dict[str, Any]:
    """Load analytics database from local disk or initialize default structure."""
    if os.path.exists(ANALYTICS_FILE):
        try:
            with open(ANALYTICS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"⚠️ Error reading local analytics file: {e}")

    return {
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "posts": []
    }


def save_local_analytics(data: Dict[str, Any]):
    """Save analytics database to local disk."""
    os.makedirs(os.path.dirname(ANALYTICS_FILE), exist_ok=True)
    data["last_updated"] = datetime.now(timezone.utc).isoformat()
    with open(ANALYTICS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def record_post(
    platform: str,
    post_id: str,
    session_name: str,
    text: str,
    image_type: str = "winners_losers_card",
    tickers: Optional[List[str]] = None,
    url: Optional[str] = None,
):
    """
    Record a new published post in the analytics database.
    """
    data = load_local_analytics()
    posts = data.get("posts", [])

    for p in posts:
        if p.get("id") == post_id and p.get("platform") == platform:
            return

    now = datetime.now(timezone.utc)
    if not tickers:
        import re
        found = re.findall(r"\$([A-Z0-9]{2,6}(?:\.[A-Z]{2})?)", text)
        tickers = list(set(found)) if found else []

    record = {
        "id": post_id,
        "platform": platform,
        "session": session_name,
        "published_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "day_of_week": now.strftime("%A"),
        "hour_utc": now.hour,
        "hour_local": (now.hour + 2) % 24,  # Rome / CET
        "title": text[:80].replace("\n", " ").strip() + "...",
        "tickers": tickers,
        "image_type": image_type,
        "likes": 0,
        "comments": 0,
        "shares": 0,
        "url": url or f"https://www.etoro.com/people/AndreaRavalli",
    }

    posts.insert(0, record)
    data["posts"] = posts
    save_local_analytics(data)
    print(f"📊 Analytics: Recorded {platform} post {post_id} ({session_name})")


def sync_etoro_metrics(max_comment_sync_days: int = 14) -> Dict[str, Any]:
    """
    Poll live engagement metrics from eToro API for all tracked posts.
    - Accurately tracks likes, comments, and shares.
    - Employs smart comment sync: queries /comments for recent posts (<= 14 days or top 20)
      with backoff delay, avoiding HTTP 429 rate limits.
    - Preserves existing comments on older posts so they are never wiped to 0.
    - Incorporates known answered comments from answered_comments.json as a floor.
    """
    data = load_local_analytics()
    posts = data.get("posts", [])
    updated_count = 0

    # 1. Load answered comments baseline
    answered_counts: Dict[str, int] = {}
    if os.path.exists(ANSWERED_COMMENTS_FILE):
        try:
            with open(ANSWERED_COMMENTS_FILE, "r", encoding="utf-8") as f:
                answered_raw = json.load(f)
                if isinstance(answered_raw, dict):
                    for cid, info in answered_raw.items():
                        if isinstance(info, dict):
                            pid = info.get("post_id")
                            if pid:
                                answered_counts[pid] = answered_counts.get(pid, 0) + 1
        except Exception as e:
            print(f"⚠️ Warning reading answered comments baseline: {e}")

    now_utc = datetime.now(timezone.utc)

    for idx, p in enumerate(posts):
        if p.get("platform") == "etoro" and p.get("id"):
            post_id = p["id"]

            # Selectively fetch comments for recent posts (first 20 or published <= 14 days ago)
            is_recent = (idx < 20)
            if not is_recent and p.get("published_at"):
                try:
                    pub_dt = datetime.fromisoformat(p["published_at"].replace("Z", "+00:00"))
                    if (now_utc - pub_dt).days <= max_comment_sync_days:
                        is_recent = True
                except Exception:
                    pass

            metrics = etoro_client.get_post_metrics(post_id, fetch_comments=is_recent)
            if metrics:
                p["likes"] = metrics.get("likes", p.get("likes", 0))
                p["shares"] = metrics.get("shares", p.get("shares", 0))
                if metrics.get("comments") is not None:
                    p["comments"] = metrics["comments"]
                if metrics.get("poll_votes") is not None:
                    p["poll_votes"] = metrics["poll_votes"]
                p["last_synced"] = datetime.now(timezone.utc).isoformat()
                updated_count += 1

            # Ensure comments count never drops below verified answered comments
            if post_id in answered_counts:
                p["comments"] = max(p.get("comments", 0), answered_counts[post_id])

            if is_recent:
                time.sleep(0.25)
            else:
                time.sleep(0.05)

    data["posts"] = [p for p in posts if p.get("id") not in ["41f4c7dc-402a-4ce6-a7fe-49b819f074d2", "fb2dfe40-9d61-11f1-8080-800019b76646"]]
    save_local_analytics(data)
    print(f"✓ Synced engagement metrics for {updated_count} eToro posts")
    return data


def compute_insights(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analyze posts data to extract best hours, best days, top tags, image performance,
    session breakdown, and top performing posts leaderboard.
    """
    posts = data.get("posts", [])
    if not posts:
        return {}

    hourly: Dict[int, Dict[str, Any]] = {}
    weekdays: Dict[str, Dict[str, Any]] = {}
    tag_stats: Dict[str, Dict[str, Any]] = {}
    image_stats: Dict[str, Dict[str, Any]] = {}
    session_stats: Dict[str, Dict[str, Any]] = {}

    total_likes = 0
    total_comments = 0
    total_shares = 0

    for p in posts:
        likes = p.get("likes", 0)
        comments = p.get("comments", 0)
        shares = p.get("shares", 0)
        eng = likes * 1.5 + comments * 3.0 + shares * 4.0
        total_likes += likes
        total_comments += comments
        total_shares += shares

        h = p.get("hour_local", p.get("hour_utc", 0))
        if h not in hourly:
            hourly[h] = {"count": 0, "likes": 0, "comments": 0, "eng": 0.0}
        hourly[h]["count"] += 1
        hourly[h]["likes"] += likes
        hourly[h]["comments"] += comments
        hourly[h]["eng"] += eng

        d = p.get("day_of_week", "Unknown")
        if d not in weekdays:
            weekdays[d] = {"count": 0, "likes": 0, "comments": 0, "eng": 0.0}
        weekdays[d]["count"] += 1
        weekdays[d]["likes"] += likes
        weekdays[d]["comments"] += comments
        weekdays[d]["eng"] += eng

        for t in p.get("tickers", []):
            if t not in tag_stats:
                tag_stats[t] = {"count": 0, "likes": 0, "comments": 0, "eng": 0.0}
            tag_stats[t]["count"] += 1
            tag_stats[t]["likes"] += likes
            tag_stats[t]["comments"] += comments
            tag_stats[t]["eng"] += eng

        img_t = p.get("image_type", "winners_losers_card")
        if img_t not in image_stats:
            image_stats[img_t] = {"count": 0, "likes": 0, "comments": 0, "eng": 0.0}
        image_stats[img_t]["count"] += 1
        image_stats[img_t]["likes"] += likes
        image_stats[img_t]["comments"] += comments
        image_stats[img_t]["eng"] += eng

        s_name = p.get("session", "General Recap")
        if s_name not in session_stats:
            session_stats[s_name] = {"count": 0, "likes": 0, "comments": 0, "eng": 0.0}
        session_stats[s_name]["count"] += 1
        session_stats[s_name]["likes"] += likes
        session_stats[s_name]["comments"] += comments
        session_stats[s_name]["eng"] += eng

    best_hour = max(hourly.items(), key=lambda x: (x[1]["eng"] / max(1, x[1]["count"])), default=(9, {}))[0]
    best_day = max(weekdays.items(), key=lambda x: (x[1]["eng"] / max(1, x[1]["count"])), default=("Saturday", {}))[0]

    top_posts = sorted(
        posts,
        key=lambda x: (x.get("likes", 0) * 1.5 + x.get("comments", 0) * 3.0 + x.get("shares", 0) * 4.0),
        reverse=True
    )[:10]

    return {
        "total_posts": len(posts),
        "total_likes": total_likes,
        "total_comments": total_comments,
        "total_shares": total_shares,
        "avg_likes": round(total_likes / max(1, len(posts)), 2),
        "avg_comments": round(total_comments / max(1, len(posts)), 2),
        "best_hour": f"{best_hour:02d}:00 (CET)",
        "best_day": best_day,
        "hourly": hourly,
        "weekdays": weekdays,
        "tag_stats": tag_stats,
        "image_stats": image_stats,
        "session_stats": session_stats,
        "top_posts": top_posts,
    }


def sync_assets_to_docs():
    """Copy profile photo and logos to docs/assets/ so GitHub Pages serves them directly."""
    try:
        os.makedirs(os.path.join(DOCS_ASSETS_DIR, "logos"), exist_ok=True)
        photo_src = os.path.join(ASSETS_DIR, "profile_photo.jpg")
        photo_dst = os.path.join(DOCS_ASSETS_DIR, "profile_photo.jpg")
        if os.path.exists(photo_src):
            shutil.copy(photo_src, photo_dst)

        logos_src = os.path.join(ASSETS_DIR, "logos")
        if os.path.exists(logos_src):
            for fname in os.listdir(logos_src):
                if fname.endswith(".png"):
                    shutil.copy(os.path.join(logos_src, fname), os.path.join(DOCS_ASSETS_DIR, "logos", fname))
    except Exception as e:
        print(f"⚠️ Warning copying assets to docs/: {e}")


def _fetch_etoro_rankings_profile(cid: int = 7743547) -> Dict[str, Any]:
    """Fetch live risk score, win rates, copiers, and exposure from public eToro rankings API."""
    import requests
    headers = {"User-Agent": "Mozilla/5.0"}
    profile: Dict[str, Any] = {}
    for period, target in [("OneYearAgo", "1y"), ("LastTwoYears", "2y")]:
        try:
            url = f"https://www.etoro.com/sapi/rankings/cid/{cid}/rankings/?Period={period}"
            resp = requests.get(url, headers=headers, timeout=12)
            if resp.status_code != 200:
                continue
            d = resp.json().get("Data", {})
            if target == "1y":
                profile.update({
                    "risk_score": d.get("RiskScore"),
                    "max_daily_risk": d.get("MaxDailyRiskScore"),
                    "max_monthly_risk": d.get("MaxMonthlyRiskScore"),
                    "win_rate_1y": round(float(d.get("WinRatio", 0.0)), 1),
                    "trades_1y": d.get("Trades"),
                    "copiers": d.get("Copiers"),
                    "aum_tier": d.get("AUMTierDesc", ""),
                    "long_pct": round(float(d.get("LongPosPct", 100.0)), 0),
                    "low_lev_pct": round(float(d.get("LowLeveragePct", 100.0)), 0),
                    "peak_to_valley_1y": round(float(d.get("PeakToValley", 0.0)), 2),
                })
            else:
                profile["win_rate_2y"] = round(float(d.get("WinRatio", 0.0)), 1)
        except Exception as e:
            print(f"⚠️ Error fetching eToro rankings ({period}): {e}")
    return profile


def _fetch_benchmarks_and_spx_monthly(
    end_year: Optional[int] = None,
    cached_benchmarks: Optional[Dict[str, Any]] = None,
    cached_spx_monthly: Optional[Dict[str, float]] = None,
) -> Tuple[Dict[str, Any], Dict[str, float]]:
    """Fetch total-return-adjusted annual benchmark performance and SPX TR monthly returns via yfinance."""
    import yfinance as yf
    last_year = end_year or datetime.now(timezone.utc).year
    end_str = f"{last_year + 1}-01-05"
    symbols = {
        "SPX_TR": ("^SP500TR", "S&P 500 Total Return", "US Large-Cap Equities (TR)"),
        "MSCI_WORLD": ("URTH", "MSCI World (URTH)", "Global Developed Equities (USD)"),
        "EUROSTOXX50": ("^STOXX50E", "EuroStoxx 50", "Top 50 European Blue-Chips"),
        "CHINA50": ("FXI", "China Large-Cap (FXI)", "Chinese Large-Cap Equities (USD)"),
        "NASDAQ100": ("^NDX", "Nasdaq 100", "US Tech Growth Index"),
    }
    benchmarks: Dict[str, Any] = dict(cached_benchmarks or {})
    spx_monthly: Dict[str, float] = dict(cached_spx_monthly or {})

    for key, (sym, label, sub) in symbols.items():
        try:
            hist = yf.Ticker(sym).history(start="2019-12-25", end=end_str, interval="1d", auto_adjust=True)
            if hist is None or hist.empty:
                continue
            hist = hist.dropna(subset=["Close"])
            if hist.empty:
                continue
            if hist.index.tz is not None:
                hist.index = hist.index.tz_localize(None)
            years: Dict[str, float] = {}
            for y in range(2020, last_year + 1):
                prev = hist[hist.index < f"{y}-01-01"]
                cur = hist[hist.index.year == y]
                if not prev.empty and not cur.empty:
                    years[str(y)] = round(float((cur["Close"].iloc[-1] / prev["Close"].iloc[-1] - 1.0) * 100.0), 2)
            base_pre2020 = hist[hist.index < "2020-01-01"]
            if base_pre2020.empty:
                continue
            cum = round(float((hist["Close"].iloc[-1] / base_pre2020["Close"].iloc[-1] - 1.0) * 100.0), 2)
            benchmarks[key] = {
                "symbol": sym,
                "label": label,
                "sub": sub,
                "years": years,
                "cumulative_pct": cum,
            }
            if key == "SPX_TR":
                month_ends = hist["Close"].resample("ME").last().dropna()
                new_spx: Dict[str, float] = {}
                for i in range(1, len(month_ends)):
                    ym = month_ends.index[i].strftime("%Y-%m")
                    new_spx[ym] = float(month_ends.iloc[i] / month_ends.iloc[i - 1] - 1.0)
                if new_spx:
                    spx_monthly = new_spx
        except Exception as e:
            print(f"⚠️ Error fetching benchmark {sym}: {e}")

    return benchmarks, spx_monthly


def load_dashboard_market_data(force_refresh: bool = False, max_age_hours: float = 6.0) -> Dict[str, Any]:
    """Load cached eToro profile, benchmarks, and SPX TR monthly series; refresh when stale or forced."""
    now_utc = datetime.now(timezone.utc)
    cached: Dict[str, Any] = {}
    if os.path.exists(DASHBOARD_MARKET_CACHE_FILE):
        try:
            with open(DASHBOARD_MARKET_CACHE_FILE, "r", encoding="utf-8") as f:
                cached = json.load(f)
        except Exception as e:
            print(f"⚠️ Error reading {DASHBOARD_MARKET_CACHE_FILE}: {e}")

    if not force_refresh and cached.get("updated_at"):
        try:
            updated_at = datetime.fromisoformat(str(cached["updated_at"]).replace("Z", "+00:00"))
            age_hours = (now_utc - updated_at).total_seconds() / 3600.0
            if age_hours < max_age_hours and cached.get("benchmarks") and cached.get("profile"):
                return cached
        except Exception:
            pass

    profile = dict(cached.get("profile") or {})
    live_profile = _fetch_etoro_rankings_profile()
    if live_profile:
        live_profile = etoro_gain_guard.guard_profile_win_rate(live_profile, cached.get("profile") or {})
        profile.update({k: v for k, v in live_profile.items() if v is not None})

    benchmarks, spx_monthly = _fetch_benchmarks_and_spx_monthly(
        end_year=now_utc.year,
        cached_benchmarks=cached.get("benchmarks"),
        cached_spx_monthly=cached.get("spx_monthly"),
    )

    if not profile:
        profile = {
            "risk_score": 4,
            "max_daily_risk": 4,
            "max_monthly_risk": 4,
            "win_rate_1y": 59.8,
            "win_rate_2y": 63.2,
            "trades_1y": 0,
            "copiers": 0,
            "aum_tier": "",
            "long_pct": 100.0,
            "low_lev_pct": 100.0,
            "peak_to_valley_1y": -12.43,
        }

    result = {
        "updated_at": now_utc.isoformat(),
        "profile": profile,
        "benchmarks": benchmarks,
        "spx_monthly": spx_monthly,
    }
    if live_profile or benchmarks:
        try:
            os.makedirs(os.path.dirname(DASHBOARD_MARKET_CACHE_FILE), exist_ok=True)
            with open(DASHBOARD_MARKET_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
        except Exception as e:
            print(f"⚠️ Could not write {DASHBOARD_MARKET_CACHE_FILE}: {e}")
    return result


def _months_between(ym1: str, ym2: str) -> int:
    y1, m1 = map(int, ym1.split("-"))
    y2, m2 = map(int, ym2.split("-"))
    return max(1, (y2 - y1) * 12 + (m2 - m1))


def _fmt_ym(ym: str) -> str:
    return datetime.strptime(ym, "%Y-%m").strftime("%b %Y")


def compute_drawdowns_from_monthly(monthly_data: Dict[str, Dict[str, Optional[float]]]) -> List[Dict[str, Any]]:
    """Compute actual peak-to-trough drawdowns (Fall & Total Underwater months) from monthly returns."""
    months_map = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    monthly_dec: Dict[str, float] = {}
    for y_str in sorted(monthly_data.keys()):
        row = monthly_data.get(y_str, {})
        for idx, mon in enumerate(months_map, start=1):
            val = row.get(mon)
            if val is not None:
                monthly_dec[f"{y_str}-{idx:02d}"] = float(val) / 100.0

    keys = sorted(monthly_dec.keys())
    if not keys:
        return HISTORICAL_DRAWDOWNS

    equity = 1.0
    peak = 1.0
    peak_m = keys[0]
    dds: List[Dict[str, Any]] = []
    in_dd = False
    cur_trough = 0.0
    cur_trough_m = ""
    cur_start_m = ""

    for k in keys:
        equity *= 1.0 + monthly_dec[k]
        if equity >= peak:
            if in_dd:
                fall_dur = _months_between(cur_start_m, cur_trough_m)
                rec_dur = _months_between(cur_trough_m, k)
                total_dur = _months_between(cur_start_m, k)
                dds.append({
                    "depth_val": round(cur_trough * 100.0, 2),
                    "depth": f"{cur_trough * 100.0:.2f}%",
                    "start": _fmt_ym(cur_start_m),
                    "trough": _fmt_ym(cur_trough_m),
                    "end": _fmt_ym(k),
                    "fall_months": f"{fall_dur} mo",
                    "recovery_months": f"{rec_dur} mo",
                    "months": f"{total_dur} mo",
                })
                in_dd = False
            peak = equity
            peak_m = k
        else:
            dd = equity / peak - 1.0
            if not in_dd:
                in_dd = True
                cur_start_m = peak_m
                cur_trough = dd
                cur_trough_m = k
            elif dd < cur_trough:
                cur_trough = dd
                cur_trough_m = k

    if in_dd:
        fall_dur = _months_between(cur_start_m, cur_trough_m)
        total_dur = _months_between(cur_start_m, keys[-1])
        dds.append({
            "depth_val": round(cur_trough * 100.0, 2),
            "depth": f"{cur_trough * 100.0:.2f}%",
            "start": _fmt_ym(cur_start_m),
            "trough": _fmt_ym(cur_trough_m),
            "end": "Ongoing",
            "fall_months": f"{fall_dur} mo",
            "recovery_months": "—",
            "months": f"{total_dur}+ mo",
        })

    dds.sort(key=lambda x: x["depth_val"])
    return dds[:5]


def _compute_gauge_window(
    monthly_dec: Dict[str, float],
    spx_monthly: Dict[str, float],
    keys: List[str],
    label_suffix: str,
    rf_annual: float = 0.04,
) -> List[Dict[str, Any]]:
    if len(keys) < 6:
        return GAUGE_METRICS
    ra = [monthly_dec[k] for k in keys]
    rb = [spx_monthly[k] for k in keys]
    rf_m = rf_annual / 12.0
    mean_a = statistics.mean(ra)
    mean_b = statistics.mean(rb)
    std_b = statistics.stdev(rb)
    cov = sum((a - mean_a) * (b - mean_b) for a, b in zip(ra, rb)) / (len(keys) - 1)
    beta = (cov / (std_b ** 2)) if std_b > 0 else 1.0
    ann_a = (math.prod(1.0 + a for a in ra)) ** (12.0 / len(keys)) - 1.0
    ex_a = [a - rf_m for a in ra]
    std_ex = statistics.stdev(ex_a)
    sharpe = (statistics.mean(ex_a) / std_ex) * math.sqrt(12.0) if std_ex > 0 else 0.0
    down = [min(0.0, a - rf_m) for a in ra]
    dd_dev = math.sqrt(sum(x * x for x in down) / len(keys))
    sortino = (statistics.mean(ex_a) / dd_dev) * math.sqrt(12.0) if dd_dev > 0 else 0.0
    alpha = (mean_a - rf_m - beta * (mean_b - rf_m)) * 12.0
    gains = sum(a for a in ra if a > 0)
    losses = -sum(a for a in ra if a < 0)
    omega = gains / losses if losses > 0 else 0.0
    treynor = (ann_a - rf_annual) / beta if beta != 0 else 0.0
    active = [a - b for a, b in zip(ra, rb)]
    std_act = statistics.stdev(active)
    info = (statistics.mean(active) / std_act) * math.sqrt(12.0) if std_act > 0 else 0.0
    eq = 1.0
    pk = 1.0
    mdd = 0.0
    for a in ra:
        eq *= 1.0 + a
        pk = max(pk, eq)
        mdd = min(mdd, eq / pk - 1.0)
    calmar = ann_a / abs(mdd) if mdd < 0 else 0.0

    return [
        {
            "id": "beta",
            "name": "Beta vs S&P 500 TR",
            "value": f"{beta:.2f}",
            "min": 0.0,
            "max": 2.0,
            "pos": round(beta, 2),
            "inverse": True,
            "desc": f"{label_suffix} sensitivity to S&P 500 TR",
            "meaning": "Measures how much the portfolio fluctuates relative to the S&P 500 Total Return (1.00 = market sensitivity).",
            "copier_takeaway": "Values below 1.00 indicate lower systematic volatility than the broad US market index.",
        },
        {
            "id": "sharpe",
            "name": "Sharpe Ratio",
            "value": f"{sharpe:.2f}",
            "min": 0.0,
            "max": 2.0,
            "pos": round(sharpe, 2),
            "inverse": False,
            "desc": f"Excess return / total vol (Rf {rf_annual * 100:.0f}%)",
            "meaning": "Evaluates annualized excess return over a 4% risk-free rate per unit of monthly volatility.",
            "copier_takeaway": "Higher is better: above 1.00 signals strong risk-adjusted return over the selected period.",
        },
        {
            "id": "sortino",
            "name": "Sortino Ratio",
            "value": f"{sortino:.2f}",
            "min": 0.0,
            "max": 3.0,
            "pos": round(sortino, 2),
            "inverse": False,
            "desc": "Excess return / downside deviation",
            "meaning": "Like Sharpe, but penalizes only negative excess-return months rather than upside spikes.",
            "copier_takeaway": "Highlights how efficiently upside compounding is balanced against downside drops.",
        },
        {
            "id": "alpha",
            "name": "Jensen's Alpha",
            "value": f"{alpha * 100.0:+.2f}%",
            "min": -10.0,
            "max": 10.0,
            "pos": round(alpha * 100.0, 2),
            "inverse": False,
            "desc": "Annualized active return vs CAPM",
            "meaning": "Annualized return above (or below) what CAPM predicts given the portfolio's Beta to S&P 500 TR.",
            "copier_takeaway": "Positive alpha indicates return generated beyond broad market exposure.",
        },
        {
            "id": "omega",
            "name": "Omega Ratio",
            "value": f"{omega:.2f}",
            "min": 0.0,
            "max": 3.5,
            "pos": round(omega, 2),
            "inverse": False,
            "desc": "Sum of gains / sum of losses (0%)",
            "meaning": "Ratio of cumulative positive monthly returns to cumulative negative monthly returns.",
            "copier_takeaway": "Above 1.50 means winning months comfortably outweigh losing months in magnitude.",
        },
        {
            "id": "treynor",
            "name": "Treynor Ratio",
            "value": f"{treynor:.2f}",
            "min": 0.0,
            "max": 0.35,
            "pos": round(treynor, 2),
            "inverse": False,
            "desc": "Excess CAGR per unit of Beta",
            "meaning": "Annualized return above 4% risk-free rate divided by Beta vs S&P 500 TR.",
            "copier_takeaway": "Shows how effectively systematic market risk is compensated.",
        },
        {
            "id": "info",
            "name": "Information Ratio",
            "value": f"{info:.2f}",
            "min": -1.0,
            "max": 1.0,
            "pos": round(info, 2),
            "inverse": False,
            "desc": "Consistency of active outperformance",
            "meaning": "Mean monthly active return vs S&P 500 TR divided by tracking error (annualized).",
            "copier_takeaway": "Measures how steadily the portfolio outperforms its benchmark month after month.",
        },
        {
            "id": "calmar",
            "name": "Calmar Ratio",
            "value": f"{calmar:.2f}",
            "min": 0.0,
            "max": 2.5,
            "pos": round(calmar, 2),
            "inverse": False,
            "desc": f"CAGR / Max DD ({mdd * 100.0:.2f}%)",
            "meaning": "Annualized return divided by maximum monthly peak-to-trough drawdown over the selected period.",
            "copier_takeaway": "Above 1.00 means annualized return exceeds the worst monthly drawdown in the window.",
        },
    ]


def build_stress_tests(
    monthly_data: Dict[str, Dict[str, Optional[float]]],
    benchmarks: Dict[str, Any],
) -> List[Dict[str, str]]:
    """Build verified historical stress test cards from live monthly returns & benchmark series."""
    ar_2020 = float((monthly_data.get("2020") or {}).get("Total") or 0.0)
    ar_2022 = float((monthly_data.get("2022") or {}).get("Total") or 0.0)
    ar_2023 = float((monthly_data.get("2023") or {}).get("Total") or 0.0)
    ar_2024 = float((monthly_data.get("2024") or {}).get("Total") or 0.0)
    ar_2324 = ((1.0 + ar_2023 / 100.0) * (1.0 + ar_2024 / 100.0) - 1.0) * 100.0

    spx_y = (benchmarks.get("SPX_TR") or {}).get("years") or {}
    msci_y = (benchmarks.get("MSCI_WORLD") or {}).get("years") or {}
    ndx_y = (benchmarks.get("NASDAQ100") or {}).get("years") or {}

    msci_2324 = ((1.0 + float(msci_y.get("2023", 23.95)) / 100.0) * (1.0 + float(msci_y.get("2024", 18.66)) / 100.0) - 1.0) * 100.0
    spx_2324 = ((1.0 + float(spx_y.get("2023", 26.29)) / 100.0) * (1.0 + float(spx_y.get("2024", 25.02)) / 100.0) - 1.0) * 100.0
    ndx_2022 = float(ndx_y.get("2022", -32.97))

    return [
        {
            "event": "Covid Pandemic Year",
            "period": "Full Year 2020",
            "portfolio_ret": f"{ar_2020:+.2f}%",
            "tone": "success",
            "desc": "Swift tactical positioning into cloud software, enabling tech platforms, and healthcare diagnostics during global market panic.",
            "benchmark_note": f"S&P 500 TR: {float(spx_y.get('2020', 18.4)):+.1f}% | MSCI World: {float(msci_y.get('2020', 15.8)):+.1f}%",
        },
        {
            "event": "Inflation & Rate Hike Shock",
            "period": "Full Year 2022 (Bear Market)",
            "portfolio_ret": f"{ar_2022:+.2f}%",
            "tone": "info",
            "desc": "Drawdown mitigated relative to tech-heavy indices through energy majors, utilities, and defensive safe-haven exposure.",
            "benchmark_note": f"Nasdaq 100: {ndx_2022:+.1f}% (vs NDX: {ar_2022 - ndx_2022:+.1f} pp)",
        },
        {
            "event": "AI Secular Wave & Power Grid",
            "period": "Years 2023 – 2024 (Combined)",
            "portfolio_ret": f"{ar_2324:+.2f}%",
            "tone": "success",
            "desc": "Exposure to accelerated computing silicon (NVIDIA, Broadcom, TSMC) and clean nuclear energy demand for AI data centers.",
            "benchmark_note": f"MSCI World: {msci_2324:+.1f}% ({ar_2324 - msci_2324:+.1f} pp) | S&P 500 TR: {spx_2324:+.1f}% ({ar_2324 - spx_2324:+.1f} pp)",
        },
    ]


def build_referrals_list(now_utc: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Return curated community referrals (eToro, Pulsar Money, Nomadz) with promo expiry awareness."""
    now = now_utc or datetime.now(timezone.utc)
    dec_promo_active = now < datetime(2027, 1, 1, tzinfo=timezone.utc)
    pulsar_desc = (
        "Dec 2026 Annual PRO ($120/yr) promo gives 4,000 Pulsar Points back ($40 ref. value at 25%/50% redemption; ends Jan 1, 2027 UTC), lowering net cost to $80/yr (~$6.67/mo). Rates vary by campaign."
        if dec_promo_active
        else "Web3 multi-currency money app with USD/EUR accounts, virtual card cashback in USDC (Pulsar Points), and Boosted Cashback at selected merchants. Check the app for current plan rates and promos."
    )
    pulsar_points = [
        "PRO cashback: 4% ($0–$1k/mo), 5% ($1k–$1.5k), 1% ($1.5k–$10k)",
        (
            "4,000 pts promo back on $120/yr → net $80/yr (~$167–$190/mo break-even)"
            if dec_promo_active
            else "Annual PRO ($120/yr) or monthly ($9.99/mo); redeem points in USDC"
        ),
        "+2% Boosted Cashback (cap $25/mo, e.g. AI, Netflix, Uber, Lidl)",
        "0% FX fee same currency (USD/EUR), up to 1% cross-currency",
    ]
    return [
        {
            "id": "etoro",
            "name": "eToro Copy Trading",
            "badge": "Core Platform",
            "badge_tone": "badge-success",
            "highlight": "0% Management Fees",
            "tagline": "Copy the exact live portfolio 1:1 with real underlying assets.",
            "description": "Create an account on eToro and replicate Andrea Ravalli's multi-asset strategy automatically in real time with zero leverage (1x).",
            "code": None,
            "url": "https://med.etoro.com/B10215_A132099_TClick.aspx",
            "cta_label": "Join eToro Partner Link",
            "secondary_url": "https://www.etoro.com/people/AndreaRavalli",
            "secondary_label": "View Live Profile",
            "points": [
                "100% long-only, low-leverage allocation (1x)",
                "Automatic proportional trade replication",
                "Verified public track record since 2020",
            ],
            "is_new": False,
        },
        {
            "id": "pulsar",
            "name": "Pulsar Money",
            "badge": "NEW · CASHBACK",
            "badge_tone": "badge-info",
            "highlight": "Up to 5% + 2% Boost",
            "tagline": "Card cashback in USDC — Annual PRO pays for itself fast.",
            "description": pulsar_desc,
            "code": "EDMSX",
            "url": "https://pulsar.money/i/EDMSX?s=tg",
            "cta_label": "Join Pulsar Money",
            "secondary_url": None,
            "secondary_label": None,
            "points": pulsar_points,
            "is_new": True,
        },
        {
            "id": "nomadz",
            "name": "Nomadz",
            "badge": "Travel Partner",
            "badge_tone": "badge-secondary",
            "highlight": "Extra $SOL Discount",
            "tagline": "Discounted stays, boutique hotels & coliving worldwide.",
            "description": "Community lifestyle perk for digital nomads and investors. Unlock discounted stays globally and get an extra on-chain discount when paying with Solana ($SOL).",
            "code": "y453MHFA",
            "url": "https://nomadz.xyz/sign-up?referralCode=y453MHFA",
            "cta_label": "Claim Discount on Nomadz",
            "secondary_url": None,
            "secondary_label": None,
            "points": [
                "Curated hotels, villas & coliving hubs globally",
                "Additional discount when checking out in $SOL",
                "Free signup with invite code y453MHFA",
            ],
            "is_new": False,
        },
    ]


def _compute_asset_version() -> str:
    h = hashlib.sha256()
    for rel in ("static/css/site.css", "static/js/app.js"):
        fpath = os.path.join(DOCS_DIR, rel)
        if os.path.exists(fpath):
            with open(fpath, "rb") as f:
                h.update(f.read())
    return h.hexdigest()[:10]


def generate_html_dashboard(
    output_path: str = DOCS_INDEX_HTML,
    force_refresh_market: bool = False,
) -> str:
    """
    Generate the Tailwind v4 + daisyUI v5 GitHub Pages portal from src/dashboard_template.html
    with verified live/cached eToro metrics, benchmarks, dividends, holdings, referrals, and analytics.
    """
    sync_assets_to_docs()

    data = load_local_analytics()
    insights = compute_insights(data)
    posts = data.get("posts", [])

    weights_map = load_portfolio_weights()
    holdings_with_weights = []
    for h in HOLDINGS_DATA:
        item = dict(h)
        item["weight"] = weights_map.get(h["ticker"], 1.0)
        holdings_with_weights.append(item)
    holdings_with_weights.sort(key=lambda x: x.get("weight", 0.0), reverse=True)
    holdings_count = len(holdings_with_weights)

    alloc_distributions = compute_allocation_distributions(holdings_with_weights)
    monthly_data = fetch_monthly_returns_matrix()
    market_data = load_dashboard_market_data(force_refresh=force_refresh_market)
    profile = market_data.get("profile", {})
    benchmarks = market_data.get("benchmarks", {})
    spx_monthly = market_data.get("spx_monthly", {})

    div_suite = build_dynamic_dividend_suite(holdings_with_weights)
    seasonality_data = compute_seasonality(monthly_data)
    drawdowns = compute_drawdowns_from_monthly(monthly_data)
    stress_tests = build_stress_tests(monthly_data, benchmarks)

    months_keys = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    monthly_dec: Dict[str, float] = {}
    comp = 1.0
    tot_months = 0
    pos_months = 0
    for y_str in sorted(monthly_data.keys()):
        try:
            if int(y_str) < 2020:
                continue
        except (ValueError, TypeError):
            continue
        row = monthly_data[y_str]
        for idx, mon in enumerate(months_keys, start=1):
            val = row.get(mon)
            if val is not None:
                v = float(val)
                comp *= 1.0 + v / 100.0
                monthly_dec[f"{y_str}-{idx:02d}"] = v / 100.0
                tot_months += 1
                if v > 0:
                    pos_months += 1

    hero_total_ret = (comp - 1.0) * 100.0 if tot_months > 0 else 171.1
    hero_years = max(1.0, tot_months / 12.0) if tot_months > 0 else 7.0
    hero_cagr = ((comp ** (1.0 / hero_years)) - 1.0) * 100.0 if tot_months > 0 else 15.3
    hero_doubling = (72.0 / hero_cagr) if hero_cagr > 0 else 4.7
    prof_months_pct = (pos_months / tot_months) * 100.0 if tot_months > 0 else 0.0

    now_utc = datetime.now(timezone.utc)
    curr_year = now_utc.year
    curr_ytd = float((monthly_data.get(str(curr_year)) or {}).get("Total") or 0.0)
    hero_total_return_str = f"+{hero_total_ret:.1f}%" if hero_total_ret >= 0 else f"{hero_total_ret:.1f}%"
    sync_human = now_utc.strftime("%d %b %Y, %H:%M UTC")

    all_common = sorted(k for k in monthly_dec if k in spx_monthly)
    keys_3y = all_common[-36:]
    gauges = {
        "3Y": _compute_gauge_window(monthly_dec, spx_monthly, keys_3y, "3Y monthly"),
        "ALL": _compute_gauge_window(monthly_dec, spx_monthly, all_common, "2020+ monthly"),
    }

    keys_c = ["tech", "pharma", "energy", "consumer", "safe_haven"]
    off_diag = [CORRELATION_CLUSTERS[i][keys_c[j]] for i in range(len(CORRELATION_CLUSTERS)) for j in range(i + 1, len(CORRELATION_CLUSTERS))]
    avg_corr = round(statistics.mean(off_diag), 2) if off_diag else 0.0

    snapshot = {
        "meta": {
            "synced_at": sync_human,
            "current_year": curr_year,
            "rf_rate_pct": 4.0,
            "gauge_window_3y": f"{_fmt_ym(keys_3y[0])} – {_fmt_ym(keys_3y[-1])}" if keys_3y else "Last 36 Months",
            "gauge_window_all": f"{_fmt_ym(all_common[0])} – {_fmt_ym(all_common[-1])}" if all_common else "Since Jan 2020",
            "post_analytics_updated": data.get("last_updated", ""),
        },
        "hero": {
            "total_return_pct": round(hero_total_ret, 1),
            "total_return_str": hero_total_return_str,
            "cagr_pct": round(hero_cagr, 1),
            "cagr_str": f"~{hero_cagr:.1f}%",
            "doubling_str": f"~{hero_doubling:.1f} Years",
            "ytd_2026_str": f"{curr_ytd:+.2f}%",
            "holdings_count": holdings_count,
            "profitable_months_pct": round(prof_months_pct, 1),
            "profitable_months_count": pos_months,
            "total_months": tot_months,
        },
        "profile": profile,
        "gauges": gauges,
        "monthly_data": monthly_data,
        "benchmarks": benchmarks,
        "dividends": {
            "portfolio_yield_str": div_suite["portfolio_yield_str"],
            "payers_count": div_suite["payers_count"],
            "total_holdings": div_suite["total_holdings"],
            "next_30d_count": div_suite["next_30d_count"],
            "breakdown": div_suite["breakdown"],
            "upcoming": div_suite["upcoming"],
        },
        "drawdowns": drawdowns,
        "correlation": {
            "avg_off_diag": avg_corr,
            "rows": CORRELATION_CLUSTERS,
        },
        "stress_tests": stress_tests,
        "seasonality": seasonality_data,
        "allocations": alloc_distributions,
        "holdings": holdings_with_weights,
        "referrals": build_referrals_list(now_utc),
        "creator_analytics": {
            "insights": insights,
            "posts": posts,
        },
    }

    with open(DASHBOARD_TEMPLATE_FILE, "r", encoding="utf-8") as f:
        template_html = f.read()

    meta_desc = html_lib.escape(
        f"Official portfolio hub of Andrea Ravalli (eToro Popular Investor): verified track record "
        f"({hero_total_return_str} since 2020), {div_suite['payers_count']} out of {holdings_count} dividend payers, "
        f"monthly returns heatmap, quantitative risk metrics, holdings explorer, and curated referrals.",
        quote=True,
    )
    safe_json = json.dumps(snapshot, ensure_ascii=False).replace("</", "<\\/")
    rendered = (
        template_html
        .replace("__META_DESC__", meta_desc)
        .replace("__ASSET_VER__", _compute_asset_version())
        .replace("__CURRENT_YEAR__", str(curr_year))
        .replace("__PORTFOLIO_DATA__", safe_json)
    )

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(rendered)

    print(f"✅ Generated redesigned portfolio portal: {output_path} ({len(rendered)} bytes)")
    return output_path


def update_and_build_dashboard(force_refresh_market: bool = False):
    """Syncs live eToro metrics and regenerates the GitHub Pages dashboard."""
    print("🔄 Syncing eToro metrics and building GitHub Pages portal...")
    sync_etoro_metrics()
    generate_html_dashboard(force_refresh_market=force_refresh_market)


if __name__ == "__main__":
    update_and_build_dashboard(force_refresh_market=True)
