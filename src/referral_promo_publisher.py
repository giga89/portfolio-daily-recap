#!/usr/bin/env python3
"""
Dynamic Referral Promo Publisher (Pulsar Money & Nomadz -> X & Bluesky)
=======================================================================
Publishes alternating evergreen referral threads with 1280x720 visual cards
to X (Twitter) and Bluesky every 3 days, timed around upcoming holidays,
travel windows, and spending seasons.

Strict evergreen policy:
- NO hardcoded volatile merchant lists
- NO fragile cashback percentage tiers or dollar/points caps
- NO temporary promotional countdowns
- Only always-true product benefits + transparent referral link disclosures
"""

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(SRC_DIR)
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import ai_model_cascade
import bluesky_sender
import referral_promo_card
import schedule_guard
import twitter_sender
from market_calendar import get_easter_date

try:
    import gist_storage
    GIST_AVAILABLE = True
except ImportError:
    gist_storage = None
    GIST_AVAILABLE = False

try:
    from google import genai
    from google.genai import types as genai_types
    GENAI_AVAILABLE = True
except ImportError:
    genai = None
    genai_types = None
    GENAI_AVAILABLE = False

HUB_REFERRALS_URL = "https://giga89.github.io/portfolio-daily-recap/#referrals"
LOCAL_STATE_PATH = os.path.join(BASE_DIR, "data", "referral_promo_state.json")
COOLDOWN_DAYS = 3
GIST_STATE_KEY = "referral_promo_state"
X_MAX_WEIGHTED_CHARS = 275
BSKY_MAX_CHARS = 300

PARTNERS: Dict[str, Dict[str, Any]] = {
    "pulsar": {
        "id": "pulsar",
        "name": "Pulsar Money",
        "url": "https://pulsar.money/i/EDMSX",
        "code": "EDMSX",
        "max_cashtags": 0,
        "allowed_cashtags": (),
        "image_alt": "Pulsar Money — Web3 multi-currency card with USDC cashback (Invite code EDMSX)",
        "reply_text": (
            "Try Pulsar Money with invite code EDMSX:\n"
            "https://pulsar.money/i/EDMSX\n\n"
            "More community perks on my Hub:\n"
            f"{HUB_REFERRALS_URL}\n\n"
            "(Referral link · Check app for current rates & terms)"
        ),
    },
    "nomadz": {
        "id": "nomadz",
        "name": "Nomadz",
        "url": "https://nomadz.xyz/sign-up?referralCode=y453MHFA",
        "code": "y453MHFA",
        "max_cashtags": 1,
        "allowed_cashtags": ("SOL",),
        "image_alt": "Nomadz — Curated hotels, villas & coliving hubs worldwide with extra $SOL discount (Code y453MHFA)",
        "reply_text": (
            "Unlock free signup & member stays with code y453MHFA:\n"
            "https://nomadz.xyz/sign-up?referralCode=y453MHFA\n\n"
            "More community perks on my Hub:\n"
            f"{HUB_REFERRALS_URL}\n\n"
            "(Referral link · Terms apply)"
        ),
    },
}

BANNED_VOLATILE_MERCHANTS = (
    "lidl",
    "aldi",
    "glovo",
    "grok",
    "tradingview",
    "oura",
    "whoop",
    "hbo",
    "chatgpt",
    "claude",
    "netflix",
    "uber",
    "bolt",
    "youtube",
)


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def get_seasonal_occasions_for_year(year: int) -> List[Dict[str, Any]]:
    """Return seasonal occasions for both partners anchored to calendar & movable holidays."""
    easter = get_easter_date(year)
    thanksgiving = _nth_weekday_of_month(year, 11, 3, 4)  # 4th Thursday of November
    black_friday = thanksgiving + timedelta(days=1)
    cyber_monday = thanksgiving + timedelta(days=4)

    return [
        # ── Pulsar Money (spending, FX, gifts, subscriptions) ─────────────
        {
            "id": f"pulsar_new_year",
            "partner": "pulsar",
            "event_date": date(year, 1, 1),
            "start": date(year - 1, 12, 26),
            "end": date(year, 1, 5),
            "badge": "NEW YEAR'S SEASON",
            "headline": "MAKE YOUR NEW YEAR SPENDING PAY BACK",
            "kpi_value": "New Year",
            "kpi_caption": f"Subscriptions, dining & {year} plans",
            "context": f"New Year's Eve celebrations, fresh {year} budgets, and recurring digital subscriptions",
            "fallback_hook": (
                f"New Year's plans & {year} subscriptions adding up?\n\n"
                "Make everyday card spending pay back in USDC with Pulsar Money: "
                "tiered plans, Boosted Cashback on select brands, and 0% FX fees in EUR & USD.\n\n"
                "#Cashback #USDC #Fintech"
            ),
        },
        {
            "id": "pulsar_winter_sales",
            "partner": "pulsar",
            "event_date": date(year, 1, 15),
            "start": date(year, 1, 6),
            "end": date(year, 1, 25),
            "badge": "WINTER SALES",
            "headline": "GET MORE BACK FROM WINTER SALES",
            "kpi_value": "Winter Deals",
            "kpi_caption": "Everyday spend & seasonal shopping",
            "context": "January winter sales and post-holiday everyday purchases",
            "fallback_hook": (
                "Shopping the winter sales this month?\n\n"
                "With Pulsar Money, everyday card spend earns Pulsar Points redeemable in USDC, "
                "plus 0% FX fees on same-currency EUR & USD payments.\n\n"
                "#Cashback #USDC #PersonalFinance"
            ),
        },
        {
            "id": "pulsar_valentines",
            "partner": "pulsar",
            "event_date": date(year, 2, 14),
            "start": date(year, 2, 2),
            "end": date(year, 2, 14),
            "badge": "VALENTINE'S SEASON",
            "headline": "TURN DINING & GIFTS INTO USDC",
            "kpi_value": "Dining & Gifts",
            "kpi_caption": "Dinners, weekend plans & gifts",
            "context": "Valentine's Day dinners, thoughtful gifts, and weekend outings",
            "fallback_hook": (
                "Dinner reservations, gifts, or a weekend away for Valentine's?\n\n"
                "Put everyday card spending to work with Pulsar Money: earn cashback in USDC "
                "and enjoy 0% FX fees on EUR & USD spend.\n\n"
                "#Cashback #USDC #Fintech"
            ),
        },
        {
            "id": "pulsar_easter_spend",
            "partner": "pulsar",
            "event_date": easter,
            "start": easter - timedelta(days=14),
            "end": easter + timedelta(days=1),
            "badge": "EASTER & SPRING",
            "headline": "MAKE SPRING SPENDING PAY BACK",
            "kpi_value": "Spring Spend",
            "kpi_caption": "Holiday meals, trips & family plans",
            "context": "Easter holidays, family dinners, and spring weekend expenses",
            "fallback_hook": (
                "Easter dinners & spring weekend expenses coming up?\n\n"
                "Pulsar Money turns everyday card spending into USDC rewards, "
                "with Boosted Cashback on select brands and 0% FX in EUR & USD.\n\n"
                "#Cashback #USDC #Web3"
            ),
        },
        {
            "id": "pulsar_spring_fx",
            "partner": "pulsar",
            "event_date": date(year, 5, 1),
            "start": date(year, 4, 20),
            "end": date(year, 5, 5),
            "badge": "SPRING TRAVEL FX",
            "headline": "SPEND IN EUR & USD WITH 0% FX",
            "kpi_value": "Travel FX",
            "kpi_caption": "Same-currency spending abroad",
            "context": "Spring bank holidays and European or US city trips",
            "fallback_hook": (
                "Heading abroad for a spring long weekend?\n\n"
                "Pulsar Money pairs multi-currency EUR & USD accounts with 0% FX fees on same-currency "
                "spend and card cashback paid in USDC.\n\n"
                "#Travel #USDC #Fintech"
            ),
        },
        {
            "id": "pulsar_midyear_deals",
            "partner": "pulsar",
            "event_date": date(year, 7, 12),
            "start": date(year, 7, 1),
            "end": date(year, 7, 20),
            "badge": "SUMMER DEALS",
            "headline": "TURN SUMMER DEALS INTO USDC",
            "kpi_value": "Summer Deals",
            "kpi_caption": "Shopping, travel & everyday bills",
            "context": "Mid-year summer sales and holiday preparation shopping",
            "fallback_hook": (
                "Picking up summer essentials or booking seasonal deals?\n\n"
                "Earn Pulsar Points in USDC on everyday card spend, plus Boosted Cashback "
                "on select everyday & digital brands.\n\n"
                "#Cashback #USDC #Fintech"
            ),
        },
        {
            "id": "pulsar_summer_fx",
            "partner": "pulsar",
            "event_date": date(year, 8, 10),
            "start": date(year, 7, 21),
            "end": date(year, 8, 20),
            "badge": "SUMMER TRAVEL FX",
            "headline": "ZERO FX MARKUP ON SUMMER TRIPS",
            "kpi_value": "Holiday FX",
            "kpi_caption": "Seamless EUR & USD card spend",
            "context": "Peak summer vacation spending across Europe and North America",
            "fallback_hook": (
                "Traveling this summer across Europe or the US?\n\n"
                "Keep card spending simple with Pulsar Money: multi-currency EUR & USD accounts, "
                "0% same-currency FX fees, and cashback in USDC.\n\n"
                "#Travel #USDC #Cashback"
            ),
        },
        {
            "id": "pulsar_back_to_work",
            "partner": "pulsar",
            "event_date": date(year, 9, 5),
            "start": date(year, 8, 25),
            "end": date(year, 9, 15),
            "badge": "BACK TO WORK",
            "headline": "EARN USDC ON MONTHLY ROUTINES",
            "kpi_value": "Monthly Bills",
            "kpi_caption": "Work tools, subscriptions & daily life",
            "context": "September back-to-work routines and renewing monthly subscriptions",
            "fallback_hook": (
                "Back-to-work season is a great time to audit monthly spending.\n\n"
                "With Pulsar Money, recurring bills and everyday card spend earn rewards in USDC, "
                "with Boosted Cashback on select brands.\n\n"
                "#Fintech #USDC #Cashback"
            ),
        },
        {
            "id": "pulsar_black_friday",
            "partner": "pulsar",
            "event_date": black_friday,
            "start": black_friday - timedelta(days=14),
            "end": cyber_monday + timedelta(days=1),
            "badge": "BLACK FRIDAY & GIFTS",
            "headline": "TURN HOLIDAY SPENDING INTO USDC",
            "kpi_value": "Gift Season",
            "kpi_caption": "Black Friday, Cyber Week & gifts",
            "context": "Black Friday, Cyber Monday, and early holiday gift shopping",
            "fallback_hook": (
                "Black Friday & Cyber Week are right around the corner.\n\n"
                "If you're already shopping this month, earn card cashback in USDC with Pulsar Money, "
                "plus 0% FX fees in EUR & USD.\n\n"
                "#BlackFriday #Cashback #USDC"
            ),
        },
        {
            "id": "pulsar_christmas",
            "partner": "pulsar",
            "event_date": date(year, 12, 25),
            "start": date(year, 12, 1),
            "end": date(year, 12, 24),
            "badge": "CHRISTMAS GIFTS",
            "headline": "MAKE HOLIDAY SHOPPING PAY BACK",
            "kpi_value": "Gift Season",
            "kpi_caption": "Holiday gifts, dinners & year-end",
            "context": "December holiday gift shopping, dinners, and festive gatherings",
            "fallback_hook": (
                "Holiday gifts & festive dinners stacking up on your card?\n\n"
                "Make December spending work harder with Pulsar Money: earn Pulsar Points in USDC, "
                "with Boosted Cashback on select brands.\n\n"
                "#Cashback #USDC #Fintech"
            ),
        },
        # ── Nomadz (booking stays & travel ahead) ─────────────────────────
        {
            "id": "nomadz_winter_escapes",
            "partner": "nomadz",
            "event_date": date(year, 1, 10),
            "start": date(year - 1, 12, 26),
            "end": date(year, 1, 20),
            "badge": "WINTER ESCAPES",
            "headline": "START THE YEAR SOMEWHERE NEW",
            "kpi_value": "Winter Trips",
            "kpi_caption": "Ski retreats, winter sun & coliving",
            "context": "New Year travel resolutions, winter sun escapes, and ski trips",
            "fallback_hook": (
                "Planning a winter sun escape or starting the year somewhere new?\n\n"
                "Nomadz curates boutique hotels, villas & coliving hubs worldwide — "
                "plus an extra discount when paying on-chain in $SOL.\n\n"
                "#Solana #Travel #DigitalNomad"
            ),
        },
        {
            "id": "nomadz_valentines_trip",
            "partner": "nomadz",
            "event_date": date(year, 2, 14),
            "start": date(year, 1, 22),
            "end": date(year, 2, 10),
            "badge": "ROMANTIC GETAWAYS",
            "headline": "BOOK A BETTER WEEKEND ESCAPE",
            "kpi_value": "City Breaks",
            "kpi_caption": "Boutique hotels & romantic stays",
            "context": "Planning a Valentine's weekend getaway or boutique hotel stay",
            "fallback_hook": (
                "Thinking about a surprise Valentine's weekend or city break?\n\n"
                "Skip generic listings and explore Nomadz for curated boutique hotels & villas worldwide, "
                "with an extra checkout discount in $SOL.\n\n"
                "#Solana #Travel #CityBreak"
            ),
        },
        {
            "id": "nomadz_easter_spring",
            "partner": "nomadz",
            "event_date": easter,
            "start": easter - timedelta(days=28),
            "end": easter - timedelta(days=4),
            "badge": "EASTER & SPRING ESCAPES",
            "headline": "BOOK SMARTER. TRAVEL FURTHER.",
            "kpi_value": "Spring Trips",
            "kpi_caption": "Easter · City Breaks · Workations",
            "context": "Booking Easter getaways and spring city breaks ahead of time",
            "fallback_hook": (
                "Planning an Easter getaway or spring city break?\n\n"
                "Before booking full price, check Nomadz: curated boutique hotels, villas & coliving stays "
                "worldwide, plus an extra discount in $SOL.\n\n"
                "#Solana #Travel #DigitalNomad"
            ),
        },
        {
            "id": "nomadz_spring_bridges",
            "partner": "nomadz",
            "event_date": date(year, 5, 1),
            "start": date(year, 4, 12),
            "end": date(year, 5, 18),
            "badge": "SPRING LONG WEEKENDS",
            "headline": "MAKE LONG WEEKENDS COUNT",
            "kpi_value": "Long Weekends",
            "kpi_caption": "Curated hotels & spring getaways",
            "context": "Spring long weekends, late-April/May bank holidays, and short trips",
            "fallback_hook": (
                "Spring long weekends are the best excuse for a quick reset.\n\n"
                "Discover handpicked boutique hotels & coliving hubs on Nomadz — "
                "with an extra on-chain discount when you check out in $SOL.\n\n"
                "#Solana #Travel #RemoteWork"
            ),
        },
        {
            "id": "nomadz_summer_booking",
            "partner": "nomadz",
            "event_date": date(year, 7, 1),
            "start": date(year, 5, 19),
            "end": date(year, 7, 10),
            "badge": "SUMMER GETAWAYS",
            "headline": "LOCK IN YOUR SUMMER STAY EARLY",
            "kpi_value": "Summer Stays",
            "kpi_caption": "Villas, boutique hotels & coliving",
            "context": "Booking summer vacations, villas, and coastal stays in advance",
            "fallback_hook": (
                "Locking in your summer vacation stays soon?\n\n"
                "Browse curated villas, boutique hotels & coliving spaces worldwide on Nomadz, "
                "and unlock an extra discount when paying in $SOL.\n\n"
                "#Solana #SummerTravel #DigitalNomad"
            ),
        },
        {
            "id": "nomadz_late_summer",
            "partner": "nomadz",
            "event_date": date(year, 8, 15),
            "start": date(year, 7, 11),
            "end": date(year, 8, 15),
            "badge": "LATE SUMMER ESCAPES",
            "headline": "ESCAPE THE ORDINARY THIS AUGUST",
            "kpi_value": "August Trips",
            "kpi_caption": "Coastal stays & global retreats",
            "context": "August holidays, last-minute coastal trips, and late-summer getaways",
            "fallback_hook": (
                "Still finalizing a late-summer escape or August retreat?\n\n"
                "Nomadz connects travelers and digital nomads with curated stays worldwide — "
                "plus an extra checkout discount in $SOL.\n\n"
                "#Solana #Travel #Wanderlust"
            ),
        },
        {
            "id": "nomadz_autumn_breaks",
            "partner": "nomadz",
            "event_date": date(year, 10, 1),
            "start": date(year, 9, 1),
            "end": date(year, 10, 20),
            "badge": "AUTUMN CITY BREAKS",
            "headline": "CITY BREAKS & REMOTE WORKATIONS",
            "kpi_value": "Autumn Trips",
            "kpi_caption": "Conferences, city breaks & coliving",
            "context": "Autumn city breaks, remote workations, and crypto/tech conference travel",
            "fallback_hook": (
                "Heading out for an autumn city break, conference, or workation?\n\n"
                "Check Nomadz for curated boutique hotels & coliving hubs globally, "
                "with an extra discount when paying on-chain in $SOL.\n\n"
                "#Solana #DigitalNomad #RemoteWork"
            ),
        },
        {
            "id": "nomadz_thanksgiving_travel",
            "partner": "nomadz",
            "event_date": thanksgiving,
            "start": thanksgiving - timedelta(days=21),
            "end": thanksgiving - timedelta(days=3),
            "badge": "AUTUMN TRAVEL",
            "headline": "TRAVEL SMARTER THIS HOLIDAY SEASON",
            "kpi_value": "Holiday Trips",
            "kpi_caption": "Boutique stays & global destinations",
            "context": "November holiday trips and late-autumn getaways",
            "fallback_hook": (
                "Planning a late-autumn getaway or holiday trip?\n\n"
                "Before booking your next stay, check Nomadz for curated hotels & villas worldwide — "
                "plus an extra discount in $SOL at checkout.\n\n"
                "#Solana #Travel #DigitalNomad"
            ),
        },
        {
            "id": "nomadz_christmas_travel",
            "partner": "nomadz",
            "event_date": date(year, 12, 25),
            "start": date(year, 11, 25),
            "end": date(year, 12, 24),
            "badge": "HOLIDAY TRAVEL",
            "headline": "PLAN YOUR YEAR-END GETAWAY",
            "kpi_value": "Holiday Stays",
            "kpi_caption": "Winter markets, sun & New Year trips",
            "context": "Christmas markets, winter escapes, and year-end holiday trips",
            "fallback_hook": (
                "Christmas markets, ski slopes, or warm winter sun?\n\n"
                "Explore curated boutique hotels, villas & coliving hubs on Nomadz — "
                "and get an extra discount when paying on-chain in $SOL.\n\n"
                "#Solana #HolidayTravel #DigitalNomad"
            ),
        },
    ]


EVERGREEN_OCCASIONS: Dict[str, List[Dict[str, Any]]] = {
    "pulsar": [
        {
            "id": "pulsar_evergreen_daily",
            "partner": "pulsar",
            "badge": "EVERYDAY CASHBACK",
            "headline": "TURN EVERYDAY SPEND INTO USDC",
            "kpi_value": "Daily Spend",
            "kpi_caption": "Groceries, dining & online bills",
            "context": "Everyday card spending earning Pulsar Points redeemable in USDC",
            "fallback_hook": (
                "If you're spending by card every day anyway, why not earn in USDC?\n\n"
                "Pulsar Money combines multi-currency EUR & USD accounts with tiered cashback plans "
                "and Boosted Cashback on select brands.\n\n"
                "#Cashback #USDC #Fintech"
            ),
        },
        {
            "id": "pulsar_evergreen_fx",
            "partner": "pulsar",
            "badge": "MULTI-CURRENCY CARD",
            "headline": "SEAMLESS EUR & USD SPENDING",
            "kpi_value": "Global Life",
            "kpi_caption": "0% FX same-currency payments",
            "context": "Managing EUR and USD accounts with 0% FX fees on same-currency payments",
            "fallback_hook": (
                "Juggling EUR and USD expenses online or abroad?\n\n"
                "Pulsar Money keeps it clean with multi-currency accounts, 0% FX fees on same-currency "
                "card spend, and rewards paid in USDC.\n\n"
                "#Web3 #USDC #Fintech"
            ),
        },
        {
            "id": "pulsar_evergreen_boosts",
            "partner": "pulsar",
            "badge": "BOOSTED PERKS",
            "headline": "REWARDS FOR DIGITAL ROUTINES",
            "kpi_value": "Digital Life",
            "kpi_caption": "Select everyday & digital brands",
            "context": "Boosted Cashback on select everyday and digital brands inside the app",
            "fallback_hook": (
                "One virtual card for your everyday and digital routines.\n\n"
                "Pulsar Money offers tiered plans (Free, PRO, Ultra), USDC rewards via Pulsar Points, "
                "and rotating Boosted Cashback in the app.\n\n"
                "#USDC #Cashback #Web3"
            ),
        },
        {
            "id": "pulsar_evergreen_stablecoins",
            "partner": "pulsar",
            "badge": "STABLECOIN CASHBACK",
            "headline": "MAKE YOUR CARD WORK HARDER",
            "kpi_value": "Everyday Use",
            "kpi_caption": "Simple redemption in USDC",
            "context": "Earning stablecoin rewards directly from regular card spending",
            "fallback_hook": (
                "Practical Web3 beats hype.\n\n"
                "With Pulsar Money, regular card spending earns Pulsar Points redeemable in USDC — "
                "paired with EUR & USD accounts and 0% same-currency FX.\n\n"
                "#USDC #Fintech #Stablecoins"
            ),
        },
    ],
    "nomadz": [
        {
            "id": "nomadz_evergreen_workation",
            "partner": "nomadz",
            "badge": "REMOTE WORKATIONS",
            "headline": "WORK FROM ANYWHERE IN STYLE",
            "kpi_value": "Workations",
            "kpi_caption": "Coliving hubs & boutique stays",
            "context": "Remote workations and curated coliving hubs for digital nomads",
            "fallback_hook": (
                "Thinking about a remote workation next month?\n\n"
                "Nomadz curates hotels, villas & coliving hubs built for travelers and crypto natives — "
                "with an extra checkout discount in $SOL.\n\n"
                "#Solana #DigitalNomad #RemoteWork"
            ),
        },
        {
            "id": "nomadz_evergreen_sol_utility",
            "partner": "nomadz",
            "badge": "ON-CHAIN TRAVEL",
            "headline": "SPEND CRYPTO IN THE REAL WORLD",
            "kpi_value": "Crypto Travel",
            "kpi_caption": "Extra savings checking out in $SOL",
            "context": "Real-world utility for Solana ($SOL) on curated hotel bookings",
            "fallback_hook": (
                "Putting crypto utility to work in the real world.\n\n"
                "Book curated boutique hotels & villas globally on Nomadz and unlock an extra "
                "discount at checkout when paying in $SOL.\n\n"
                "#Solana #Travel #Web3"
            ),
        },
        {
            "id": "nomadz_evergreen_curated",
            "partner": "nomadz",
            "badge": "CURATED STAYS",
            "headline": "SKIP GENERIC HOTEL LISTINGS",
            "kpi_value": "Global Stays",
            "kpi_caption": "Handpicked hotels & villas",
            "context": "Handpicked boutique hotels and villas instead of generic travel aggregators",
            "fallback_hook": (
                "Tired of scrolling endless generic hotel listings?\n\n"
                "Nomadz focuses on curated boutique hotels, villas & coliving hubs worldwide — "
                "with an extra discount when paying in $SOL.\n\n"
                "#Solana #Travel #BoutiqueHotels"
            ),
        },
        {
            "id": "nomadz_evergreen_weekend",
            "partner": "nomadz",
            "badge": "WEEKEND ESCAPES",
            "headline": "YOUR NEXT ESCAPE STARTS HERE",
            "kpi_value": "City Breaks",
            "kpi_caption": "Weekend trips & global hubs",
            "context": "Spontaneous weekend getaways and city breaks booked with member perks",
            "fallback_hook": (
                "Ready for your next spontaneous city break?\n\n"
                "Explore curated stays worldwide on Nomadz with free signup, "
                "plus an extra on-chain discount when checking out in $SOL.\n\n"
                "#Solana #Travel #DigitalNomad"
            ),
        },
    ],
}


def select_occasion(
    partner: str,
    target_date: date,
    recent_occasions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Pick the best seasonal occasion (with anti-repetition) or rotate evergreen angles."""
    p = partner.strip().lower()
    recent = list(recent_occasions or [])[-3:]

    candidates: List[Dict[str, Any]] = []
    for yr in (target_date.year - 1, target_date.year, target_date.year + 1):
        for occ in get_seasonal_occasions_for_year(yr):
            if occ["partner"] == p and occ["start"] <= target_date <= occ["end"]:
                candidates.append(occ)

    if candidates:
        candidates.sort(key=lambda o: abs((o["event_date"] - target_date).days))
        fresh = [o for o in candidates if o["id"] not in recent]
        if fresh:
            chosen = dict(fresh[0])
            chosen["is_seasonal"] = True
            return chosen

    pool = EVERGREEN_OCCASIONS[p]
    fresh_evergreen = [o for o in pool if o["id"] not in recent]
    if fresh_evergreen:
        chosen = dict(fresh_evergreen[0])
    else:
        idx = target_date.timetuple().tm_yday % len(pool)
        chosen = dict(pool[idx])
    chosen["is_seasonal"] = False
    return chosen


def twitter_weighted_length(text: str) -> int:
    """Compute X/Twitter weighted character count (every URL counts as 23 chars)."""
    url_pattern = re.compile(r"https?://\S+")
    return len(url_pattern.sub("x" * 23, text))


def validate_promo_post1(
    text: str,
    partner: str,
    max_len: int = X_MAX_WEIGHTED_CHARS,
    min_len: int = 100,
) -> Tuple[bool, str]:
    """Validate that Post 1 obeys completeness, link, cashtag, length, and strict evergreen policies."""
    if not text or not text.strip():
        return False, "Post 1 is empty"

    cleaned = text.strip()
    if len(cleaned) < min_len:
        return False, f"Post 1 too short / truncated (len={len(cleaned)} < min_len={min_len})"
    if len(cleaned) > max_len or twitter_weighted_length(cleaned) > max_len:
        return False, f"Post 1 exceeds {max_len} chars (len={len(cleaned)}, weighted={twitter_weighted_length(cleaned)})"

    low = cleaned.lower()
    if partner.lower() not in low:
        return False, f"Post 1 must mention partner name '{partner}'"
    if not re.search(r"#[A-Za-z][A-Za-z0-9_]*", cleaned):
        return False, "Post 1 must contain at least one hashtag"
    if any(token in low for token in ("http://", "https://", "pulsar.money", "nomadz.xyz")):
        return False, "Post 1 must not contain external URLs or domains"

    spec = PARTNERS[partner.lower()]
    cashtags = re.findall(r"\$([A-Za-z][A-Za-z0-9]*)", cleaned)
    if len(cashtags) > spec["max_cashtags"]:
        return False, f"Too many cashtags for {partner}: {cashtags} (max {spec['max_cashtags']})"
    allowed = set(spec["allowed_cashtags"])
    for ct in cashtags:
        if ct.upper() not in allowed:
            return False, f"Disallowed cashtag '${ct}' for {partner}"

    # Reject fragile percentages except '0% FX' for Pulsar
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", cleaned):
        val = m.group(1)
        start, end = m.span()
        ctx = low[max(0, start - 24) : min(len(low), end + 24)]
        if partner.lower() == "pulsar" and val == "0" and "fx" in ctx:
            continue
        return False, f"Volatile percentage '{m.group(0)}' not allowed in evergreen copy"

    # Reject fragile dollar amounts or points amounts (e.g. $25, $40, 4,000 pts)
    if re.search(r"\$\s*\d", cleaned):
        return False, "Dollar amount not allowed in evergreen copy"
    if re.search(r"\b\d[\d,.]*\s*(?:pts|points)\b", low):
        return False, "Specific points promo amount not allowed in evergreen copy"

    # Reject volatile merchant names
    for merchant in BANNED_VOLATILE_MERCHANTS:
        if re.search(rf"\b{re.escape(merchant)}\b", low):
            return False, f"Volatile merchant name '{merchant}' not allowed in evergreen copy"

    return True, "OK"


def _build_gemini_prompt(partner: str, occasion: Dict[str, Any], target_date: date) -> str:
    spec = PARTNERS[partner]
    if partner == "pulsar":
        facts = (
            "- Web3 multi-currency money app (EUR & USD accounts) with virtual card\n"
            "- Earn Pulsar Points (card cashback) redeemable in USDC\n"
            "- Tiered plans (Free, PRO, Ultra)\n"
            "- Boosted Cashback on select everyday & digital brands (do NOT name any specific brand/merchant)\n"
            "- 0% FX fees on same-currency EUR & USD payments\n"
            "- Do NOT mention any dollar amounts, points amounts, cashback percentages (except 0% FX), or expiring promos\n"
            "- Do NOT include any cashtags (no $USDC, no $BTC, etc.)"
        )
    else:
        facts = (
            "- Curated boutique hotels, villas, and coliving hubs worldwide\n"
            "- Built for digital nomads, remote workers, and travelers\n"
            "- Extra discount when checking out in Solana ($SOL)\n"
            "- Free signup with invite code (code goes in Reply, NOT in Post 1)\n"
            "- You may use the single cashtag $SOL at most once\n"
            "- Do NOT invent discount percentages, dollar amounts, or specific cities/deals"
        )

    return (
        f"You are writing Post 1 of a 2-post English social thread for X and Bluesky "
        f"on {target_date.isoformat()} promoting {spec['name']}.\n\n"
        f"Occasion / angle: {occasion['badge']} — {occasion['context']}.\n\n"
        f"Approved evergreen facts (ONLY use these, never invent numbers or brands):\n{facts}\n\n"
        "Strict rules:\n"
        "1. English only, natural, punchy, investor/traveler tone (zero hype or guaranteed returns).\n"
        "2. Target length: 165-235 characters (HARD MAX 260 characters).\n"
        "3. NO links, NO URLs, NO domains, NO invite code (those go in Reply Post 2).\n"
        "4. End with 2-3 relevant hashtags on the last line.\n"
        "5. Return ONLY the raw post text, no quotes or markdown."
    )


def generate_post1_with_gemini(
    partner: str,
    occasion: Dict[str, Any],
    target_date: date,
) -> Optional[str]:
    """Generate a dynamic evergreen Post 1 using the verified Gemini model cascade."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not GENAI_AVAILABLE or genai is None:
        return None

    prompt = _build_gemini_prompt(partner, occasion, target_date)
    for model_name in ai_model_cascade.DEFAULT_GEMINI_MODELS:
        try:
            http_opts = ai_model_cascade.build_http_options(genai_types)
            client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
            cfg_kwargs: Dict[str, Any] = {"temperature": 0.7, "max_output_tokens": 3072}
            thinking_cfg = ai_model_cascade.build_thinking_config(genai_types, model_name, fast_mode=True)
            if thinking_cfg is not None:
                cfg_kwargs["thinking_config"] = thinking_cfg
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=genai_types.GenerateContentConfig(**cfg_kwargs),
            )
            raw = (getattr(resp, "text", None) or "").strip().strip('"').strip("'")
            if not raw:
                continue
            ok, reason = validate_promo_post1(raw, partner)
            if ok:
                print(f"   ✅ Dynamic Post 1 generated by {model_name} ({len(raw)} chars)")
                return raw
            print(f"   ⚠️  {model_name} output rejected by evergreen guard: {reason}")
        except Exception as exc:
            print(f"   ⚠️  {model_name} generation failed: {exc}")
            continue
    return None


def build_referral_threads(
    partner: str,
    occasion: Dict[str, Any],
    post1_text: Optional[str] = None,
) -> Tuple[List[str], List[str]]:
    """Build length-checked 2-post threads for X (<=280 weighted) and Bluesky (<=300)."""
    p = partner.strip().lower()
    spec = PARTNERS[p]
    base_post1 = (post1_text or occasion["fallback_hook"]).strip()

    ok, reason = validate_promo_post1(base_post1, p)
    if not ok:
        print(f"   ⚠️  Post 1 failed guard ({reason}); falling back to static evergreen hook.")
        base_post1 = occasion["fallback_hook"].strip()

    x_post1 = base_post1[:280]
    x_reply = spec["reply_text"]

    bsky_post1 = base_post1
    if "#finsky" not in bsky_post1.lower() and len(bsky_post1) + len(" #FinSky") <= BSKY_MAX_CHARS:
        bsky_post1 = f"{bsky_post1} #FinSky"
    bsky_post1 = bsky_post1[:BSKY_MAX_CHARS]
    bsky_reply = spec["reply_text"][:BSKY_MAX_CHARS]

    return [x_post1, x_reply], [bsky_post1, bsky_reply]


def _get_rome_today(now_utc: Optional[datetime] = None) -> date:
    utc_dt = now_utc or datetime.now(timezone.utc)
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=timezone.utc)
    tz = schedule_guard._get_tz("Europe/Rome")
    return utc_dt.astimezone(tz).date()


def load_referral_state() -> Dict[str, Any]:
    """Load referral promo state from GitHub Gist with local JSON fallback."""
    if GIST_AVAILABLE and gist_storage is not None:
        try:
            data = gist_storage.load_data()
            if isinstance(data, dict) and isinstance(data.get(GIST_STATE_KEY), dict):
                return dict(data[GIST_STATE_KEY])
        except Exception:
            pass

    if os.path.exists(LOCAL_STATE_PATH):
        try:
            with open(LOCAL_STATE_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    return loaded
        except Exception:
            pass
    return {}


def save_referral_state(state: Dict[str, Any]) -> None:
    """Persist referral promo state to local JSON and GitHub Gist (when available)."""
    try:
        os.makedirs(os.path.dirname(LOCAL_STATE_PATH), exist_ok=True)
        with open(LOCAL_STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except Exception as exc:
        print(f"   ⚠️  Local state save failed: {exc}")

    if GIST_AVAILABLE and gist_storage is not None:
        try:
            data = gist_storage.load_data()
            if isinstance(data, dict):
                data[GIST_STATE_KEY] = state
                gist_storage.save_data(data)
        except Exception as exc:
            print(f"   ⚠️  Gist state save failed: {exc}")


def should_publish_today(
    state: Dict[str, Any],
    now_utc: Optional[datetime] = None,
    force: bool = False,
) -> Tuple[bool, str]:
    """Enforce the 3-day cooldown in Europe/Rome calendar dates."""
    if force:
        return True, "Force run enabled"

    last_date_str = state.get("last_published_date")
    if not last_date_str:
        return True, "First referral promo run"

    try:
        last_date = date.fromisoformat(str(last_date_str))
    except ValueError:
        return True, f"Invalid last_published_date '{last_date_str}', resetting schedule"

    today_rome = _get_rome_today(now_utc)
    delta_days = (today_rome - last_date).days
    if delta_days >= COOLDOWN_DAYS:
        return True, f"{delta_days} days since last promo ({last_date_str})"
    return False, f"Cooldown active ({delta_days}/{COOLDOWN_DAYS} days since {last_date_str})"


def get_next_partner(state: Dict[str, Any], override: Optional[str] = None) -> str:
    """Alternate strictly pulsar -> nomadz -> pulsar -> nomadz unless overridden."""
    if override and override.lower() in PARTNERS:
        return override.lower()
    if state.get("last_partner") == "pulsar":
        return "nomadz"
    return "pulsar"


def publish_referral_promo(
    partner_override: Optional[str] = None,
    dry_run: bool = False,
    force: bool = False,
    target_date: Optional[date] = None,
    skip_ai: bool = False,
) -> Dict[str, Any]:
    """Run the full referral promo generation & X/Bluesky publishing workflow."""
    now_utc = datetime.now(timezone.utc)
    trigger = os.environ.get("GITHUB_EVENT_NAME", "")
    within_win, win_reason = schedule_guard.is_schedule_within_window(
        "Referral Promo",
        trigger,
        now_utc=now_utc,
        force_run=force,
    )
    if not within_win:
        print(f"⏭️  Skipping Referral Promo: {win_reason}")
        return {"skipped": True, "reason": win_reason}

    state = load_referral_state()
    if target_date is None:
        target_date = _get_rome_today(now_utc)

    due, due_reason = should_publish_today(state, now_utc=now_utc, force=force)
    if not due and not dry_run:
        print(f"⏭️  Skipping Referral Promo: {due_reason}")
        return {"skipped": True, "reason": due_reason}
    if not due and dry_run:
        print(f"ℹ️  Dry-run previewing despite cooldown ({due_reason})")

    partner = get_next_partner(state, override=partner_override)
    spec = PARTNERS[partner]
    occasion = select_occasion(partner, target_date, recent_occasions=state.get("recent_occasions", []))

    print("=" * 60)
    print(f"📣 Referral Promo — {spec['name']} ({'DRY RUN' if dry_run else 'LIVE'})")
    print(f"   Date: {target_date.isoformat()} | Occasion: {occasion['id']} ({occasion['badge']})")
    print(f"   Seasonal: {occasion.get('is_seasonal', False)} | {due_reason}")

    post1_text = None if skip_ai else generate_post1_with_gemini(partner, occasion, target_date)
    x_tweets, bsky_posts = build_referral_threads(partner, occasion, post1_text=post1_text)

    card_path = referral_promo_card.generate_referral_card(
        partner=partner,
        occasion_badge=occasion["badge"],
        headline=occasion["headline"],
        kpi_value=occasion["kpi_value"],
        kpi_caption=occasion["kpi_caption"],
    )
    print(f"   🖼️  Card generated: {card_path}")

    result: Dict[str, Any] = {
        "skipped": False,
        "dry_run": dry_run,
        "partner": partner,
        "occasion_id": occasion["id"],
        "card_path": card_path,
        "twitter_tweets": x_tweets,
        "bluesky_posts": bsky_posts,
        "twitter_ok": False,
        "bluesky_ok": False,
    }

    if dry_run:
        print("\n--- X (Twitter) Thread Preview ---")
        for i, tw in enumerate(x_tweets, 1):
            print(f"[Tweet {i} | len={len(tw)} weighted={twitter_weighted_length(tw)}]\n{tw}\n")
        print("--- Bluesky Thread Preview ---")
        for i, bp in enumerate(bsky_posts, 1):
            print(f"[Post {i} | len={len(bp)}]\n{bp}\n")
        return result

    print(f"   📝 Post 1 ({len(x_tweets[0])} chars): {x_tweets[0]}")

    if os.environ.get("TWITTER_API_KEY") and os.environ.get("TWITTER_ACCESS_TOKEN"):
        try:
            result["twitter_ok"] = twitter_sender.send_twitter_thread_with_image(
                x_tweets,
                image_path=card_path,
            )
        except Exception as exc:
            print(f"   ❌ Twitter referral publish error: {exc}")
    else:
        print("   ⏭️  Twitter/X credentials not configured — skipping.")

    if os.environ.get("BLUESKY_HANDLE") and os.environ.get("BLUESKY_APP_PASS"):
        try:
            result["bluesky_ok"] = bluesky_sender.send_bluesky_thread_with_image(
                bsky_posts,
                image_path=card_path,
                image_alt=spec["image_alt"],
            )
        except Exception as exc:
            print(f"   ❌ Bluesky referral publish error: {exc}")
    else:
        print("   ⏭️  Bluesky credentials not configured — skipping.")

    if result["twitter_ok"] or result["bluesky_ok"]:
        recent = list(state.get("recent_occasions", []))
        recent.append(occasion["id"])
        new_state = {
            "last_partner": partner,
            "last_published_date": target_date.isoformat(),
            "last_published_at": now_utc.isoformat(),
            "recent_occasions": recent[-12:],
            "total_published": int(state.get("total_published", 0)) + 1,
        }
        save_referral_state(new_state)
        print(f"   ✅ State updated: next partner will be '{get_next_partner(new_state)}'")
    else:
        print("   ⚠️  No platform succeeded — state NOT updated.")

    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish alternating Pulsar Money & Nomadz referral promos.")
    parser.add_argument("--publish", action="store_true", help="Run the publisher.")
    parser.add_argument("--dry-run", action="store_true", help="Preview threads and card without posting or mutating state.")
    parser.add_argument("--force", action="store_true", help="Bypass 3-day cooldown and fallback cron window guard.")
    parser.add_argument("--partner", choices=("auto", "pulsar", "nomadz"), default="auto", help="Override partner selection.")
    parser.add_argument("--date", dest="date_str", default=None, help="Override target date (YYYY-MM-DD) for occasion preview.")
    parser.add_argument("--no-ai", action="store_true", help="Skip Gemini generation and use deterministic evergreen fallback.")
    args = parser.parse_args()

    target_date = date.fromisoformat(args.date_str) if args.date_str else None
    partner_override = None if args.partner == "auto" else args.partner
    dry_run = args.dry_run or str(os.environ.get("DRY_RUN", "")).strip().lower() in ("1", "true", "yes")

    if not args.publish and not args.dry_run:
        parser.print_help()
        return 0

    res = publish_referral_promo(
        partner_override=partner_override,
        dry_run=dry_run,
        force=args.force,
        target_date=target_date,
        skip_ai=args.no_ai,
    )
    if dry_run or res.get("skipped"):
        return 0
    return 0 if (res.get("twitter_ok") or res.get("bluesky_ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
