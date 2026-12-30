#!/usr/bin/env python3
"""
Economic Calendar & Weekly Macro Events Module
==============================================
Fetches and structures high-impact macroeconomic catalysts of the week
for Monday morning community polls on eToro Social Feed.

Features:
  1. Live search via Google Gemini + Google Search Grounding (if GEMINI_API_KEY available)
  2. Direct JSON feed fallback (ForexFactory / FairEconomy)
  3. Dynamic rotating macro themes as fail-safe fallback
  4. Strict eToro compliance: options <= 28 chars, no '#' hashtags
"""

import os
import sys
import json
import re
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional

# Ensure src in sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


# ─────────────────────────────────────────────────────────────────────────────
# Resilient Fallback Macro Catalysts (Used if offline / network error)
# ─────────────────────────────────────────────────────────────────────────────
FALLBACK_MACRO_TEMPLATES = [
    {
        "title": "Macro week ahead: which catalyst moves markets most? 🗓️",
        "options": [
            "US Inflation (CPI/PPI)",
            "Fed / ECB Rate Calls",
            "Jobs & NFP Data",
            "Other",
        ],
        "tickers": ["SPX500", "NSDQ100", "EURUSD"],
        "message": (
            "🗓️ WEEKLY MACRO CALENDAR\n\n"
            "Key events on the radar:\n"
            "▪️ Monday: Equity flows & positioning\n"
            "▪️ Tuesday: Trade data & bond auctions\n"
            "▪️ Wednesday: Energy inventories & central bank speakers\n"
            "▪️ Thursday: Rate decisions & PPI\n"
            "▪️ Friday: Inflation (CPI) & US labor report"
        ),
    },
    {
        "title": "Central banks & rates: biggest driver ahead? 🏦",
        "options": [
            "Fed rates & speeches",
            "ECB monetary policy",
            "Bond yields & spreads",
            "Other",
        ],
        "tickers": ["SPX500", "NSDQ100", "SX7PEX.DE", "IB01.L"],
        "message": (
            "🗓️ MACRO CALENDAR: CENTRAL BANKS & RATES\n\n"
            "Key monetary catalysts this week:\n"
            "▪️ Monday: Yield-curve positioning\n"
            "▪️ Tuesday: Fed officials' remarks\n"
            "▪️ Wednesday: Policy minutes & prep\n"
            "▪️ Thursday: ECB rate decision\n"
            "▪️ Friday: Inflation expectations & consumer sentiment"
        ),
    },
    {
        "title": "US vs Europe data: where is the bigger surprise? 📊",
        "options": [
            "US inflation & retail",
            "EU GDP & PMIs",
            "Earnings & guidance",
            "Other",
        ],
        "tickers": ["SPX500", "IEUR", "ENI.MI"],
        "message": (
            "🗓️ MACRO CALENDAR: US VS EUROPE\n\n"
            "Key prints to track:\n"
            "▪️ Monday: Opening cross-asset tone\n"
            "▪️ Tuesday: Eurozone manufacturing & services PMIs\n"
            "▪️ Wednesday: US retail sales & consumption\n"
            "▪️ Thursday: US PPI & jobless claims\n"
            "▪️ Friday: CPI & Michigan sentiment"
        ),
    },
]


def _clean_no_hashtags(text: str) -> str:
    """Strictly remove any '#' hashtags from text as required for eToro."""
    cleaned = re.sub(r"#([A-Za-z0-9_]+)", "", text)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def smart_truncate(text: str, max_chars: int = 700) -> str:
    """
    Truncates text cleanly without cutting mid-word or mid-sentence.
    Prioritizes sentence boundaries (. ! ? \n) to avoid abrupt cutoffs.
    """
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned

    sub = cleaned[:max_chars]

    # Search for sentence terminators (. ! ?) followed by whitespace, newline, or end
    sentence_matches = list(re.finditer(r'([.!?])(\s+|\n+|$)', sub))
    if sentence_matches:
        last_match = sentence_matches[-1]
        cutoff = last_match.start() + 1
        candidate = sub[:cutoff].strip()
        if len(candidate) >= max_chars * 0.25:
            return candidate

    # Fallback to last newline (e.g. at the end of a calendar bullet line)
    last_nl = sub.rfind('\n')
    if last_nl > max_chars * 0.25:
        return sub[:last_nl].strip()

    # Fallback to last word boundary
    last_space = sub.rfind(' ')
    if last_space > 0:
        return sub[:last_space].strip() + "..."

    return sub.strip()


def _sanitize_macro_poll(data: Dict[str, Any]) -> Dict[str, Any]:
    """Sanitize poll data to strictly comply with eToro limits, English-only output, and hashtag prohibition."""
    raw_title = data.get("title") or "Macro week ahead: which catalyst moves markets most? 🗓️"
    title = smart_truncate(_clean_no_hashtags(raw_title), 200)

    raw_options = data.get("options") or []
    cleaned_options: List[str] = []
    for opt in raw_options:
        clean_opt = _clean_no_hashtags(str(opt)).strip()
        if clean_opt:
            # Enforce eToro strict limit: <= 28 characters
            cleaned_options.append(clean_opt[:28].strip())

    if len(cleaned_options) < 2:
        cleaned_options = [
            "US Inflation (CPI/PPI)",
            "Fed / ECB Rate Calls",
            "Jobs & NFP Data",
            "Other",
        ]
    cleaned_options = cleaned_options[:4]

    raw_message = data.get("message") or ""
    # Strip any trailing Italian/English voting CTA lines and hashtag artifacts
    raw_message = re.sub(r'(?im)^.*(?:votate nel sondaggio|vote in the poll|1 tap|👇).*$', '', raw_message)
    message = smart_truncate(_clean_no_hashtags(raw_message), 700)

    # Reject accidental Italian leaks from LLM responses so only English posts publish
    it_markers = ("calendario macro della settimana", "principali market mover", "lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "settimana")
    combined_lower = f"{title}\n{message}".lower()
    if any(m in combined_lower for m in it_markers):
        fb = FALLBACK_MACRO_TEMPLATES[datetime.now(timezone.utc).timetuple().tm_yday % len(FALLBACK_MACRO_TEMPLATES)]
        return {
            "title": fb["title"][:200],
            "options": [o[:28].strip() for o in fb["options"][:4]],
            "message": fb["message"],
            "tickers": list(fb["tickers"]),
        }

    tickers = data.get("tickers") or ["SPX500", "NSDQ100", "EURUSD"]
    clean_tickers = [t.replace("$", "").strip().upper() for t in tickers if t]

    return {
        "title": title,
        "options": cleaned_options,
        "message": message,
        "tickers": clean_tickers,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 1. Google Gemini with Live Search Grounding
# ─────────────────────────────────────────────────────────────────────────────
def fetch_macro_calendar_gemini() -> Optional[Dict[str, Any]]:
    """
    Use Google Gemini with Google Search tool to find actual scheduled
    macroeconomic events of the current week and return structured poll data.
    """
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        return None

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return None

    today_str = datetime.now(timezone.utc).strftime("%A %d %B %Y")
    prompt = f"""
You are a professional financial analyst and portfolio manager.
Today's date: {today_str}.

Search the web for the major MACROECONOMIC EVENTS (Economic Calendar) scheduled for THIS WEEK (Monday through Friday), focusing on the US and Europe (e.g., US CPI inflation, ECB or Federal Reserve rate decisions, Non-Farm Payrolls, Powell/Lagarde remarks, PPI, GDP, retail sales).

Generate a crisp, factual poll for the eToro social feed in valid JSON, WRITTEN 100% IN ENGLISH.
STRICT FORMATTING RULES:
1. 'poll_title': Poll title/question in English (max 150 chars). Example: "Macro week ahead: which catalyst moves markets most? 🗓️"
2. 'options': Array of exactly 4 concise event options in English.
   STRICT ETORO LIMIT: EACH OPTION MUST BE AT MOST 28 CHARACTERS!
   Valid examples (<=28 chars): "ECB Rate Decision", "US Inflation (CPI)", "Jobs Report (NFP)", "Other".
3. 'message': MUST be formatted as a DAY-BY-DAY CALENDAR from Monday to Friday in ENGLISH:
   🗓️ WEEKLY MACRO CALENDAR

   Key market movers day by day:
   ▪️ Monday: [concise event or weekly open tone]
   ▪️ Tuesday: [concise event]
   ▪️ Wednesday: [concise event]
   ▪️ Thursday: [concise event, e.g. ECB Rates & US PPI]
   ▪️ Friday: [concise event, e.g. US CPI Inflation]

   NO call-to-action line (do NOT add "Vote below", "1 tap", "Comment below", or 👇).
   LENGTH: 350 to 550 characters max (concise, complete sentences, zero truncation).
   NO HASHTAGS: Never use '#'. Use only cashtags like $SPX500, $NSDQ100 (max 4 unique).
4. 'tickers': Array of affected market symbols (e.g. ["SPX500", "NSDQ100", "EURUSD"]).

Return ONLY valid JSON:
{{
  "poll_title": "...",
  "options": ["...", "...", "...", "..."],
  "message": "...",
  "tickers": ["SPX500", "NSDQ100", "EURUSD"]
}}
"""

    try:
        from ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
    except ImportError:
        try:
            from src.ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
        except ImportError:
            DEFAULT_GEMINI_MODELS = [
                "gemini-4-hydrogen",
                "gemini-3.6-flash",
                "gemini-3-flash-preview",
                "gemini-3.5-flash",
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
                "gemini-2.5-flash",
            ]
            def build_http_options(tm, timeout_seconds=55.0, api_version="v1beta"):
                return tm.HttpOptions(timeout=int(timeout_seconds * 1000), api_version=api_version) if hasattr(tm, "HttpOptions") else None
            def build_thinking_config(tm, m, fast_mode=False, budget=None):
                return None

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=gemini_key, http_options=http_opts) if http_opts else genai.Client(api_key=gemini_key)
        use_search_tool = True
        models_to_try = list(DEFAULT_GEMINI_MODELS)

        for model in models_to_try:
            t_cfg = build_thinking_config(types, model, fast_mode=True)
            cfg_base = {"temperature": 0.3, "max_output_tokens": 3072}
            if t_cfg is not None:
                cfg_base["thinking_config"] = t_cfg
            try:
                cfg = types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())] if use_search_tool else None,
                    **cfg_base,
                )
                resp = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=cfg,
                )
            except Exception as inner_err:
                if use_search_tool and ("429" in str(inner_err) or "quota" in str(inner_err).lower() or "search" in str(inner_err).lower()):
                    use_search_tool = False
                    try:
                        resp = client.models.generate_content(
                            model=model,
                            contents=prompt,
                            config=types.GenerateContentConfig(**cfg_base),
                        )
                    except Exception as e2:
                        print(f"⚠️ Gemini model {model} attempt failed: {e2}")
                        continue
                else:
                    print(f"⚠️ Gemini model {model} attempt failed: {inner_err}")
                    continue

            try:
                if resp and resp.text:
                    text = resp.text.strip()
                    json_match = re.search(r"\{.*\}", text, re.DOTALL)
                    if json_match:
                        parsed = json.loads(json_match.group(0))
                        poll_data = {
                            "title": parsed.get("poll_title") or parsed.get("title"),
                            "options": parsed.get("options"),
                            "message": parsed.get("message"),
                            "tickers": parsed.get("tickers") or ["SPX500", "NSDQ100", "EURUSD"],
                        }
                        sanitized = _sanitize_macro_poll(poll_data)
                        print(f"✅ Successfully generated Macro Calendar poll via Gemini ({model})!")
                        return sanitized
            except Exception as e:
                print(f"⚠️ Gemini model {model} parse failed: {e}")
                continue

    except Exception as e:
        print(f"⚠️ Error running Gemini live search for macro calendar: {e}")

    return None


# ─────────────────────────────────────────────────────────────────────────────
# 2. FairEconomy / ForexFactory Public JSON Feed
# ─────────────────────────────────────────────────────────────────────────────
def fetch_macro_calendar_feed() -> Optional[Dict[str, Any]]:
    """
    Fetch economic calendar from FairEconomy/ForexFactory JSON feed.
    """
    import urllib.request

    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
    }

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                high_events = [
                    e for e in data
                    if e.get("impact") == "High" and e.get("country") in ("USD", "EUR", "GBP")
                ]
                if high_events:
                    seen = set()
                    unique = []
                    for e in high_events:
                        title_clean = e["title"].split(" m/m")[0].split(" y/y")[0].strip()
                        key = (e["country"], title_clean)
                        if key not in seen:
                            seen.add(key)
                            unique.append((e["country"], title_clean, e.get("date", "")))

                    options = []
                    details = []
                    for country, title, _ in unique[:3]:
                        # Translate / shorten to <= 28 chars
                        short_title = title
                        if "CPI" in title:
                            short_title = "Inflation (CPI)"
                        elif "PPI" in title:
                            short_title = "Producer Prices (PPI)"
                        elif "Monetary Policy" in title or "Statement" in title:
                            short_title = "Rate Statement"
                        elif "Refinancing Rate" in title or "Interest Rate" in title:
                            short_title = "Rate Decision"
                        elif "Press Conference" in title:
                            short_title = "Press Conference"
                        elif "Employment" in title or "Payrolls" in title:
                            short_title = "Jobs Report (NFP)"
                        elif "GDP" in title:
                            short_title = "GDP Print"
                        elif "Retail Sales" in title:
                            short_title = "Retail Sales"
                        elif "PMI" in title:
                            short_title = "PMI Surveys"

                        opt_str = f"[{country}] {short_title}".strip()
                        if len(opt_str) > 28:
                            opt_str = opt_str[:28].rstrip()
                        options.append(opt_str)
                        details.append(f"• {country}: {title}")

                    options.append("Other")
                    options = options[:4]

                    # Group events into Day-by-Day Calendar (English)
                    day_names = {0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday", 4: "Friday"}
                    default_descs = {
                        0: "Weekly open & equity flow positioning",
                        1: "Macro releases & sovereign bond auctions",
                        2: "Energy inventories & central bank speakers",
                        3: "Rate decisions & producer prices (PPI)",
                        4: "Inflation (CPI) & consumer sentiment",
                    }
                    day_events: Dict[int, List[str]] = {i: [] for i in range(5)}
                    for e in high_events:
                        dt_val = e.get("date", "")
                        try:
                            dt_obj = datetime.fromisoformat(dt_val)
                            dow = dt_obj.weekday()
                            if dow in day_events:
                                title_c = e["title"].split(" m/m")[0].split(" y/y")[0].strip()
                                ctry = e.get("country", "")
                                if "CPI" in title_c:
                                    item_t = f"CPI ({ctry})"
                                elif "PPI" in title_c:
                                    item_t = f"PPI ({ctry})"
                                elif "Refinancing Rate" in title_c or "Interest Rate" in title_c:
                                    item_t = f"Rates ({ctry})"
                                elif "Monetary Policy" in title_c:
                                    item_t = f"Policy Statement ({ctry})"
                                elif "Employment" in title_c or "Payrolls" in title_c:
                                    item_t = f"Jobs ({ctry})"
                                elif "GDP" in title_c:
                                    item_t = f"GDP ({ctry})"
                                else:
                                    item_t = f"{title_c} ({ctry})"
                                if item_t not in day_events[dow]:
                                    day_events[dow].append(item_t)
                        except Exception:
                            pass

                    calendar_bullets = []
                    for dow in range(5):
                        dname = day_names[dow]
                        evts = day_events[dow]
                        if evts:
                            line_desc = " & ".join(evts[:2])
                        else:
                            line_desc = default_descs[dow]
                        calendar_bullets.append(f"▪️ {dname}: {line_desc}")

                    message = (
                        "🗓️ WEEKLY MACRO CALENDAR\n\n"
                        "Key market movers day by day:\n"
                        + "\n".join(calendar_bullets)
                    )

                    return _sanitize_macro_poll({
                        "title": "Economic Calendar: which print moves markets most? 🗓️",
                        "options": options,
                        "message": message,
                        "tickers": ["SPX500", "NSDQ100", "EURUSD"],
                    })
    except Exception as e:
        print(f"ℹ️ FairEconomy JSON feed not available or rate-limited: {e}")

    return None


_DAILY_FEED_CACHE: Dict[str, Any] = {"ts": 0.0, "events": None}


def _fetch_raw_calendar_events() -> List[Dict[str, Any]]:
    """Fetch weekly economic calendar JSON from FairEconomy with a short in-memory cache."""
    import time
    import urllib.request

    now_ts = time.time()
    if _DAILY_FEED_CACHE["events"] is not None and (now_ts - _DAILY_FEED_CACHE["ts"]) < 900.0:
        return _DAILY_FEED_CACHE["events"]

    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
    }
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, list):
                    _DAILY_FEED_CACHE["ts"] = now_ts
                    _DAILY_FEED_CACHE["events"] = data
                    return data
    except Exception as e:
        print(f"ℹ️ Daily economic calendar feed unavailable: {e}")
        # Brief negative cache (120s) on rate-limit/errors to avoid hammering upstream in the same run
        _DAILY_FEED_CACHE["ts"] = now_ts - 780.0
        _DAILY_FEED_CACHE["events"] = []
    return []


def get_daily_macro_events_context(focus: str = "EU", target_date: Optional[Any] = None, max_events: int = 8) -> str:
    """
    Returns a grounded summary of today's scheduled macroeconomic releases (EUR/GBP/USD)
    with Italian local times (Europe/Rome), forecast/previous/actual figures, and today's
    confirmed portfolio earnings so Micro-Topic 2 (📅) and independent auditors rely on real data.
    """
    try:
        from zoneinfo import ZoneInfo
        rome_tz = ZoneInfo("Europe/Rome")
    except Exception:
        try:
            import pytz
            rome_tz = pytz.timezone("Europe/Rome")
        except Exception:
            rome_tz = timezone(timedelta(hours=1))

    now_rome = datetime.now(rome_tz)
    t_date = target_date if target_date is not None else now_rome.date()
    focus_upper = (focus or "EU").upper()

    raw_events = _fetch_raw_calendar_events()
    impact_rank = {"High": 0, "Medium": 1, "Low": 2, "Holiday": 3}

    todays_events = []
    for e in raw_events:
        country = str(e.get("country", "")).upper()
        if country not in ("EUR", "GBP", "USD"):
            continue
        dt_str = e.get("date", "")
        if not dt_str:
            continue
        try:
            dt_obj = datetime.fromisoformat(dt_str)
            if dt_obj.tzinfo is None:
                dt_obj = dt_obj.replace(tzinfo=timezone.utc)
            dt_rome = dt_obj.astimezone(rome_tz)
        except Exception:
            continue
        if dt_rome.date() != t_date:
            continue
        # Skip overnight pre-06:00 CET timestamps (previous US afternoon/evening speeches)
        if dt_rome.hour < 6:
            continue

        impact = str(e.get("impact", "Low"))
        if impact == "Holiday":
            continue
        # Priority scoring: lower is higher priority
        imp_score = impact_rank.get(impact, 3)
        if focus_upper == "EU":
            region_score = 0 if country in ("EUR", "GBP") else (1 if imp_score <= 1 else 2)
        else:
            region_score = 0 if country == "USD" else (1 if imp_score <= 1 else 2)

        tz_abbr = dt_rome.tzname() or "CET"
        timing_status = "GIÀ TRASCORSO" if (target_date is None and dt_rome <= now_rome) else "IN AGENDA"

        todays_events.append({
            "sort_key": (imp_score, region_score, dt_rome),
            "time_str": dt_rome.strftime("%H:%M"),
            "tz_abbr": tz_abbr,
            "timing_status": timing_status,
            "country": country,
            "impact": impact,
            "title": str(e.get("title", "")).strip(),
            "forecast": str(e.get("forecast", "") or "").strip(),
            "previous": str(e.get("previous", "") or "").strip(),
            "actual": str(e.get("actual", "") or "").strip(),
        })

    todays_events.sort(key=lambda x: x["sort_key"])
    selected = sorted(todays_events[:max_events], key=lambda x: x["time_str"])

    lines = []
    for ev in selected:
        details = []
        if ev["actual"]:
            details.append(f"uscito: {ev['actual']}")
        if ev["forecast"]:
            details.append(f"atteso: {ev['forecast']}")
        if ev["previous"]:
            details.append(f"prec: {ev['previous']}")
        det_str = f" ({', '.join(details)})" if details else ""
        lines.append(
            f"• {ev['time_str']} {ev['tz_abbr']} [{ev['timing_status']} | {ev['country']} | {ev['impact']}]: {ev['title']}{det_str}"
        )

    # Also check portfolio earnings today
    earnings_str = "Nessuna trimestrale del portafoglio prevista oggi."
    try:
        import market_calendar
        todays_earnings = market_calendar.get_earnings_for_session(t_date)
        if todays_earnings:
            earnings_str = "Trimestrali portafoglio oggi: " + ", ".join(
                f"{e['name']} ({e['ticker']})" for e in todays_earnings
            )
    except Exception:
        pass

    if not lines and earnings_str == "Nessuna trimestrale del portafoglio prevista oggi.":
        return ""

    header = f"CALENDARIO MACRO ODIERNO ({t_date.strftime('%d/%m/%Y')}, orari italiani CET/CEST):"
    body = "\n".join(lines) if lines else "• Nessun dato macro ad alto impatto schedulato per oggi su EUR/GBP/USD."
    return f"{header}\n{body}\n• {earnings_str}"


# ─────────────────────────────────────────────────────────────────────────────
# 3. Public Orchestrator
# ─────────────────────────────────────────────────────────────────────────────
def get_weekly_macro_poll() -> Dict[str, Any]:
    """
    Get the weekly economic calendar poll data using resilient multi-tier cascade:
      1. Gemini Live Search
      2. Direct JSON feed
      3. Dynamic rotating fallback
    """
    print("🗓️ Retrieving Economic Calendar for Monday Poll...")

    # Tier 1: Gemini Live Search
    poll = fetch_macro_calendar_gemini()
    if poll:
        return poll

    # Tier 2: Public JSON Feed
    poll = fetch_macro_calendar_feed()
    if poll:
        return poll

    # Tier 3: Curated Dynamic Fallback
    print("   ℹ️ Using curated rotating macro template fallback.")
    import random
    selected = random.choice(FALLBACK_MACRO_TEMPLATES)
    return _sanitize_macro_poll(selected)


if __name__ == "__main__":
    p = get_weekly_macro_poll()
    print("\n--- GENERATED MONDAY MACRO POLL ---")
    print("Title:", p["title"], f"({len(p['title'])} chars)")
    print("Options:")
    for i, o in enumerate(p["options"]):
        print(f"  [{i+1}] {o} ({len(o)} chars)")
    print("Tickers:", p["tickers"])
    print("\nMessage:\n" + p["message"])
