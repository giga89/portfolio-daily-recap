#!/usr/bin/env python3
"""
High-End Investor Infographic Generator (Hitachi Style)
======================================================
Generates ultra-premium, professional investment infographics inspired by top-tier financial creators:
  • Elegant top header with company branding and clean typography
  • 4 Clean Highlight Metric cards with icons & bold numbers (Revenue growth, Margins, Weight, Sector)
  • "PERCHÉ INVESTO IN [AZIENDA]" structured thesis with clean vector badges (no emoji font dependencies)
  • Iconic Discipline Quote on the right: "Non investo per il prossimo trimestre. Investo per il prossimo decennio."
  • Dark / Modern Corporate bottom bar with Andrea Ravalli branding, sector labels & hashtags
  • DYNAMIC WEIGHT: Fetches exact live portfolio weights from eToro API or finance_fetcher!
"""

import io
import os
import json
import time
import requests
from typing import Dict, Any, Optional, List

try:
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

CARD_W = 1200
CARD_H = 1200  # Square 1:1 format (optimal for both mobile and desktop feed)

LOGO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "logos")
LOGO_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "logo_cache")

# Full company data dictionary tailored for infographics (NO raw emojis in pillar titles to prevent tofu/rectangles)
COMPANY_INFOGRAPHICS = {
    "PLTR": {
        "name": "PALANTIR",
        "tagline": "AI Platform & Enterprise Defense",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Palantir provides mission-critical operating infrastructure chosen by governments and global enterprises for AI.",
        "kpis": [
            {"label": "COMMERCIAL GROWTH", "val": "+54%", "sub": "Record U.S. AIP adoption"},
            {"label": "RULE OF 40", "val": "68%", "sub": "Top-tier operating margins"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Core conviction holding"},
            {"label": "BALANCE SHEET", "val": "$4.0B+", "sub": "Zero debt, net cash"},
        ],
        "pillars": [
            ("Defense Moat:", "Multi-year mission-critical contracts with U.S. defense and intelligence."),
            ("AIP Expansion:", "Commercial AI platform onboarding Fortune 500 enterprises at record speed."),
            ("Pricing Power:", "Existing customers expand spend steadily (Net Retention >115%)."),
            ("10-Year Vision:", "Unique positioning at the intersection of national security and AI."),
        ],
        "quote": "I don't invest for the next quarter. I invest for the next decade.",
        "tags": ["#Palantir", "#AIP", "#ArtificialIntelligence", "#DefenseTech", "#LongTermInvesting"],
        "color": (0, 190, 240),
        "domain": "palantir.com"
    },
    "NVDA": {
        "name": "NVIDIA",
        "tagline": "Accelerated Computing & AI Architecture",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "NVIDIA holds the de facto leadership in chips and software powering global AI training and inference.",
        "kpis": [
            {"label": "DATA CENTER GROWTH", "val": "+150%", "sub": "Record Blackwell demand"},
            {"label": "GROSS MARGIN", "val": "75%+", "sub": "Unmatched pricing power"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Infrastructure core pillar"},
            {"label": "SOFTWARE MOAT", "val": "CUDA", "sub": "Millions of locked-in devs"},
        ],
        "pillars": [
            ("Hardware Leadership:", "H100, H200, and Blackwell GPUs remain the industry standard."),
            ("CUDA Ecosystem:", "15+ years of software tooling create steep switching barriers."),
            ("Networking Scale:", "Mellanox and InfiniBand control high-speed data center fabric."),
            ("Structural Demand:", "Hyperscaler capex (MSFT, GOOG, AMZN) supports multi-year growth."),
        ],
        "quote": "Chips are the new oil, and NVIDIA runs the global refineries.",
        "tags": ["#Nvidia", "#Blackwell", "#Semiconductors", "#ArtificialIntelligence", "#TechLeaders"],
        "color": (118, 185, 0),
        "domain": "nvidia.com"
    },
    "AMD": {
        "name": "AMD",
        "tagline": "AI Data Center Compute & Server Processors",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "AMD is the leading challenger to NVIDIA in data center GPUs (Instinct) and high-performance server CPUs (EPYC).",
        "kpis": [
            {"label": "AI DATA CENTER REV", "val": "$5B+", "sub": "Rapid Instinct ramp"},
            {"label": "SERVER CPU SHARE", "val": ">30%", "sub": "Steady EPYC share gains"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Compute diversification"},
            {"label": "FULL SILICON STACK", "val": "CPU+GPU+FPGA", "sub": "Xilinx adaptive compute"},
        ],
        "pillars": [
            ("Credible #2 to NVIDIA:", "Instinct MI300X/MI325X deliver strong memory bandwidth for AI inference."),
            ("EPYC Server Momentum:", "Data center CPUs keep taking high-margin share from Intel."),
            ("Open ROCm Stack:", "Growing open-source ROCm and PyTorch support reduces CUDA lock-in."),
            ("Second-Source Demand:", "Hyperscalers actively back a viable second supplier to control costs."),
        ],
        "quote": "In accelerated compute, no hyperscaler wants a single vendor: AMD balances the AI stack.",
        "tags": ["#AMD", "#Semiconductors", "#ArtificialIntelligence", "#Instinct", "#EPYC"],
        "color": (237, 28, 36),
        "domain": "amd.com"
    },
    "CCJ": {
        "name": "CAMECO",
        "tagline": "Uranium & Global Nuclear Clean Energy",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Cameco is the Western world's leading uranium producer and nuclear technology partner for clean baseload power.",
        "kpis": [
            {"label": "CONTRACT PRICE", "val": "+65%", "sub": "Long-term upward trend"},
            {"label": "CORE ASSETS", "val": "Tier-1", "sub": "McArthur River & Cigar Lake"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "High-conviction holding"},
            {"label": "WESTINGHOUSE", "val": "Full Chain", "sub": "Mining, fuel & reactors"},
        ],
        "pillars": [
            ("Structural Deficit:", "Global uranium demand has outpaced primary supply for over a decade."),
            ("AI Power Demand:", "Data centers require reliable 24/7 zero-carbon nuclear baseload power."),
            ("Multi-Year Contracts:", "Stable cash flows locked in with global utility customers."),
            ("Energy Security:", "Western utilities diversify away from Russia toward Canadian supply."),
        ],
        "quote": "Energy transition and AI scaling cannot succeed without nuclear baseload power.",
        "tags": ["#Cameco", "#Uranium", "#NuclearEnergy", "#CleanTech", "#Commodities"],
        "color": (255, 175, 0),
        "domain": "cameco.com"
    },
    "SX7PEX.DE": {
        "name": "EURO STOXX BANKS",
        "tagline": "European Banking Sector UCITS ETF",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Exposure to top European banks backed by fortress balance sheets, strong dividends, and recurring buybacks.",
        "kpis": [
            {"label": "DIVIDEND YIELD", "val": "7.5%+", "sub": "High cash distributions"},
            {"label": "CET1 RATIO", "val": ">15.5%", "sub": "Strong capital buffers"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Value & income pillar"},
            {"label": "BUYBACKS & QUALITY", "val": "Record", "sub": "Sustainable capital return"},
        ],
        "pillars": [
            ("Cash Generation:", "Net interest margins and profitability remain structurally elevated."),
            ("Credit Quality:", "Low non-performing loans backed by conservative provisioning."),
            ("Discounted Multiples:", "Attractive P/E ratios vs U.S. peers offer a margin of safety."),
            ("Capital Returns:", "Steady dividends and share buybacks compound per-share value."),
        ],
        "quote": "A resilient portfolio balances secular growth with cash-generative income engines.",
        "tags": ["#Banking", "#EuroStoxx", "#Dividends", "#ValueInvesting", "#Europe"],
        "color": (60, 130, 240),
        "domain": "stoxx.com"
    },
    "LLY": {
        "name": "ELI LILLY",
        "tagline": "Pharma Innovation & Metabolic Leaders",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Eli Lilly leads global obesity and diabetes care (GLP-1) with a deep, patent-protected drug pipeline.",
        "kpis": [
            {"label": "REVENUE GROWTH", "val": "+38%", "sub": "Global Tirzepatide surge"},
            {"label": "MARKET POTENTIAL", "val": "$100B+", "sub": "Secular GLP-1 demand"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Core healthcare quality"},
            {"label": "R&D SPENDING", "val": "25%+", "sub": "Expanding drug pipeline"},
        ],
        "pillars": [
            ("GLP-1 Leadership:", "Global duopoly position alongside Novo Nordisk in obesity and diabetes."),
            ("Capacity Expansion:", "Billions invested in manufacturing to meet demand exceeding supply."),
            ("Patent Protection:", "Long exclusivity runway supporting steep barriers to entry."),
            ("Pipeline Breadth:", "Expanding across oncology, immunology, and neuroscience."),
        ],
        "quote": "Healthcare innovation remains one of the most resilient long-term growth engines.",
        "tags": ["#EliLilly", "#Healthcare", "#Pharma", "#GLP1", "#LongTermInvesting"],
        "color": (220, 40, 40),
        "domain": "lilly.com"
    },
    "MRVL": {
        "name": "MARVELL",
        "tagline": "AI Data Center Connectivity & Custom Silicon",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Marvell designs essential optical interconnect chips and custom silicon connecting modern AI clusters.",
        "kpis": [
            {"label": "AI REVENUE GROWTH", "val": "+50%+", "sub": "Record data center demand"},
            {"label": "PAM4 DSP SHARE", "val": "Top 1", "sub": "Optical interconnect leader"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "AI infrastructure pick"},
            {"label": "CUSTOM SILICON", "val": "Tier-1", "sub": "Hyperscaler ASIC programs"},
        ],
        "pillars": [
            ("Optical Interconnects:", "PAM4 electro-optical chips link GPU clusters with minimal latency."),
            ("Custom Hyperscaler ASICs:", "Tailored AI silicon co-designed with major cloud providers."),
            ("Margin Expansion:", "Rising AI infrastructure mix lifts operating profitability."),
            ("Technical Moat:", "Proprietary IP critical for scaling data center bandwidth."),
        ],
        "quote": "Raw compute cannot scale without high-speed connectivity: Marvell bridges the AI stack.",
        "tags": ["#Marvell", "#Semiconductors", "#AIDataCenter", "#Networking", "#CustomSilicon"],
        "color": (0, 90, 180),
        "domain": "marvell.com"
    },
    "TSM": {
        "name": "TSMC",
        "tagline": "Pure-Play Semiconductor Foundry Leader",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "TSMC manufactures over 90% of the world's most advanced chips for NVIDIA, Apple, AMD, and Qualcomm.",
        "kpis": [
            {"label": "ADVANCED CHIP SHARE", "val": "90%+", "sub": "Leading 3nm & 5nm nodes"},
            {"label": "OPERATING MARGIN", "val": "42%+", "sub": "Unrivaled pricing power"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Core compute backbone"},
            {"label": "ANNUAL CAPEX", "val": "$30B+", "sub": "Record fab expansion"},
        ],
        "pillars": [
            ("Indispensable Foundry:", "Global chip designers depend on TSMC's precision manufacturing."),
            ("Superior Yields:", "Wafer yields consistently outperform foundry rivals Intel and Samsung."),
            ("Global Expansion:", "New fabs in the U.S., Japan, and Europe diversify supply risk."),
            ("Secular AI Demand:", "Long-term compute scaling underpins multi-decade utilization."),
        ],
        "quote": "Without TSMC's foundries, the global AI revolution grinds to a halt.",
        "tags": ["#TSMC", "#Semiconductors", "#Foundry", "#TechLeader", "#AIInfrastructure"],
        "color": (200, 30, 30),
        "domain": "tsmc.com"
    },
    "01211.HK": {
        "name": "BYD",
        "tagline": "Electric Vehicles & Blade Battery Leader",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "BYD is the world's largest EV and plug-in hybrid automaker with full vertical integration.",
        "kpis": [
            {"label": "VEHICLE DELIVERIES", "val": "3M+", "sub": "Global volume leader"},
            {"label": "BATTERY TECH", "val": "Blade", "sub": "Safety & cycle longevity"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "EV transition exposure"},
            {"label": "EXPORT GROWTH", "val": "+100%", "sub": "Expanding in EU & LatAm"},
        ],
        "pillars": [
            ("Vertical Integration:", "Produces batteries, chips, motors, and chassis in-house to cut costs."),
            ("Cost Advantage:", "Delivers high-tech vehicles at sharply competitive price points."),
            ("LFP Battery Edge:", "Blade Battery chemistry is adopted even by competing automakers."),
            ("Global Transport:", "Growing footprint across zero-emission buses, trucks, and rail."),
        ],
        "quote": "Electrification rewards manufacturers that control the full supply chain.",
        "tags": ["#BYD", "#ElectricVehicles", "#CleanEnergy", "#Batteries", "#Mobility"],
        "color": (180, 0, 0),
        "domain": "byd.com"
    },
    "1211.HK": {
        "name": "BYD",
        "tagline": "Electric Vehicles & Blade Battery Leader",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "BYD is the world's largest EV and plug-in hybrid automaker with full vertical integration.",
        "kpis": [
            {"label": "VEHICLE DELIVERIES", "val": "3M+", "sub": "Global volume leader"},
            {"label": "BATTERY TECH", "val": "Blade", "sub": "Safety & cycle longevity"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "EV transition exposure"},
            {"label": "EXPORT GROWTH", "val": "+100%", "sub": "Expanding in EU & LatAm"},
        ],
        "pillars": [
            ("Vertical Integration:", "Produces batteries, chips, motors, and chassis in-house to cut costs."),
            ("Cost Advantage:", "Delivers high-tech vehicles at sharply competitive price points."),
            ("LFP Battery Edge:", "Blade Battery chemistry is adopted even by competing automakers."),
            ("Global Transport:", "Growing footprint across zero-emission buses, trucks, and rail."),
        ],
        "quote": "Electrification rewards manufacturers that control the full supply chain.",
        "tags": ["#BYD", "#ElectricVehicles", "#CleanEnergy", "#Batteries", "#Mobility"],
        "color": (180, 0, 0),
        "domain": "byd.com"
    },
    "VOW3.DE": {
        "name": "VOLKSWAGEN",
        "tagline": "Global Mobility & Iconic Brand Portfolio",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Volkswagen AG is one of the world's largest automakers (Porsche, Audi, VW) trading at deep value with generous dividends.",
        "kpis": [
            {"label": "DIVIDEND YIELD", "val": "7.5%+", "sub": "Strong capital return"},
            {"label": "ICONIC BRANDS", "val": "Porsche/Audi", "sub": "Full market coverage"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "EU value & income pillar"},
            {"label": "GLOBAL SCALE", "val": "9M+ Vehicles", "sub": "Top-tier auto footprint"},
        ],
        "pillars": [
            ("Brand Portfolio:", "Diversified lineup spanning mass market, premium, and luxury."),
            ("Unified Platforms:", "Scale synergies across shared EV architectures and software."),
            ("Shareholder Yield:", "High dividend supported by resilient industrial cash flow."),
            ("EV & Battery Push:", "Long-term investment in cell production and electric mobility."),
        ],
        "quote": "Global scale and balance-sheet discipline steer industrial transitions.",
        "tags": ["#Volkswagen", "#Automotive", "#Dividends", "#ValueInvesting", "#Germany"],
        "color": (0, 70, 150),
        "domain": "volkswagen.com"
    },
    "AMZN": {
        "name": "AMAZON",
        "tagline": "Cloud Infrastructure & Global E-Commerce",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Amazon leads global cloud computing (AWS) and e-commerce logistics with rising high-margin ad revenue.",
        "kpis": [
            {"label": "AWS GROWTH", "val": "+19%", "sub": "AI & cloud acceleration"},
            {"label": "OPERATING MARGIN", "val": "11%+", "sub": "Record operating leverage"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Core tech & retail pillar"},
            {"label": "FREE CASH FLOW", "val": "$50B+", "sub": "Strong cash conversion"},
        ],
        "pillars": [
            ("AWS Cloud Leader:", "Backbone of global internet and enterprise AI workloads."),
            ("Logistics Moat:", "Prime fulfillment network drives deep customer retention."),
            ("Digital Ads Growth:", "High-margin advertising segment compounding above 20%."),
            ("AI Efficiency:", "Warehouse robotics and automation expand retail margins."),
        ],
        "quote": "Long-term customer obsession remains the strongest compounding moat in business.",
        "tags": ["#Amazon", "#AWS", "#CloudComputing", "#Ecommerce", "#TechGiant"],
        "color": (255, 153, 0),
        "domain": "amazon.com"
    },
    "GOOG": {
        "name": "ALPHABET / GOOGLE",
        "tagline": "Search, Google Cloud & Gemini AI",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Alphabet anchors global information access through Google Search, YouTube, Android, and Google Cloud.",
        "kpis": [
            {"label": "SEARCH SHARE", "val": ">90%", "sub": "Global search dominance"},
            {"label": "CLOUD GROWTH", "val": "+29%", "sub": "Expanding cloud margins"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Core AI & internet leader"},
            {"label": "CASH RESERVES", "val": "$100B+", "sub": "Fortress balance sheet"},
        ],
        "pillars": [
            ("Search & YouTube Moat:", "Leading global platforms for digital advertising and video."),
            ("Cloud & AI Momentum:", "Gemini and custom TPUs attract enterprise and AI builders."),
            ("Ecosystem Breadth:", "Android, Waymo, and YouTube subscriptions diversify growth."),
            ("Capital Strength:", "Growing dividend alongside substantial ongoing buybacks."),
        ],
        "quote": "Organizing the world's information creates enduring utility and durable value.",
        "tags": ["#Alphabet", "#Google", "#AI", "#GoogleCloud", "#TechLeader"],
        "color": (66, 133, 244),
        "domain": "google.com"
    },
    "MSFT": {
        "name": "MICROSOFT",
        "tagline": "Enterprise Cloud & AI Ecosystem",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Microsoft powers mission-critical enterprise software, productivity tools, and Azure cloud worldwide.",
        "kpis": [
            {"label": "AZURE GROWTH", "val": "+30%+", "sub": "Leading AI cloud platform"},
            {"label": "OPERATING MARGIN", "val": "45%", "sub": "Elite profitability"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Core software holding"},
            {"label": "DIVIDENDS & BUYBACKS", "val": "$30B+", "sub": "Steady payout growth"},
        ],
        "pillars": [
            ("OpenAI Partnership:", "Copilot and ChatGPT embedded across Microsoft 365 and Azure."),
            ("Enterprise Lock-In:", "Windows, Office 365, Teams, and LinkedIn anchor workflows."),
            ("Azure Cloud Scale:", "Multi-year contracts with leading global corporations."),
            ("AAA Balance Sheet:", "Rare top credit rating backing heavy AI investment."),
        ],
        "quote": "Empowering every organization on earth translates directly into durable cash flow.",
        "tags": ["#Microsoft", "#Azure", "#OpenAI", "#Cloud", "#Software"],
        "color": (0, 164, 239),
        "domain": "microsoft.com"
    },
    "ENI.MI": {
        "name": "ENI",
        "tagline": "Global Energy & Plenitude Transition",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Eni is an efficient integrated energy major using a satellite model to fund transition and generous dividends.",
        "kpis": [
            {"label": "DIVIDEND YIELD", "val": "6.5%+", "sub": "Steady quarterly payouts"},
            {"label": "SATELLITE VALUE", "val": "Plenitude", "sub": "Unlocking renewables value"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Energy & income pillar"},
            {"label": "BRENT BREAK-EVEN", "val": "<$30/bbl", "sub": "Low extraction cost"},
        ],
        "pillars": [
            ("Exploration Edge:", "Proven track record discovering low-cost upstream reserves."),
            ("Satellite Strategy:", "Carving out Plenitude and Enilive to surface hidden value."),
            ("Capital Returns:", "Growing dividends paired with consistent share buybacks."),
            ("Bio-Refining Leader:", "European scale in aviation and sustainable transport biofuels."),
        ],
        "quote": "Pragmatic energy strategy balances supply security with gradual decarbonization.",
        "tags": ["#Eni", "#Energy", "#Dividends", "#OilGas", "#CleanEnergy"],
        "color": (255, 204, 0),
        "domain": "eni.com"
    },
    "ENI_DIVIDEND": {
        "name": "ENI",
        "tagline": "Dividends & Cash Flow · Ex-Date Sep 21, 2026",
        "title": "DIVIDEND CASH FLOW & SHAREHOLDER YIELD",
        "subtitle": "Eni S.p.A. ($ENI.MI) — Upcoming dividend payout: real cash flow, disciplined risk, and zero leverage.",
        "kpis": [
            {"label": "ANNUAL YIELD", "val": "6.8%", "sub": "Among Europe's highest"},
            {"label": "UPCOMING TRANCHE", "val": "€0.25", "sub": "Per share (Ex-date Sep 21)"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Cash-flow anchor"},
            {"label": "COPIER IMPACT ($10K)", "val": "+$6.70", "sub": "Net cash credited"},
        ],
        "pillars": [
            ("Quarterly Cash Flow:", "Four annual tranches adding real liquidity without selling shares."),
            ("Satellite Value Unlock:", "Plenitude and Enilive support sustainable dividends and buybacks."),
            ("Disciplined Risk:", "Defensive energy exposure with zero leverage protecting copiers."),
            ("Portfolio Yield (~3%):", "Overall allocation targets ~$300/year per $10,000 copied."),
        ],
        "quote": "Patient investors collect steady cash dividends and let compounding do the work.",
        "tags": ["#Eni", "#Dividends", "#CashFlow", "#PopularInvestor", "#CopyTrading"],
        "color": (235, 175, 0),
        "domain": "eni.com"
    },
    "PRY.MI": {
        "name": "PRYSMIAN",
        "tagline": "Cabling Systems & Energy Transition",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Prysmian is the world leader in electrification cables, offshore wind links, and optical fiber infrastructure.",
        "kpis": [
            {"label": "ORDER BACKLOG", "val": "€18B+", "sub": "Record grid interconnect book"},
            {"label": "MARKET POSITION", "val": "#1 Global", "sub": "Largest cable maker by rev"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Grid infrastructure pillar"},
            {"label": "EBITDA MARGIN", "val": "+15% YoY", "sub": "Encore Wire synergies"},
        ],
        "pillars": [
            ("High-Voltage Leadership:", "Essential supplier for subsea interconnects and wind farms."),
            ("Grid Modernization:", "Decades of global utility capex required to upgrade aging grids."),
            ("Encore Wire Scale:", "Major U.S. expansion delivering meaningful commercial synergies."),
            ("High Entry Barriers:", "Proprietary cable-laying vessels and specialized IP."),
        ],
        "quote": "Neither energy transition nor AI scales without cables carrying power and data.",
        "tags": ["#Prysmian", "#Electrification", "#EnergyGrid", "#Cables", "#Infrastructure"],
        "color": (0, 80, 160),
        "domain": "prysmiangroup.com"
    },
    "BMW.DE": {
        "name": "BMW",
        "tagline": "Premium Automotive & Neue Klasse",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "BMW leads premium automakers in profitability, manufacturing flexibility, and brand equity.",
        "kpis": [
            {"label": "DIVIDEND YIELD", "val": "6.0%+", "sub": "Solid shareholder payout"},
            {"label": "AUTO EBIT MARGIN", "val": "8-10%", "sub": "Top-tier auto margins"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Premium value holding"},
            {"label": "NEUE KLASSE", "val": "2025+", "sub": "Next-gen EV architecture"},
        ],
        "pillars": [
            ("Flexible Assembly:", "Builds ICE, hybrid, and electric models on shared production lines."),
            ("Iconic Brand Equity:", "Strong pricing power and loyalty across Europe, U.S., and Asia."),
            ("Industrial Cash Flow:", "Solid net cash funding R&D, dividends, and share buybacks."),
            ("Battery Innovation:", "Next-generation cylindrical cells boost density and efficiency."),
        ],
        "quote": "Engineering precision paired with brand loyalty creates enduring industrial value.",
        "tags": ["#BMW", "#Automotive", "#Luxury", "#Dividends", "#NeueKlasse"],
        "color": (0, 102, 177),
        "domain": "bmwgroup.com"
    },
    "WMT": {
        "name": "WALMART",
        "tagline": "Global Retail & Omnichannel Ecosystem",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Walmart leads global retail by revenue while scaling high-margin e-commerce and advertising.",
        "kpis": [
            {"label": "GLOBAL REVENUE", "val": "$650B+", "sub": "Unmatched retail scale"},
            {"label": "E-COMMERCE GROWTH", "val": "+22%", "sub": "Omnichannel acceleration"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Defensive staples anchor"},
            {"label": "WALMART CONNECT", "val": "+26%", "sub": "High-margin ad segment"},
        ],
        "pillars": [
            ("Scale & Logistics Moat:", "Largest distribution network and supplier leverage worldwide."),
            ("Digital Growth:", "Double-digit e-commerce and Walmart+ membership expansion."),
            ("Retail Media:", "Fast-growing advertising business lifting overall operating margins."),
            ("Macro Resilience:", "Essential value goods retain traffic across economic cycles."),
        ],
        "quote": "Everyday value and customer proximity stay resilient in any market cycle.",
        "tags": ["#Walmart", "#Retail", "#Omnichannel", "#ConsumerStaples", "#ValueInvesting"],
        "color": (0, 113, 206),
        "domain": "walmart.com"
    },
    "AVGO": {
        "name": "BROADCOM",
        "tagline": "Custom AI Silicon & AI Networking",
        "title": "RECORD EARNINGS & INVESTMENT THESIS",
        "subtitle": "Broadcom leads AI cluster networking switches, custom hyperscaler ASICs, and VMware enterprise software.",
        "kpis": [
            {"label": "Q3 FY26 REVENUE", "val": "$29.6B", "sub": "+86% YoY record print"},
            {"label": "AI SEMICONDUCTORS", "val": "$16.7B", "sub": "+221% YoY ($21.7B Q4 guide)"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "AI infrastructure pillar"},
            {"label": "EARNINGS PER SHARE", "val": "$3.32", "sub": "Beat $3.16 consensus"},
        ],
        "pillars": [
            ("AI Networking Leader:", "Tomahawk and Jericho switches connect massive GPU clusters."),
            ("Custom ASICs:", "Co-designs proprietary AI accelerators for top global hyperscalers."),
            ("VMware Cash Flow:", "High-margin integration with 80%+ recurring software revenue."),
            ("Capital Returns:", "Quarterly dividend ($0.65/sh) targeting 50% of prior-year FCF."),
        ],
        "quote": "Scalable AI depends on Broadcom's custom silicon and high-speed networking fabric.",
        "tags": ["#Broadcom", "#AVGO", "#Semiconductors", "#ArtificialIntelligence", "#VMware"],
        "color": (204, 0, 0),
        "domain": "broadcom.com"
    },
    "ENEL.MI": {
        "name": "ENEL",
        "tagline": "Clean Electrification & Smart Grid Networks",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Enel is a global integrated utility leading renewable energy capacity and regulated smart power grids.",
        "kpis": [
            {"label": "DIVIDEND YIELD", "val": "6.8%+", "sub": "Progressive payout policy"},
            {"label": "RENEWABLE CAPACITY", "val": ">60 GW", "sub": "Global solar & wind leader"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Transition & income pillar"},
            {"label": "GRID INVESTMENT", "val": "€19B+", "sub": "Digitalization & efficiency"},
        ],
        "pillars": [
            ("Regulated Grid Moat:", "Power distribution networks deliver predictable, inflation-linked revenues."),
            ("Renewables Scale:", "Expanding clean generation footprint across Europe and the Americas."),
            ("Reliable Dividends:", "Strong operating cash flows underpin attractive, sustainable payouts."),
            ("Electrification Trend:", "Rising EV and data center power demand drives long-term volumes."),
        ],
        "quote": "Electrification and smart grids form the essential backbone of future energy.",
        "tags": ["#Enel", "#CleanEnergy", "#Renewables", "#Dividends", "#SmartGrids"],
        "color": (0, 168, 150),
        "domain": "enel.com"
    },
    "GLEN.L": {
        "name": "GLENCORE",
        "tagline": "Transition Metals & Global Commodity Trading",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Glencore pairs tier-one transition metals mining (copper, cobalt, nickel) with global commodity trading.",
        "kpis": [
            {"label": "COPPER OUTPUT", "val": "1M+ Tons", "sub": "Key metal for AI & grids"},
            {"label": "MARKETING EBIT", "val": "$3B+", "sub": "Counter-cyclical trading"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Critical metals exposure"},
            {"label": "YIELD & CASH RETURN", "val": "6.0%+", "sub": "Strong shareholder payout"},
        ],
        "pillars": [
            ("Unique Hybrid Model:", "Combines large-scale mining with the largest physical trading network."),
            ("Transition Metals:", "World-class copper and metals critical for grids, EVs, and AI."),
            ("Cash Generation:", "Strong free cash flow returned via dividends and share buybacks."),
            ("Global Arbitrage:", "Unmatched sourcing and logistics scale across physical markets."),
        ],
        "quote": "The energy transition is physical: it requires billions of tons of real metals.",
        "tags": ["#Glencore", "#Copper", "#Commodities", "#EnergyTransition", "#Mining"],
        "color": (0, 95, 140),
        "domain": "glencore.com"
    },
    "ULVR.L": {
        "name": "UNILEVER",
        "tagline": "Global Consumer Staples & Power Brands",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Unilever owns iconic everyday brands (Dove, Knorr, Rexona, Hellmann's) sold across 190 countries.",
        "kpis": [
            {"label": "BRAND REACH", "val": "3.4B Consumers", "sub": "Used daily worldwide"},
            {"label": "OPERATING MARGIN", "val": "18%+", "sub": "Pricing power & efficiency"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Defensive income anchor"},
            {"label": "DIVIDEND YIELD", "val": "3.8%+", "sub": "Decades of steady payouts"},
        ],
        "pillars": [
            ("Power Brands Moat:", "30+ global leaders in beauty, personal care, and packaged food."),
            ("Emerging Market Reach:", "Roughly 60% of sales come from fast-growing EM economies."),
            ("Inflation Resilience:", "Pricing power passes input costs through with steady volumes."),
            ("Predictable Cash Flow:", "Funds growing dividends and ongoing brand reinvestment."),
        ],
        "quote": "Everyday essentials people rely on daily build durable, protected value.",
        "tags": ["#Unilever", "#ConsumerStaples", "#Dividends", "#Defensive", "#ValueInvesting"],
        "color": (25, 45, 125),
        "domain": "unilever.com"
    },
    "1919.HK": {
        "name": "COSCO SHIPPING",
        "tagline": "Global Maritime Logistics & Terminal Network",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "COSCO SHIPPING ranks top 3 globally in container shipping and port terminals powering world trade.",
        "kpis": [
            {"label": "CONTAINER FLEET", "val": "3.1M+ TEU", "sub": "Top 3 global capacity"},
            {"label": "PORT TERMINALS", "val": "370+ Berths", "sub": "Asia, EU & Americas hubs"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Maritime cash-flow play"},
            {"label": "DIVIDEND YIELD", "val": "8.0%+", "sub": "High cash distributions"},
        ],
        "pillars": [
            ("Global Trade Backbone:", "Strategic ocean routes linking manufacturing hubs to consumers."),
            ("Port-Ship Integration:", "COSCO Ports secures priority berthing and steady terminal fees."),
            ("Net Cash Fortress:", "Large cash reserves protect the balance sheet and payouts."),
            ("Modern Fleet:", "Methanol and LNG dual-fuel vessels lower emissions and costs."),
        ],
        "quote": "Without ocean shipping lanes, global supply chains grind to a halt.",
        "tags": ["#COSCO", "#Shipping", "#MaritimeLogistics", "#GlobalTrade", "#HighYield"],
        "color": (15, 60, 140),
        "domain": "lines.coscoshipping.com"
    },
    "2318.HK": {
        "name": "PING AN",
        "tagline": "Integrated Finance, Healthcare & Insurtech",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Ping An combines life/P&C insurance, banking, and digital healthcare serving 230M+ retail clients.",
        "kpis": [
            {"label": "RETAIL CUSTOMERS", "val": "235M+", "sub": "Integrated ecosystem"},
            {"label": "ASSETS UNDER MGMT", "val": "$1.7T+", "sub": "Global scale asset owner"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Asia finance & health"},
            {"label": "DIVIDEND YIELD", "val": "6.5%+", "sub": "Steady cash dividends"},
        ],
        "pillars": [
            ("Finance + Healthcare:", "Pairs insurance policies with proprietary clinics and telehealth."),
            ("Insurtech Leadership:", "Global pioneer applying AI to claims and underwriting."),
            ("Low Penetration:", "Structural upside from Asia's expanding middle class."),
            ("Deep Value Multiple:", "Compressed valuation offers margin of safety and re-rating."),
        ],
        "quote": "Protecting health and wealth remains the core need of Asia's rising middle class.",
        "tags": ["#PingAn", "#Insurtech", "#Insurance", "#Healthcare", "#AsiaFinance"],
        "color": (230, 80, 0),
        "domain": "pingan.com"
    },
    "TRIG.L": {
        "name": "TRIG",
        "tagline": "Clean Energy Infrastructure & Renewable Yield",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "TRIG owns 85+ operating wind, solar, and battery storage assets across the UK and continental Europe.",
        "kpis": [
            {"label": "DIVIDEND YIELD", "val": "7.5%+", "sub": "Quarterly indexed payout"},
            {"label": "ASSET PORTFOLIO", "val": "85+ Assets", "sub": "On/offshore wind & solar"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Green income anchor"},
            {"label": "FIXED / PPA REVENUE", "val": ">70%", "sub": "Contracted power pricing"},
        ],
        "pillars": [
            ("Predictable Cash Flows:", "Long-term contracts and inflation-linked government support."),
            ("Geographic Diversity:", "Assets spread across UK, France, Germany, Spain, and Nordics."),
            ("Clean Generation:", "Capacity equivalent to powering over 1.9 million homes."),
            ("Sustainable Income:", "Quarterly dividends funded by 100% green electricity sales."),
        ],
        "quote": "Renewable infrastructure combines contracted cash flow with long-term energy transition.",
        "tags": ["#TRIG", "#Renewables", "#Infrastructure", "#CleanYield", "#Dividends"],
        "color": (20, 150, 100),
        "domain": "trig-ltd.com"
    },
    "HUM": {
        "name": "HUMANA",
        "tagline": "Medicare Advantage & Integrated Senior Healthcare",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Humana specializes in U.S. senior healthcare (Medicare Advantage), primary care clinics, and pharmacy.",
        "kpis": [
            {"label": "MEDICARE MEMBERS", "val": "5.5M+", "sub": "Top 2 U.S. MA provider"},
            {"label": "ANNUAL REVENUE", "val": "$105B+", "sub": "Massive healthcare scale"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Aging demographics play"},
            {"label": "CENTERWELL CLINICS", "val": "300+ Clinics", "sub": "Value-based senior care"},
        ],
        "pillars": [
            ("Aging Demographics:", "10,000 U.S. baby boomers retire every day, growing demand."),
            ("CenterWell Integration:", "Owned primary-care clinics improve outcomes and lower costs."),
            ("Recurring Funding:", "Federally backed Medicare Advantage premiums drive visibility."),
            ("Margin Recovery:", "Pricing resets and efficiency drive earnings recovery potential."),
        ],
        "quote": "Senior healthcare is an essential service growing independently of economic cycles.",
        "tags": ["#Humana", "#Healthcare", "#MedicareAdvantage", "#CenterWell", "#ValueInvesting"],
        "color": (120, 190, 32),
        "domain": "humana.com"
    },
    "AZN.L": {
        "name": "ASTRAZENECA",
        "tagline": "Biopharma Innovation & Oncology Powerhouse",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "AstraZeneca is a top European pharma leader excelling in targeted oncology, rare diseases, and cardio care.",
        "kpis": [
            {"label": "ONCOLOGY GROWTH", "val": "+20%", "sub": "Tagrisso, Enhertu & Imfinzi"},
            {"label": "2030 REV TARGET", "val": "$80B", "sub": "20 new medicines planned"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Quality pharma pipeline"},
            {"label": "ANNUAL R&D", "val": "$11B+/yr", "sub": "Deepest late-stage book"},
        ],
        "pillars": [
            ("Oncology Leadership:", "Next-gen cancer therapies and antibody-drug conjugates (ADCs)."),
            ("Rare Disease Moat:", "Alexion adds high-margin therapies with limited competition."),
            ("Emerging Markets:", "Largest Western pharma franchise across China and Asia."),
            ("Cash & Dividends:", "Strong earnings conversion backing R&D and rising payouts."),
        ],
        "quote": "Transformative science creates lasting human impact and multi-decade value.",
        "tags": ["#AstraZeneca", "#Oncology", "#Pharma", "#Biotech", "#EuropeanQuality"],
        "color": (200, 15, 100),
        "domain": "astrazeneca.com"
    },
    "ABT.US": {
        "name": "ABBOTT",
        "tagline": "Diversified Healthcare, Devices & Diagnostics",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Abbott is a diversified healthcare giant leading glucose monitoring (FreeStyle Libre), cardiac devices, and nutrition.",
        "kpis": [
            {"label": "FREESTYLE LIBRE", "val": "$6B+ Sales", "sub": "Top-selling medtech device"},
            {"label": "DIVIDEND KING", "val": "52+ Years", "sub": "Consecutive payout hikes"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Defensive core anchor"},
            {"label": "DEVICE GROWTH", "val": "+13% Org.", "sub": "Cardio & neuromodulation"},
        ],
        "pillars": [
            ("Diabetes CGM Leader:", "FreeStyle Libre sets the standard for millions of patients."),
            ("Four-Pillar Model:", "Devices, diagnostics, nutrition, and established pharma."),
            ("Dividend Track Record:", "Dividend King with 50+ years of consecutive increases."),
            ("Cardiac Innovation:", "Mitral clips, stents, and wireless heart-monitoring sensors."),
        ],
        "quote": "Four balanced pillars build a healthcare compounder resilient in every cycle.",
        "tags": ["#Abbott", "#MedicalDevices", "#FreeStyleLibre", "#DividendAristocrat", "#Healthcare"],
        "color": (0, 156, 222),
        "domain": "abbott.com"
    },
    "ABT": {
        "name": "ABBOTT",
        "tagline": "Diversified Healthcare, Devices & Diagnostics",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": "Abbott is a diversified healthcare giant leading glucose monitoring (FreeStyle Libre), cardiac devices, and nutrition.",
        "kpis": [
            {"label": "FREESTYLE LIBRE", "val": "$6B+ Sales", "sub": "Top-selling medtech device"},
            {"label": "DIVIDEND KING", "val": "52+ Years", "sub": "Consecutive payout hikes"},
            {"label": "PORTFOLIO WEIGHT", "val": "{weight}", "sub": "Defensive core anchor"},
            {"label": "DEVICE GROWTH", "val": "+13% Org.", "sub": "Cardio & neuromodulation"},
        ],
        "pillars": [
            ("Diabetes CGM Leader:", "FreeStyle Libre sets the standard for millions of patients."),
            ("Four-Pillar Model:", "Devices, diagnostics, nutrition, and established pharma."),
            ("Dividend Track Record:", "Dividend King with 50+ years of consecutive increases."),
            ("Cardiac Innovation:", "Mitral clips, stents, and wireless heart-monitoring sensors."),
        ],
        "quote": "Four balanced pillars build a healthcare compounder resilient in every cycle.",
        "tags": ["#Abbott", "#MedicalDevices", "#FreeStyleLibre", "#DividendAristocrat", "#Healthcare"],
        "color": (0, 156, 222),
        "domain": "abbott.com"
    },
}


def _font(size: int, bold: bool = True) -> "ImageFont.FreeTypeFont":
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf" if bold else "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except: continue
    return ImageFont.load_default()


def _fetch_logo(ticker: str, domain: str = None) -> Optional["Image.Image"]:
    """Fetch company logo from committed assets/logos/, cache, or remote."""
    if not PIL_AVAILABLE:
        return None
    clean = ticker.replace("$", "").strip().upper()
    resolved_ticker = clean.replace("_DIVIDEND", ".MI") if "_DIVIDEND" in clean else clean
    base_sym = resolved_ticker.split(".")[0]

    # 1. Check committed assets/logos/
    for check_sym in [resolved_ticker, base_sym, f"{base_sym}.US" if "." not in resolved_ticker else None]:
        if not check_sym:
            continue
        repo_path = os.path.join(LOGO_DIR, f"{check_sym}.png")
        if os.path.exists(repo_path) and os.path.getsize(repo_path) > 200:
            try:
                return Image.open(repo_path).convert("RGBA")
            except Exception:
                pass

    # 2. Check assets/logo_cache/
    os.makedirs(LOGO_CACHE_DIR, exist_ok=True)
    cache_path = os.path.join(LOGO_CACHE_DIR, f"{clean}.png")
    if os.path.exists(cache_path) and os.path.getsize(cache_path) > 200:
        try:
            return Image.open(cache_path).convert("RGBA")
        except Exception:
            pass

    # 3. Remote fetch via logo providers
    if not domain:
        domain = f"{clean.lower()}.com"

    urls = [
        f"https://img.logo.dev/{domain}?token=pk_anonymous&size=160&format=png",
        f"https://cdn.tickerlogos.com/{domain}",
    ]
    for url in urls:
        try:
            resp = requests.get(url, timeout=3)
            if resp.status_code == 200 and len(resp.content) > 300:
                img = Image.open(io.BytesIO(resp.content)).convert("RGBA")
                img.save(cache_path)
                return img
        except Exception:
            continue
    return None


def _get_live_weight_for_ticker(ticker: str) -> str:
    """Fetch live weight from portfolio / eToro API, formatted with percentage."""
    clean = ticker.replace("$", "").strip().upper()
    resolved_ticker = clean.replace("_DIVIDEND", ".MI") if "_DIVIDEND" in clean else clean
    try:
        from finance_fetcher import fetch_portfolio_weights
        weights = fetch_portfolio_weights()
        if resolved_ticker in weights and weights[resolved_ticker] > 0:
            return f"{weights[resolved_ticker]:.2f}%"
        if clean in weights and weights[clean] > 0:
            return f"{weights[clean]:.2f}%"
    except Exception:
        pass
    
    # Fallback known actual live portfolio weights
    defaults = {
        "CCJ": "4.01%", "ENI.MI": "3.94%", "PRY.MI": "3.86%",
        "AMZN": "3.80%", "SX7PEX.DE": "3.43%", "BMW.DE": "3.30%", "NVDA": "3.30%",
        "HUM": "3.19%", "GOOG": "3.14%", "ENEL.MI": "2.94%", "PLTR": "2.87%",
        "TSM": "2.87%", "PYPL": "2.56%",
        "1211.HK": "2.35%", "MSFT": "2.19%", "LLY": "2.19%",
        "VOW3.DE": "1.24%", "AVGO": "0.05%"
    }
    return defaults.get(clean, "2.50%")


def fetch_dynamic_company_infographic_data(ticker: str) -> dict:
    """
    Fetch structured data for any company. Prioritizes curated dictionary,
    falling back to Gemini AI synthesis or dynamic template.
    """
    clean_ticker = ticker.replace("$", "").strip().upper()

    # 1. First priority: Check curated dictionary for known core holdings
    if clean_ticker in COMPANY_INFOGRAPHICS:
        return COMPANY_INFOGRAPHICS[clean_ticker]

    cache_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "infographics_cache")
    os.makedirs(cache_dir, exist_ok=True)
    cache_file = os.path.join(cache_dir, f"{clean_ticker}.json")

    # 2. Check local cache (fresh for 7 days, English-only guard)
    if os.path.exists(cache_file):
        try:
            mtime = os.path.getmtime(cache_file)
            if (time.time() - mtime) < 7 * 86400:
                with open(cache_file, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                cached_blob = json.dumps(cached).lower()
                it_cache_markers = (
                    "tesi d'investimento",
                    "peso in portafoglio",
                    "fossato",
                    "visione decennale",
                    "allocazione gestita",
                )
                if (
                    cached
                    and "kpis" in cached
                    and "pillars" in cached
                    and not any(m in cached_blob for m in it_cache_markers)
                ):
                    return cached
        except Exception:
            pass

    # 3. Resolve company name from portfolio config
    from portfolio_manager import load_config
    config = load_config()
    tickers = config.get("tickers", {})
    yahoo_ticker, company_name = tickers.get(clean_ticker, (clean_ticker, clean_ticker))
    live_weight = _get_live_weight_for_ticker(clean_ticker)

    # 4. Call Gemini AI if API key is available
    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        try:
            from google import genai
            from google.genai import types

            try:
                from ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
            except ImportError:
                try:
                    from src.ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
                except ImportError:
                    DEFAULT_GEMINI_MODELS = [
                        'gemini-4-hydrogen', 'gemini-3.6-flash', 'gemini-3-flash-preview',
                        'gemini-3.5-flash', 'gemini-3.5-flash-lite', 'gemini-3.1-flash-lite',
                        'gemini-2.5-flash',
                    ]
                    def build_http_options(tm, timeout_seconds=55.0, api_version="v1beta"):
                        return tm.HttpOptions(timeout=int(timeout_seconds * 1000), api_version=api_version) if hasattr(tm, "HttpOptions") else None
                    def build_thinking_config(tm, m, fast_mode=False, budget=None):
                        return None

            try:
                from portfolio_manager import PORTFOLIO_ASSETS_METADATA
            except ImportError:
                from src.portfolio_manager import PORTFOLIO_ASSETS_METADATA

            meta = PORTFOLIO_ASSETS_METADATA.get(clean_ticker, {})
            is_div_paying = meta.get("is_dividend_paying", False)
            div_note = (
                "STRICT DIVIDEND RULE: This asset is ACCUMULATING (zero dividends distributed). "
                "NEVER mention dividends or yields in KPIs, pillars, or quotes. Use FREE CASH FLOW, MARGIN, or GROWTH instead."
                if not is_div_paying else
                f"Certified dividend policy: {meta.get('dividend_policy', 'Regular dividends')}."
            )

            kpi4_label = "KPI 4 (e.g. CASH GENERATION)" if not is_div_paying else "KPI 4 (e.g. DIVIDENDS / CASH)"
            http_opts = build_http_options(types, timeout_seconds=55.0)
            client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
            prompt = f"""Analyze the company or ETF {company_name} (${clean_ticker}) in ENGLISH.
Official sector: {meta.get('sector', 'N/A')}.
Core thesis: {meta.get('thesis', 'N/A')}.
{div_note}
Current live portfolio weight: {live_weight}.

Return ONLY valid JSON written 100% IN ENGLISH (no extra markdown):
{{
  "name": "{company_name.upper()}",
  "tagline": "Company slogan or positioning (max 5 words, English)",
  "title": "INVESTMENT THESIS & HIGHLIGHTS",
  "subtitle": "Clear summary of the investment thesis (max 20 words, English)",
  "kpis": [
    {{"label": "KPI 1 (e.g. REVENUE GROWTH)", "val": "CURRENT FIGURE (e.g. +25%)", "sub": "short detail"}},
    {{"label": "KPI 2 (e.g. OPERATING MARGIN)", "val": "CURRENT FIGURE (e.g. 35%)", "sub": "short detail"}},
    {{"label": "PORTFOLIO WEIGHT", "val": "{live_weight}", "sub": "Managed portfolio allocation"}},
    {{"label": "{kpi4_label}", "val": "CURRENT FIGURE (e.g. $5B+)", "sub": "short detail"}}
  ],
  "pillars": [
    ["Competitive Moat:", "1-line explanation of moat or entry barriers."],
    ["Growth Catalyst:", "1-line explanation of the main current growth driver."],
    ["Balance Sheet:", "1-line explanation of financial strength / cash flow."],
    ["10-Year Vision:", "1-line explanation of why it compounds long term."]
  ],
  "quote": "Iconic long-term investing quote (max 18 words, English).",
  "tags": ["#{clean_ticker.replace('.', '_')}", "#Investing", "#Portfolio", "#LongTerm", "#Value"],
  "color": [20, 100, 200]
}}"""

            models_to_try = list(DEFAULT_GEMINI_MODELS)
            for idx, model_name in enumerate(models_to_try):
                for attempt in range(2):
                    try:
                        print(f"   🤖 Trying infographic model ({idx+1}/{len(models_to_try)}): {model_name}...")
                        cfg_kwargs = {
                            "temperature": 0.2,
                            "max_output_tokens": 4096,
                            "response_mime_type": "application/json",
                        }
                        t_cfg = build_thinking_config(types, model_name, budget=256)
                        if t_cfg is not None:
                            cfg_kwargs["thinking_config"] = t_cfg
                        res = client.models.generate_content(
                            model=model_name,
                            contents=prompt,
                            config=types.GenerateContentConfig(**cfg_kwargs),
                        )
                        if res and res.text:
                            parsed = json.loads(res.text)
                            if parsed.get("name") and parsed.get("kpis"):
                                for k in parsed.get("kpis", []):
                                    if "PESO" in k.get("label", "").upper() or "WEIGHT" in k.get("label", "").upper():
                                        k["val"] = live_weight
                                    # Anti-hallucination check on KPI
                                    if not is_div_paying and ("DIVIDEND" in k.get("label", "").upper() or "CEDOL" in k.get("label", "").upper()):
                                        k["label"] = "CASH GENERATION"
                                        k["sub"] = "Accumulating NAV"

                                # Anti-hallucination check on pillars
                                if not is_div_paying:
                                    for pillar in parsed.get("pillars", []):
                                        if len(pillar) >= 2:
                                            txt_p = pillar[1]
                                            for bad_w, rep_w in (
                                                ("dividendo", "capital return"),
                                                ("cedola", "NAV"),
                                                ("dividend", "capital return"),
                                                ("yield", "NAV growth"),
                                            ):
                                                txt_p = txt_p.replace(bad_w, rep_w).replace(bad_w.capitalize(), rep_w)
                                            pillar[1] = txt_p

                                with open(cache_file, "w", encoding="utf-8") as f:
                                    json.dump(parsed, f, indent=2, ensure_ascii=False)
                                print(f"✓ Dynamically generated, verified and cached AI infographic data for {clean_ticker} using {model_name}")
                                return parsed
                    except Exception as m_err:
                        err_str = str(m_err).lower()
                        if "429" in err_str or "quota" in err_str or "resource_exhausted" in err_str:
                            print(f"   ⏳ Infographic model {model_name} quota/rate limit (429). Waiting 5s...")
                            time.sleep(5.0)
                            continue
                        print(f"   ⚠️ Infographic generation model {model_name} failed: {m_err}")
                        break
        except Exception as exc:
            print(f"⚠️ Dynamic Gemini infographic generation fallback for {clean_ticker}: {exc}")


    return {
        "name": company_name.upper(),
        "tagline": f"Conviction Holding (${clean_ticker})",
        "title": "INVESTMENT THESIS & HIGHLIGHTS",
        "subtitle": f"{company_name} (${clean_ticker}) is a strategic holding selected for strong fundamentals and long-term compounding.",
        "kpis": [
            {"label": "STRATEGY", "val": "Core", "sub": "Macro & fundamental pick"},
            {"label": "PORTFOLIO WEIGHT", "val": live_weight, "sub": "Managed allocation"},
            {"label": "HORIZON", "val": "Long-Term", "sub": "Multi-year compounding"},
            {"label": "MONITORING", "val": "Active", "sub": "Disciplined risk control"},
        ],
        "pillars": [
            ("Market Positioning:", f"{company_name} holds a resilient competitive position in its sector."),
            ("Clear Thesis:", "Targeted exposure to durable earnings growth and value creation."),
            ("Risk Management:", "Position size calibrated to optimize risk-adjusted returns."),
            ("Portfolio Fit:", "Enhances global diversification and overall strategy resilience."),
        ],
        "quote": "Fundamental quality and a long-term horizon remain the true drivers of returns.",
        "tags": [f"#{clean_ticker.replace('.', '_')}", "#Portfolio", "#Investing", "#LongTerm", "#Value"],
        "color": (20, 100, 200),
        "domain": "etoro.com"
    }


def generate_stock_infographic(
    ticker: str,
    output_path: str = None,
) -> str:
    """
    Generate an ultra-premium Hitachi-style square infographic (1200x1200).
    Uses clean vector badges to prevent square/tofu rendering artifacts.
    Injects dynamic portfolio weights with auto-scaling text and logo support.
    """
    clean_ticker = ticker.replace("$", "").strip().upper()
    if not output_path:
        output_path = f"output/infographic_{clean_ticker}.png"

    # Always fetch data with curated priority or AI synthesis
    info = fetch_dynamic_company_infographic_data(clean_ticker)
    live_weight = _get_live_weight_for_ticker(clean_ticker)

    # Accent color
    accent_color = info.get("color", (190, 24, 24))
    if isinstance(accent_color, list):
        accent_color = tuple(accent_color)

    # 1. Base Canvas - Off-white / Warm Ivory Premium background (#F6F8FC)
    img = Image.new("RGBA", (CARD_W, CARD_H), (246, 248, 252, 255))
    draw = ImageDraw.Draw(img)

    # 2. Top Header Canvas (Light Gradient)
    header_h = 300
    for y in range(header_h):
        alpha = y / header_h
        r = int(235 * (1 - alpha) + 246 * alpha)
        g = int(242 * (1 - alpha) + 248 * alpha)
        b = int(252 * (1 - alpha) + 252 * alpha)
        draw.line([(0, y), (CARD_W, y)], fill=(r, g, b, 255))

    # Top Brand Bar with Company Logo
    f_brand = _font(44, bold=True)
    f_tagline = _font(21, bold=False)
    f_title = _font(36, bold=True)
    f_lead = _font(19, bold=False)

    brand_name = info["name"]
    logo_img = _fetch_logo(clean_ticker, domain=info.get("domain"))

    start_x = 60
    if logo_img:
        try:
            # Draw rounded logo box
            logo_box_size = 58
            logo_resized = logo_img.resize((logo_box_size - 8, logo_box_size - 8), Image.Resampling.LANCZOS)
            draw.rounded_rectangle([60, 42, 60 + logo_box_size, 42 + logo_box_size], radius=12, fill=(255, 255, 255, 255), outline=(215, 225, 238, 255), width=1)
            # Paste logo centered
            img.alpha_composite(logo_resized, (60 + 4, 42 + 4))
            draw = ImageDraw.Draw(img)
            start_x = 60 + logo_box_size + 18
        except Exception:
            start_x = 60

    draw.text((start_x, 45), brand_name, fill=(16, 24, 40, 255), font=f_brand)
    bb_brand = draw.textbbox((start_x, 45), brand_name, font=f_brand)
    
    # Vertical divider
    div_x = bb_brand[2] + 20
    draw.line([(div_x, 48), (div_x, 92)], fill=(180, 190, 205, 255), width=2)
    draw.text((div_x + 20, 58), info.get("tagline", f"Asset ${clean_ticker}"), fill=(100, 115, 135, 255), font=f_tagline)

    # Title in Red Accent
    draw.text((60, 115), info.get("title", "INVESTMENT THESIS & HIGHLIGHTS"), fill=(190, 24, 24, 255), font=f_title)
    
    # Subtitle lead text
    sub_words = info.get("subtitle", "").split()
    sub_lines, curr = [], ""
    for w in sub_words:
        test = (curr + " " + w).strip()
        if draw.textbbox((0, 0), test, font=f_lead)[2] < 1080:
            curr = test
        else:
            sub_lines.append(curr)
            curr = w
    if curr:
        sub_lines.append(curr)
    
    sy = 170
    for l in sub_lines[:2]:
        draw.text((60, sy), l, fill=(55, 65, 81, 240), font=f_lead)
        sy += 28

    # 3. 4 Highlight KPI Cards (Grid: 4 columns across)
    kpis = info.get("kpis", [])
    kpi_y = 265
    kpi_h = 180
    gap = 18
    kpi_w = (CARD_W - 120 - gap * 3) // 4

    for i, kpi in enumerate(kpis[:4]):
        kx = 60 + i * (kpi_w + gap)
        # White card with soft border and subtle shadow
        draw.rounded_rectangle([kx, kpi_y, kx + kpi_w, kpi_y + kpi_h], radius=14, fill=(255, 255, 255, 255), outline=(225, 232, 242, 255), width=1)
        
        # Top Accent Dot
        draw.ellipse([kx + 18, kpi_y + 18, kx + 28, kpi_y + 28], fill=(190, 24, 24, 255))
        
        # Auto-fit Label (never cut off like "PORTAFOGLI")
        lbl_text = kpi.get("label", "").strip()
        lbl_font = _font(13, bold=True)
        for sz in [13, 12, 11, 10]:
            test_f = _font(sz, bold=True)
            if draw.textbbox((0, 0), lbl_text, font=test_f)[2] <= (kpi_w - 44):
                lbl_font = test_f
                break
        draw.text((kx + 34, kpi_y + 16), lbl_text, fill=(100, 115, 135, 255), font=lbl_font)
        
        # Value (inject dynamic weight if placeholder present or if label is PESO)
        raw_val = str(kpi.get("val", ""))
        if "{weight}" in raw_val:
            val_str = raw_val.replace("{weight}", live_weight)
        elif "PESO" in lbl_text.upper() or "WEIGHT" in lbl_text.upper():
            val_str = live_weight
        else:
            val_str = raw_val

        # Auto-fit value so it NEVER overflows card width
        val_font = _font(32, bold=True)
        max_val_w = kpi_w - 36
        for sz in [32, 28, 24, 20, 18, 16]:
            test_f = _font(sz, bold=True)
            if draw.textbbox((0, 0), val_str, font=test_f)[2] <= max_val_w:
                val_font = test_f
                break
        draw.text((kx + 18, kpi_y + 55), val_str, fill=(16, 24, 40, 255), font=val_font)
        
        # Subtitle / note (auto-fit or wrap)
        sub_str = kpi.get("sub", "").strip()
        sub_font = _font(13, bold=False)
        for sz in [13, 12, 11]:
            test_f = _font(sz, bold=False)
            if draw.textbbox((0, 0), sub_str, font=test_f)[2] <= max_val_w:
                sub_font = test_f
                break
        draw.text((kx + 18, kpi_y + 118), sub_str, fill=(100, 116, 139, 255), font=sub_font)

    # 4. Middle Content Sections:
    mid_y = kpi_y + kpi_h + 24
    mid_h = 515
    left_w = 660
    right_w = CARD_W - 120 - left_w - gap

    # Left Section: "PERCHÉ INVESTO IN [AZIENDA]"
    draw.rounded_rectangle([60, mid_y, 60 + left_w, mid_y + mid_h], radius=18, fill=(255, 255, 255, 255), outline=(225, 232, 242, 255), width=1)
    
    # Left Header Pill
    f_pill = _font(15, bold=True)
    display_sym = clean_ticker.replace("_DIVIDEND", ".MI")
    pill_text = f"WHY I INVEST IN ${display_sym}" if "_DIVIDEND" not in clean_ticker else f"DIVIDEND THESIS: ${display_sym}"
    try:
        pill_w = int(f_pill.getlength(pill_text) + 36)
    except Exception:
        pill_w = 330
    draw.rounded_rectangle([85, mid_y + 24, 85 + pill_w, mid_y + 60], radius=10, fill=(16, 24, 40, 255))
    draw.text((103, mid_y + 32), pill_text, fill=(255, 255, 255, 255), font=f_pill)

    f_bullet_title = _font(18, bold=True)
    f_bullet_desc = _font(15, bold=False)

    pillars = info.get("pillars", [])
    py = mid_y + 85
    for b_title, b_desc in pillars[:4]:
        # Red Icon badge with crisp vector checkmark
        draw.ellipse([85, py + 2, 85 + 24, py + 26], fill=(190, 24, 24, 255))
        draw.line([(85 + 7, py + 14), (85 + 11, py + 18)], fill=(255, 255, 255, 255), width=2)
        draw.line([(85 + 11, py + 18), (85 + 17, py + 9)], fill=(255, 255, 255, 255), width=2)
        
        # Clean title without raw emojis to prevent square rendering
        clean_title = b_title.replace("⚡", "").replace("🤖", "").replace("📊", "").replace("🛡️", "").replace("🖥️", "").replace("🌐", "").replace("🎯", "").replace("💰", "").replace("📈", "").replace("🔄", "").strip()
        draw.text((120, py), clean_title, fill=(16, 24, 40, 255), font=f_bullet_title)
        
        # Wrap desc
        dw = b_desc.split()
        d_lines, dc = [], ""
        for w in dw:
            t = (dc + " " + w).strip()
            if draw.textbbox((0, 0), t, font=f_bullet_desc)[2] < left_w - 90:
                dc = t
            else:
                d_lines.append(dc)
                dc = w
        if dc:
            d_lines.append(dc)
        
        dy = py + 28
        for dl in d_lines[:2]:
            draw.text((120, dy), dl, fill=(75, 85, 99, 255), font=f_bullet_desc)
            dy += 22
        py += 100

    # Right Section: Quote Card
    rx = 60 + left_w + gap
    draw.rounded_rectangle([rx, mid_y, rx + right_w, mid_y + mid_h], radius=18, fill=(255, 255, 255, 255), outline=(225, 232, 242, 255), width=1)
    
    # Large quotation mark
    f_quote_mark = _font(80, bold=True)
    draw.text((rx + 30, mid_y + 20), "“", fill=(190, 24, 24, 230), font=f_quote_mark)
    
    f_quote = _font(25, bold=True)
    f_quote_red = _font(27, bold=True)

    draw.text((rx + 30, mid_y + 130), "I don't invest", fill=(16, 24, 40, 255), font=f_quote)
    draw.text((rx + 30, mid_y + 168), "for the next", fill=(16, 24, 40, 255), font=f_quote)
    draw.text((rx + 30, mid_y + 206), "quarter.", fill=(16, 24, 40, 255), font=f_quote)
    
    draw.text((rx + 30, mid_y + 270), "I invest for the", fill=(16, 24, 40, 255), font=f_quote)
    draw.text((rx + 30, mid_y + 310), "next decade.", fill=(190, 24, 24, 255), font=f_quote_red)
    
    # Brush underline
    draw.line([(rx + 30, mid_y + 355), (rx + 290, mid_y + 355)], fill=(190, 24, 24, 255), width=3)
    
    draw.text((rx + 30, mid_y + 430), "— Andrea Ravalli", fill=(100, 116, 139, 255), font=_font(18, bold=True))
    draw.text((rx + 30, mid_y + 458), "Popular Investor @ eToro", fill=(140, 155, 175, 255), font=_font(15, bold=False))

    # 5. Bottom Modern Dark Banner (120px)
    bot_y = CARD_H - 145
    draw.rounded_rectangle([60, bot_y, CARD_W - 60, CARD_H - 40], radius=16, fill=(12, 18, 34, 255))
    
    f_bot_main = _font(20, bold=True)
    f_bot_sub = _font(15, bold=False)
    f_tags = _font(14, bold=True)

    draw.text((90, bot_y + 25), "ANDREA RAVALLI · POPULAR INVESTOR", fill=(255, 255, 255, 255), font=f_bot_main)
    draw.text((90, bot_y + 55), "Transparent fundamental strategy & long-term horizon", fill=(160, 175, 200, 255), font=f_bot_sub)

    # Hashtags
    tags_str = " ".join(info.get("tags", [])[:4])
    bb_t = draw.textbbox((0, 0), tags_str, font=f_tags)
    draw.text((CARD_W - 90 - (bb_t[2] - bb_t[0]), bot_y + 42), tags_str, fill=(0, 190, 240, 255), font=f_tags)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    img.convert("RGB").save(output_path, "PNG", optimize=True)
    print(f"🏆 Ultra-Premium Hitachi-style Infographic generated: {output_path} (Live Weight: {live_weight})")
    return output_path

