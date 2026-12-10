"""
Tavily Search & Live Ground Truth Verification Provider
======================================================
Queries Tavily Search API for real-time, verified financial news
to ground Gemini generation and Groq/Mistral compliance fact-checking.
"""

import os
import re
import time
import threading
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Optional, List, Dict, Any, Tuple

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


from concurrent.futures import ThreadPoolExecutor

TAVILY_API_URL = "https://api.tavily.com/search"

# Company name mapping for precise financial search
TICKER_NAME_MAP = {
    'TSM': 'Taiwan Semiconductor TSMC TSM',
    'CCJ': 'Cameco CCJ uranium',
    'NVDA': 'NVIDIA',
    'AMD': 'AMD Advanced Micro Devices semiconductor',
    'MSFT': 'Microsoft',
    'AMZN': 'Amazon',
    'PLTR': 'Palantir',
    'AVGO': 'Broadcom',
    'LLY': 'Eli Lilly',
    'ABBV': 'AbbVie',
    'ABT': 'Abbott Laboratories ABT',
    'NET': 'Cloudflare',
    'PYPL': 'PayPal',
    'ENEL': 'Enel',
    'ENI': 'Eni',
    'PRY': 'Prysmian',
    'VOW3': 'Volkswagen',
    'GLEN': 'Glencore',
    'AZN': 'AstraZeneca',
    'WDEF': 'WisdomTree Europe Defence ETF',
    'SX7PEX': 'European Banks ETF STOXX 600',
    'IQQL': 'iShares Listed Private Equity ETF',
    'PPFB': 'Physical Gold ETC',
    'IB01': 'Treasury Bond 0-1yr ETF',
    'ETOR': 'eToro Group',
    'MRVL': 'Marvell Technology',
    'HUM': 'Humana',
    'WMT': 'Walmart',
    '01211': 'BYD electric vehicles',
    '1211': 'BYD electric vehicles',
    '1919': 'COSCO Shipping Holdings',
    '2318': 'Ping An Insurance',
    'BESI': 'BE Semiconductor BESI',
    'TRIG': 'The Renewables Infrastructure Group TRIG',
    'ULVR': 'Unilever',
    'VOF': 'VinaCapital Vietnam',
    'INDO': 'Amundi MSCI Indonesia',
    'GOOG': 'Alphabet Google',
    'GOOGL': 'Alphabet Google',
    'IEUR': 'European equities STOXX Europe',
    'TRX': 'TRON TRX crypto',
}

# Sector / macro news queries for ETFs & ETCs so they get real daily market drivers
ETF_SECTOR_NEWS_QUERIES: Dict[str, str] = {
    'WDEF': 'European defence stocks Rheinmetall Leonardo BAE Systems news',
    'SX7PEX': 'European banks stocks UniCredit Intesa Santander ECB news',
    'PPFB': 'gold price spot bullion central banks news',
    'IQQL': 'Blackstone KKR Apollo private equity M&A IPO news',
    'INDO': 'Indonesia stock market Jakarta IDX economy nickel news',
    'VOF': 'Vietnam stock market economy FDI exports news',
    'IEUR': 'European stock market STOXX 600 equities earnings news',
    'IB01': 'US Treasury yields short term bonds Federal Reserve news',
}

NOISE_URL_PATTERNS: Tuple[str, ...] = (
    'finance.yahoo.com/quote/',
    'tavily.com/knowledge/',
    'news.ttg.ai',
    'brightanalyst.com',
    'finanznachrichten.de',
    'kalkine.co.uk',
    'simplywall.st',
    'tickeron.com',
    'stockanalysis.com/stocks/',
    'marketbeat.com/stocks/',
    'investing.com/equities/',
)

NOISE_TITLE_PATTERNS: Tuple[str, ...] = (
    'stock price, news, quote and history',
    'stock price, news, quote & history',
    'quote and history',
    'quote & history',
    'latest stock news & headlines',
    'stock news today:',
    'should you buy',
    'is it time to sell',
    'is it a buy',
    'stock price prediction',
    'prediction: this will be',
    'are you overpaying',
    'motley fool',
    'zacks rank',
    'zacks.com',
    '24/7 wall st',
    'trefis',
    'simply wall st',
    'technical analysis',
    'dividend history',
    'stocks to buy',
    'companies to know in 202',
    'why is it falling',
    'why is it rising',
)

TICKER_RELEVANCE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    'TSM': ('tsm', 'tsmc', 'taiwan semiconductor'),
    'CCJ': ('ccj', 'cameco', 'uranium', 'westinghouse'),
    'NVDA': ('nvda', 'nvidia', 'geforce', 'blackwell', 'rubin'),
    'AMD': ('amd', 'advanced micro devices', 'epyc', 'ryzen', 'instinct'),
    'MSFT': ('msft', 'microsoft', 'azure', 'copilot'),
    'AMZN': ('amzn', 'amazon', 'aws'),
    'PLTR': ('pltr', 'palantir'),
    'AVGO': ('avgo', 'broadcom', 'vmware'),
    'LLY': ('lly', 'eli lilly', 'lilly', 'tirzepatide', 'zepbound', 'mounjaro'),
    'ABBV': ('abbv', 'abbvie', 'skyrizi', 'rinvoq'),
    'ABT': ('abt', 'abbott', 'freestyle libre'),
    'ENEL': ('enel',),
    'ENI': ('eni', 'plenitude', 'enilive'),
    'PRY': ('pry', 'prysmian'),
    'VOW3': ('vow3', 'volkswagen', 'vw ', 'porsche', 'audi'),
    'GLEN': ('glen', 'glencore'),
    'AZN': ('azn', 'astrazeneca', 'tagrisso', 'enhertu'),
    'WDEF': ('wdef', 'defence', 'defense', 'rheinmetall', 'leonardo', 'bae systems', 'thales', 'saab', 'nato'),
    'SX7PEX': ('sx7pex', 'exv1', 'european bank', 'stoxx 600 banks', 'unicredit', 'intesa', 'santander', 'bnp paribas', 'ecb'),
    'IQQL': ('iqql', 'private equity', 'blackstone', 'kkr', 'apollo', 'carlyle'),
    'PPFB': ('ppfb', 'gold', 'bullion', 'precious metal', 'xau'),
    'IB01': ('ib01', 'treasury', 't-bill', 'bond yield', 'fed', 'federal reserve'),
    'ETOR': ('etor', 'etoro'),
    'MRVL': ('mrvl', 'marvell'),
    'HUM': ('hum', 'humana'),
    'WMT': ('wmt', 'walmart'),
    '01211': ('01211', '1211', 'byd'),
    '1211': ('01211', '1211', 'byd'),
    '1919': ('1919', 'cosco'),
    '2318': ('2318', 'ping an'),
    'BESI': ('besi', 'be semiconductor'),
    'TRIG': ('trig', 'renewables infrastructure', 'uk wind', 'offshore wind'),
    'ULVR': ('ulvr', 'unilever'),
    'VOF': ('vof', 'vinacapital', 'vietnam'),
    'INDO': ('indo', 'indonesia', 'jakarta', 'idx'),
    'GOOG': ('goog', 'googl', 'alphabet', 'google', 'youtube', 'waymo'),
    'GOOGL': ('goog', 'googl', 'alphabet', 'google', 'youtube', 'waymo'),
    'IEUR': ('ieur', 'stoxx 600', 'european stocks', 'european equities', 'euro stoxx'),
    'TRX': ('trx', 'tron', 'justin sun', 'usdt'),
}

CATALYST_SCORE_TERMS: Tuple[str, ...] = (
    'upgrade', 'downgrade', 'target', 'buy', 'overweight', 'outperform',
    'contract', 'deal', 'partnership', 'approval', 'fda', 'trial', 'phase',
    'revenue', 'sales', 'guidance', 'forecast', 'outlook', 'order', 'backlog',
    'buyback', 'dividend', 'list', 'nasdaq', 'launch', 'acqui', 'merger',
    'invest', 'rally', 'surge', 'jump', 'gain', 'drop', 'fall', 'slide',
    'earnings', 'results', 'quarter', 'q1', 'q2', 'q3', 'q4', 'chip', 'ai',
)

_RSS_PACING_LOCK = threading.Lock()
_LAST_RSS_CALL_TS = 0.0
_MIN_RSS_INTERVAL_SEC = 0.35


# Auto-load local .env if present
_env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
if os.path.exists(_env_path):
    try:
        with open(_env_path, "r", encoding="utf-8") as _f:
            for _line in _f:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _v = _line.split("=", 1)
                    os.environ.setdefault(_k.strip(), _v.strip())
    except Exception:
        pass

# Track exhausted keys (e.g. 432 usage limit or 401 invalid) with expiry
_EXHAUSTED_KEYS: Dict[str, float] = {}


def get_tavily_api_keys() -> List[str]:
    """
    Returns an ordered list of configured Tavily API keys (primary + secondaries/fallbacks).
    Supports:
      1. TAVILY_API_KEYS (comma-separated list)
      2. TAVILY_API_KEY (primary)
      3. TAVILY_API_KEY_SECONDARY, TAVILY_API_KEY_FALLBACK, TAVILY_API_KEY_2, etc.
    """
    keys: List[str] = []

    # 1. Comma-separated list
    raw_list = os.environ.get("TAVILY_API_KEYS", "")
    if raw_list:
        for k in raw_list.split(","):
            k_clean = k.strip()
            if k_clean and k_clean not in keys:
                keys.append(k_clean)

    # 2. Primary key
    primary = os.environ.get("TAVILY_API_KEY", "").strip()
    if primary and primary not in keys:
        keys.append(primary)

    # 3. Secondary and fallback environment variables
    fallback_env_vars = [
        "TAVILY_API_KEY_SECONDARY",
        "TAVILY_API_KEY_FALLBACK",
        "TAVILY_API_KEY_2",
        "TAVILY_API_KEY_BACKUP",
    ]
    for env_var in fallback_env_vars:
        val = os.environ.get(env_var, "").strip()
        if val and val not in keys:
            keys.append(val)

    # 4. Any other TAVILY_API_KEY_* variables
    for k, v in os.environ.items():
        if k.startswith("TAVILY_API_KEY_") and k not in fallback_env_vars:
            v_clean = v.strip()
            if v_clean and v_clean not in keys:
                keys.append(v_clean)

    return keys


def is_tavily_available() -> bool:
    """Check if at least one Tavily API key is configured."""
    return bool(get_tavily_api_keys()) and REQUESTS_AVAILABLE


def search_tavily(
    query: str,
    search_depth: str = "basic",
    topic: str = "news",
    days: int = 3,
    max_results: int = 2,
    api_key: Optional[str] = None,
    timeout: int = 8,
) -> Optional[List[Dict[str, Any]]]:
    """
    Executes a real-time web search via Tavily Search API with multi-key auto-failover.
    
    If the primary key hits quota limits (HTTP 432 / 429) or fails, it automatically
    fails over to the secondary key without interruption.
    
    Args:
        query: Search query (e.g. "Wall Street close today", "NVDA stock news")
        search_depth: "basic" or "advanced"
        topic: "news" or "general"
        days: Limit results to the last N days (default 3 for recent financial news)
        max_results: Max number of search results to return
        api_key: Optional API key override
        timeout: Request timeout in seconds
        
    Returns:
        List of dicts with title, url, content, published_date, or empty list on error.
    """
    if not REQUESTS_AVAILABLE:
        return []

    # Build candidate keys list
    if api_key:
        configured = [api_key]
        for k in get_tavily_api_keys():
            if k != api_key and k not in configured:
                configured.append(k)
    else:
        configured = get_tavily_api_keys()

    if not configured:
        return []

    now = time.time()
    # Order candidate keys: non-exhausted first, then exhausted
    active_keys = [k for k in configured if _EXHAUSTED_KEYS.get(k, 0) <= now]
    exhausted_keys = [k for k in configured if _EXHAUSTED_KEYS.get(k, 0) > now]
    ordered_keys = active_keys + exhausted_keys

    for idx, key in enumerate(ordered_keys):
        payload = {
            "api_key": key,
            "query": query,
            "search_depth": search_depth,
            "topic": topic,
            "days": days,
            "max_results": max_results,
        }

        key_masked = (key[:8] + "..." + key[-4:]) if len(key) > 12 else "***"
        try:
            t0 = time.time()
            resp = requests.post(TAVILY_API_URL, json=payload, timeout=timeout)
            elapsed = time.time() - t0

            if resp.status_code == 200:
                data = resp.json()
                results = data.get("results", [])
                key_info = f" (chiave {idx + 1}/{len(ordered_keys)}: {key_masked})" if len(ordered_keys) > 1 else ""
                print(f"   🌐 Tavily Live Search{key_info}: {len(results)} risultati in {elapsed:.2f}s per query: '{query[:45]}...'")
                return results
            elif resp.status_code in (429, 432, 401, 403):
                # Quota exceeded (432/429) or auth error (401/403)
                _EXHAUSTED_KEYS[key] = now + 3600  # 1 hour cooldown
                if idx < len(ordered_keys) - 1:
                    next_masked = (ordered_keys[idx + 1][:8] + "..." + ordered_keys[idx + 1][-4:]) if len(ordered_keys[idx + 1]) > 12 else "***"
                    print(f"   ⚠️ Tavily chiave {key_masked} esaurita/limitata (HTTP {resp.status_code}). Failover automatico su chiave successiva ({next_masked})...")
                    continue
                else:
                    print(f"   ⚠️ Tavily chiave {key_masked} esaurita (HTTP {resp.status_code}) e nessun'altra chiave di riserva disponibile.")
                    return []
            else:
                print(f"   ⚠️ Tavily Search returned HTTP {resp.status_code} ({key_masked}): {resp.text[:100]}")
                if idx < len(ordered_keys) - 1:
                    continue
                return []
        except Exception as exc:
            print(f"   ⚠️ Tavily Search exception con chiave {key_masked}: {exc}")
            if idx < len(ordered_keys) - 1:
                continue
            return []

    return []


_TAVILY_USAGE_URL = "https://api.tavily.com/usage"


def _mask_tavily_key(key: str) -> str:
    return (key[:8] + "..." + key[-4:]) if len(key) > 12 else "***"


def _resolve_tavily_env_names() -> Dict[str, str]:
    """Map configured Tavily API key values to their environment variable names."""
    mapping: Dict[str, str] = {}
    ordered_vars = [
        "TAVILY_API_KEY",
        "TAVILY_API_KEY_SECONDARY",
        "TAVILY_API_KEY_FALLBACK",
        "TAVILY_API_KEY_2",
        "TAVILY_API_KEY_BACKUP",
    ]
    for env_name in sorted(k for k in os.environ if k.startswith("TAVILY_API_KEY_")):
        if env_name not in ordered_vars:
            ordered_vars.append(env_name)

    for var in ordered_vars:
        val = (os.environ.get(var) or "").strip()
        if val and val not in mapping:
            mapping[val] = var
    return mapping


def inspect_tavily_accounts_usage(timeout: int = 10) -> List[Dict[str, Any]]:
    """
    Query GET https://api.tavily.com/usage (0 credits consumed) for every configured
    Tavily account (`TAVILY_API_KEY`, `TAVILY_API_KEY_SECONDARY`, etc.).

    Returns one structured dict per configured key in the same order as get_tavily_api_keys().
    Never exposes raw API keys.
    """
    keys = get_tavily_api_keys()
    if not keys or not REQUESTS_AVAILABLE:
        return []

    env_map = _resolve_tavily_env_names()
    now = time.time()
    accounts: List[Dict[str, Any]] = []

    for idx, key in enumerate(keys, start=1):
        env_name = env_map.get(key, f"TAVILY_API_KEYS #{idx}")
        masked = _mask_tavily_key(key)
        entry: Dict[str, Any] = {
            "index": idx,
            "env_var": env_name,
            "masked_key": masked,
            "status": "unknown",
            "latency_ms": 0,
            "plan": None,
            "usage": None,
            "limit": None,
            "remaining": None,
            "detail": "",
        }
        t0 = time.time()
        try:
            resp = requests.get(
                _TAVILY_USAGE_URL,
                headers={"Authorization": f"Bearer {key}"},
                timeout=timeout,
            )
            entry["latency_ms"] = round((time.time() - t0) * 1000)

            if resp.status_code == 200:
                data = resp.json() if resp.text else {}
                acct = data.get("account") or {}
                key_meta = data.get("key") or {}
                plan = acct.get("current_plan")
                usage = acct.get("plan_usage")
                limit = acct.get("plan_limit")
                if usage is None:
                    usage = key_meta.get("usage")
                if limit is None:
                    limit = key_meta.get("limit")

                entry["plan"] = plan
                entry["usage"] = usage
                entry["limit"] = limit

                if isinstance(usage, (int, float)) and isinstance(limit, (int, float)) and limit > 0:
                    remaining = max(0, int(limit) - int(usage))
                    entry["remaining"] = remaining
                    if int(usage) >= int(limit):
                        _EXHAUSTED_KEYS[key] = now + 3600
                        entry["status"] = "quota_exceeded"
                        entry["detail"] = f"Crediti esauriti ({int(usage)}/{int(limit)} usati, {plan or 'Plan'})"
                    else:
                        entry["status"] = "ok"
                        entry["detail"] = f"{int(usage)}/{int(limit)} usati ({remaining} rimanenti, {plan or 'Plan'})"
                else:
                    entry["status"] = "ok"
                    entry["detail"] = f"Attivo ({plan or 'Plan'}, usage={usage})"
            elif resp.status_code in (401, 403):
                _EXHAUSTED_KEYS[key] = now + 3600
                entry["status"] = "error"
                entry["detail"] = f"HTTP {resp.status_code} (Chiave non valida o revocata)"
            elif resp.status_code in (429, 432):
                _EXHAUSTED_KEYS[key] = now + 3600
                entry["status"] = "quota_exceeded"
                entry["detail"] = f"HTTP {resp.status_code} (Quota esaurita)"
            else:
                entry["status"] = "error"
                entry["detail"] = f"HTTP {resp.status_code}"
        except Exception as exc:
            entry["latency_ms"] = round((time.time() - t0) * 1000)
            entry["status"] = "error"
            entry["detail"] = str(exc)[:80]

        accounts.append(entry)

    return accounts


def filter_live_news_for_topic(
    live_news_context: str,
    topic_text: str,
    topic_type: str = "full_post",
) -> str:
    """
    Filters Tavily live news context according to the micro-topic type so that
    single-stock paragraphs do not get cross-contaminated by global macro headlines
    (e.g. a previous day's index drop being injected into an individual stock paragraph).
    """
    if not live_news_context:
        return ""
    if topic_type == "outlook":
        return ""
    if (
        topic_type not in ("stock_paragraph", "stock_bullet")
        or ("📊 NOTIZIE E DATI REALI PER $" not in live_news_context and "🌍 CONTESTO MACRO" not in live_news_context)
    ):
        return live_news_context

    import re
    raw_tags = re.findall(r'\$([A-Za-z0-9\-\.]+)', topic_text or "")
    target_bases = {t.split(".")[0].upper() for t in raw_tags if t}
    if not target_bases:
        # Also detect exchange-suffixed tickers when '$' was stripped (e.g. 01211.HK, 1919.HK, PRY.MI, VOW3.DE)
        suffixed = re.findall(r'\b([0-9]{4,5}\.HK|[A-Z0-9]{2,8}\.[A-Z]{1,4})\b', topic_text or "")
        for s_tok in suffixed:
            target_bases.add(s_tok.split(".")[0].upper())
    if "01211" in target_bases or "1211" in target_bases:
        target_bases.update({"01211", "1211"})
    if not target_bases:
        # Check plain uppercase ticker tokens or company names if $ was stripped
        for known_base, comp_desc in TICKER_NAME_MAP.items():
            first_word = comp_desc.split()[0] if comp_desc else ""
            if re.search(rf'\b{re.escape(known_base)}\b', topic_text or ""):
                target_bases.add(known_base)
            elif len(first_word) >= 4 and re.search(rf'\b{re.escape(first_word)}\b', topic_text or "", flags=re.IGNORECASE):
                target_bases.add(known_base)

    if not target_bases:
        return ""

    # Extract only matching "📊 NOTIZIE E DATI REALI PER $<TAG>" blocks
    blocks = re.split(r'(?=\n?📊 NOTIZIE E DATI REALI PER \$)', live_news_context)
    matched_blocks = []
    for blk in blocks:
        blk_strip = blk.strip()
        if not blk_strip.startswith("📊 NOTIZIE E DATI REALI PER $"):
            continue
        m = re.match(r'^📊 NOTIZIE E DATI REALI PER \$([A-Za-z0-9\-\.]+)', blk_strip)
        if m and m.group(1).split(".")[0].upper() in target_bases:
            matched_blocks.append(blk_strip)

    if not matched_blocks:
        return ""
    return "🏢 CATALIZZATORI E NOTIZIE SOCIETARIE SUL TITOLO IN ESAME:\n" + "\n\n".join(matched_blocks)


def _normalize_ticker_base(ticker: str) -> str:
    return (ticker or "").replace("$", "").strip().split(".")[0].upper()


def parse_article_age_hours(
    pub_raw: Optional[str],
    now_utc: Optional[datetime] = None,
) -> Optional[float]:
    """
    Parse ISO-8601 or RFC-2822 publication date and return age in hours relative to now_utc.
    Returns None if missing or unparseable.
    """
    if not pub_raw:
        return None
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    pub_str = str(pub_raw).strip()
    if not pub_str:
        return None

    dt: Optional[datetime] = None
    # Try ISO-8601 first
    try:
        iso_candidate = pub_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_candidate)
    except Exception:
        dt = None

    # Fallback: RFC-2822 (Google News RSS pubDate)
    if dt is None:
        try:
            dt = parsedate_to_datetime(pub_str)
        except Exception:
            dt = None

    # Fallback: extract bare YYYY-MM-DD
    if dt is None:
        m = re.search(r'(\d{4}-\d{2}-\d{2})', pub_str)
        if m:
            try:
                dt = datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except Exception:
                dt = None

    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return (now - dt).total_seconds() / 3600.0


def is_article_relevant_to_ticker(
    ticker: str,
    title: str,
    content: str = "",
) -> bool:
    """
    Verify that the headline (or ETF sector headline) genuinely pertains to the target ticker.
    Rejects cross-company noise such as 'Disco Corporation' returned under 'BESI.NV'.
    """
    base = _normalize_ticker_base(ticker)
    title_low = (title or "").lower()
    if not title_low:
        return False

    keywords = TICKER_RELEVANCE_KEYWORDS.get(base)
    if not keywords:
        comp = TICKER_NAME_MAP.get(base, base).lower()
        first_word = comp.split()[0] if comp else base.lower()
        keywords = tuple(k for k in (base.lower(), first_word) if len(k) >= 2)

    for kw in keywords:
        if len(kw) <= 3:
            if re.search(rf'\b{re.escape(kw)}\b', title_low):
                return True
        else:
            if kw in title_low:
                return True

    # For ETFs, allow strong keyword match in opening snippet if title is macro-themed
    if base in ETF_SECTOR_NEWS_QUERIES and content:
        head_low = content[:240].lower()
        for kw in keywords:
            if len(kw) > 3 and kw in head_low:
                return True

    return False


def score_fresh_news_article(
    ticker: str,
    article: Dict[str, Any],
    max_age_hours: float = 36.0,
    now_utc: Optional[datetime] = None,
    require_fresh: bool = True,
) -> Tuple[bool, float, Optional[float]]:
    """
    Evaluate an article for anti-noise quality, ticker relevance, and temporal freshness.
    Returns (is_valid, quality_score, age_hours).
    """
    title = (article.get("title") or "").strip()
    url = (article.get("url") or article.get("link") or "").strip()
    content = (article.get("content") or article.get("description") or "").strip()
    pub_raw = article.get("published_date") or article.get("pub_date")

    if not title:
        return False, 0.0, None

    url_low = url.lower()
    for pat in NOISE_URL_PATTERNS:
        if pat in url_low:
            return False, 0.0, None

    title_low = title.lower()
    for pat in NOISE_TITLE_PATTERNS:
        if pat in title_low:
            return False, 0.0, None

    age_h = parse_article_age_hours(pub_raw, now_utc=now_utc)
    if require_fresh:
        if age_h is None or age_h > max_age_hours or age_h < -6.0:
            return False, 0.0, age_h

    if not is_article_relevant_to_ticker(ticker, title, content):
        return False, 0.0, age_h

    score = 10.0
    if age_h is not None:
        if age_h <= 12.0:
            score += 8.0
        elif age_h <= 24.0:
            score += 5.0
        elif age_h <= 36.0:
            score += 2.0

    combined_low = f"{title_low} {content[:300].lower()}"
    catalyst_hits = sum(1 for term in CATALYST_SCORE_TERMS if term in combined_low)
    score += min(catalyst_hits * 1.5, 9.0)

    if len(content) >= 120:
        score += 1.5

    return True, score, age_h


def _strip_rss_html(raw: str) -> str:
    if not raw:
        return ""
    cleaned = re.sub(r"<[^>]+>", " ", raw)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def fetch_fresh_google_news_for_ticker(
    ticker: str,
    company_name: Optional[str] = None,
    max_age_hours: float = 36.0,
    max_results: int = 5,
    timeout: int = 6,
) -> List[Dict[str, Any]]:
    """
    Free news screener via Google News RSS.
    Returns fresh, relevant, anti-noise-filtered articles sorted by quality score descending.
    """
    global _LAST_RSS_CALL_TS
    clean_raw = (ticker or "").replace("$", "").strip().upper()
    base = _normalize_ticker_base(clean_raw)

    if base in ETF_SECTOR_NEWS_QUERIES:
        query = f"{ETF_SECTOR_NEWS_QUERIES[base]} when:2d"
    else:
        mapped_name = company_name or TICKER_NAME_MAP.get(base, clean_raw)
        short_name = (
            mapped_name.split(" Inc")[0]
            .split(" Corp")[0]
            .split(" S.p.A")[0]
            .split(" PLC")[0]
            .split(" AG")[0]
            .split(" UCITS")[0]
            .split(" Group")[0]
            .strip()
        )
        if short_name and short_name.upper() != base and len(short_name) >= 3:
            query = f'("{short_name}" OR "{base}") stock when:2d'
        else:
            query = f'"{base}" stock when:2d'

    encoded_query = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded_query}&hl=en-US&gl=US&ceid=US:en"

    with _RSS_PACING_LOCK:
        elapsed = time.time() - _LAST_RSS_CALL_TS
        if elapsed < _MIN_RSS_INTERVAL_SEC:
            time.sleep(_MIN_RSS_INTERVAL_SEC - elapsed)
        _LAST_RSS_CALL_TS = time.time()

    valid_articles: List[Dict[str, Any]] = []
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        for it in root.findall(".//item")[:15]:
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            pub_date = (it.findtext("pubDate") or "").strip()
            desc = _strip_rss_html(it.findtext("description") or "")
            candidate = {
                "title": title,
                "url": link,
                "published_date": pub_date,
                "content": desc,
                "source": "google_news_rss",
            }
            ok, sc, age_h = score_fresh_news_article(
                clean_raw or base,
                candidate,
                max_age_hours=max_age_hours,
                require_fresh=True,
            )
            if ok:
                candidate["score"] = sc
                candidate["age_hours"] = round(age_h, 1) if age_h is not None else None
                valid_articles.append(candidate)
    except Exception:
        return []

    valid_articles.sort(key=lambda a: (a.get("score", 0.0), -(a.get("age_hours") or 99.0)), reverse=True)
    return valid_articles[:max_results]


def filter_and_rank_news_results(
    ticker: str,
    results: Optional[List[Dict[str, Any]]],
    max_age_hours: float = 48.0,
    allow_undated_fallback: bool = False,
) -> List[Dict[str, Any]]:
    """
    Filter and rank Tavily or RSS results for a ticker by freshness, relevance, and anti-noise rules.
    """
    if not results:
        return []

    strict_valid: List[Dict[str, Any]] = []
    for r in results:
        if not isinstance(r, dict):
            continue
        ok, sc, age_h = score_fresh_news_article(
            ticker,
            r,
            max_age_hours=max_age_hours,
            require_fresh=True,
        )
        if ok:
            item = dict(r)
            item["score"] = sc
            item["age_hours"] = round(age_h, 1) if age_h is not None else None
            strict_valid.append(item)

    if strict_valid:
        strict_valid.sort(key=lambda a: a.get("score", 0.0), reverse=True)
        return strict_valid

    if allow_undated_fallback:
        soft_valid: List[Dict[str, Any]] = []
        for r in results:
            if not isinstance(r, dict):
                continue
            ok, sc, age_h = score_fresh_news_article(
                ticker,
                r,
                max_age_hours=max_age_hours,
                require_fresh=False,
            )
            if ok and (age_h is None or age_h <= max_age_hours):
                item = dict(r)
                item["score"] = sc
                soft_valid.append(item)
        soft_valid.sort(key=lambda a: a.get("score", 0.0), reverse=True)
        return soft_valid

    return []


def select_tickers_with_fresh_news(
    ordered_candidates: List[str],
    count: int,
    max_scan: int = 12,
    max_age_hours: float = 36.0,
    fallback_age_hours: float = 48.0,
    use_tavily_enrichment: bool = True,
) -> Tuple[List[str], Dict[str, List[Dict[str, Any]]]]:
    """
    Walk `ordered_candidates` in rotation priority order and select up to `count`
    tickers that have verified fresh daily news (using free Google News RSS screening first,
    then Tavily enrichment/fallback). Automatically skips silent holdings.
    Returns (selected_tickers, fresh_news_by_ticker).
    """
    if count <= 0 or not ordered_candidates:
        return [], {}

    selected: List[str] = []
    news_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
    fallback_pool: List[Tuple[str, List[Dict[str, Any]]]] = []
    tavily_ok = use_tavily_enrichment and is_tavily_available()

    def _build_tavily_query(sym: str) -> str:
        base = _normalize_ticker_base(sym)
        if base in ETF_SECTOR_NEWS_QUERIES:
            return ETF_SECTOR_NEWS_QUERIES[base]
        cname = TICKER_NAME_MAP.get(base, base)
        return f"{cname} stock latest news today" if base in cname else f"{cname} {base} stock news today"

    for cand in ordered_candidates[:max_scan]:
        if len(selected) >= count:
            break

        rss_articles = fetch_fresh_google_news_for_ticker(
            cand,
            max_age_hours=fallback_age_hours,
            max_results=4,
        )
        fresh_36 = [a for a in rss_articles if (a.get("age_hours") is not None and a["age_hours"] <= max_age_hours)]
        if fresh_36:
            selected.append(cand)
            news_by_ticker[cand] = fresh_36
            print(f"   📰 Fresh RSS hit for ${cand}: {fresh_36[0]['title'][:85]} ({fresh_36[0].get('age_hours')}h ago)")
            continue

        if rss_articles:
            fallback_pool.append((cand, rss_articles))
            continue

        # If RSS returned nothing, optionally probe Tavily for top candidates while still short
        if tavily_ok and len(fallback_pool) + len(selected) < count + 2:
            raw_t = search_tavily(query=_build_tavily_query(cand), topic="news", days=2, max_results=3)
            filtered_t = filter_and_rank_news_results(cand, raw_t, max_age_hours=max_age_hours)
            if filtered_t:
                selected.append(cand)
                news_by_ticker[cand] = filtered_t
                print(f"   🌐 Fresh Tavily hit for ${cand}: {filtered_t[0]['title'][:85]}")
                continue
            filtered_48 = filter_and_rank_news_results(cand, raw_t, max_age_hours=fallback_age_hours)
            if filtered_48:
                fallback_pool.append((cand, filtered_48))
                continue

        print(f"   ⏭️ Salto ${cand}: nessuna notizia fresca delle ultime {int(max_age_hours)}h, passo al successivo...")

    # Promote 36-48h fallback hits if fewer than `count` were found within 36h
    if len(selected) < count and fallback_pool:
        for cand, arts in fallback_pool:
            if cand not in selected:
                selected.append(cand)
                news_by_ticker[cand] = arts
                if len(selected) >= count:
                    break

    # Enrich selected RSS-only tickers with 1 targeted Tavily query each so LLM gets rich numeric facts
    if tavily_ok:
        for cand in selected:
            existing = news_by_ticker.get(cand, [])
            if any(a.get("source") != "google_news_rss" for a in existing):
                continue
            raw_t = search_tavily(query=_build_tavily_query(cand), topic="news", days=2, max_results=2)
            filtered_t = filter_and_rank_news_results(cand, raw_t, max_age_hours=fallback_age_hours)
            if filtered_t:
                seen_titles = {re.sub(r'[^a-z0-9]', '', (a.get("title") or "").lower()) for a in existing}
                merged = list(existing)
                for art in filtered_t:
                    norm_t = re.sub(r'[^a-z0-9]', '', (art.get("title") or "").lower())
                    if norm_t and norm_t not in seen_titles:
                        seen_titles.add(norm_t)
                        merged.append(art)
                news_by_ticker[cand] = merged[:4]

    # Final safety pad from rotation order only if portfolio-wide news is completely dry
    if len(selected) < count:
        for cand in ordered_candidates:
            if cand not in selected:
                selected.append(cand)
                if len(selected) >= count:
                    break

    return selected[:count], news_by_ticker


def _format_pub_date_label(pub_raw: Optional[str], today_iso: str, default_label: str = "Recente") -> str:
    """
    Formats article publication date and adds an explicit warning if the article
    is from a previous calendar day so LLMs/auditors never mistake stale price % moves for today's close.
    """
    if not pub_raw:
        return default_label
    pub_str = str(pub_raw).strip()
    # Try to parse YYYY-MM-DD or RFC-2822 / ISO date
    iso_match = None
    import re
    m = re.search(r'(\d{4}-\d{2}-\d{2})', pub_str)
    if m:
        iso_match = m.group(1)
    else:
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(pub_str)
            iso_match = dt.strftime("%Y-%m-%d")
        except Exception:
            iso_match = None

    if iso_match and iso_match < today_iso:
        return (
            f"DATA ARTICOLO PRECEDENTE: {iso_match} — NON È OGGI ({today_iso}): "
            f"usa SOLO fatti societari strutturali, IGNORA variazioni % di prezzo/indici di quella seduta!"
        )
    if iso_match == today_iso:
        return f"OGGI {iso_match}"
    return pub_str


def get_live_market_news_context(
    session_name: Optional[str] = None,
    tickers: Optional[List[str]] = None,
    max_results: int = 2,
    days: int = 3,
    pre_fetched_ticker_news: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> str:
    """
    Fetches real-time financial ground truth context from Tavily (+ pre-screened RSS)
    for injection into AI news prompts and fact-checker audits.

    Executes parallel queries:
    1. One macro session query (e.g. Wall Street open/close, European open)
    2. Targeted individual queries for up to 4 specific portfolio tickers (skipping
       tickers already enriched in `pre_fetched_ticker_news`) to fetch genuine catalysts.

    Returns:
        Clean formatted string with recent verified articles and snippets.
    """
    if not is_tavily_available() and not pre_fetched_ticker_news:
        return ""

    from datetime import datetime as _dt, timezone as _tz
    try:
        from zoneinfo import ZoneInfo as _ZI
        today_iso = _dt.now(_ZI("America/New_York")).strftime("%Y-%m-%d")
    except Exception:
        today_iso = _dt.now(_tz.utc).strftime("%Y-%m-%d")

    session_str = (session_name or "Wall Street market close").lower()
    is_long_horizon = ("monthly" in session_str or "weekly" in session_str)

    # 1. Determine macro query (use days=1 for close sessions to avoid yesterday's market crash/rally headlines)
    is_close_macro = False
    if "monthly" in session_str:
        try:
            import schedule_guard
            _, _, _, _, current_month = schedule_guard.get_monthly_recap_target_month()
        except Exception:
            current_month = _dt.now().strftime('%B %Y')
        macro_query = f"{current_month} stock market monthly recap Federal Reserve inflation ECB interest rates Wall Street"
        days = 30
    elif "open" in session_str and "eu" in session_str:
        macro_query = "European stock market open Stoxx 600 DAX today"
        days = 1
    elif "open" in session_str:
        macro_query = "Wall Street stock market opening futures today S&P 500"
        days = 1
    elif "close" in session_str:
        macro_query = "Wall Street stock market close today S&P 500 Nasdaq"
        days = 1
        is_close_macro = True
    elif "weekly" in session_str:
        macro_query = "weekly stock market recap Wall Street S&P 500"
        days = 5
    else:
        macro_query = "financial stock market news today Wall Street"
        days = 2

    # Map pre-fetched news by base ticker
    pre_map: Dict[str, List[Dict[str, Any]]] = {}
    if pre_fetched_ticker_news:
        for k, v in pre_fetched_ticker_news.items():
            if v:
                pre_map[_normalize_ticker_base(k)] = list(v)

    # 2. Build list of queries to run in parallel (skip Tavily ticker calls if already pre-fetched)
    tavily_ready = is_tavily_available()
    search_tasks = [("macro", macro_query, days, 2)] if tavily_ready else []

    ticker_days = 2 if not is_long_horizon else min(days, 7)
    clean_tickers = []
    clean_to_raw: Dict[str, str] = {}
    for t in (tickers or [])[:4]:
        raw_t = t.replace("$", "").strip().upper()
        clean_t = raw_t.split(".")[0].upper()
        if clean_t not in clean_tickers:
            clean_tickers.append(clean_t)
            clean_to_raw[clean_t] = raw_t
            if clean_t not in pre_map and tavily_ready:
                if clean_t in ETF_SECTOR_NEWS_QUERIES:
                    t_query = ETF_SECTOR_NEWS_QUERIES[clean_t]
                else:
                    company_name = TICKER_NAME_MAP.get(clean_t, clean_t)
                    # Prioritize live breaking news of the day (contracts, deals, ratings, catalysts)
                    t_query = f"{company_name} stock latest news today" if clean_t in company_name else f"{company_name} {clean_t} stock news today"
                search_tasks.append((clean_t, t_query, ticker_days, max_results))

    def _execute_search(task):
        tag, query, d, m = task
        res = search_tavily(query=query, topic="news", days=d, max_results=m)
        if not res and tag == "macro" and d == 1:
            res = search_tavily(query=query, topic="news", days=2, max_results=m)
        return tag, res

    task_results: List[Tuple[str, Optional[List[Dict[str, Any]]]]] = []
    if search_tasks:
        try:
            with ThreadPoolExecutor(max_workers=min(5, len(search_tasks))) as executor:
                task_results = list(executor.map(_execute_search, search_tasks))
        except Exception as e:
            print(f"   ⚠️ Parallel Tavily search failed: {e}")
            task_results = []

    macro_items = []
    ticker_results_map: Dict[str, List[Dict[str, Any]]] = dict(pre_map)

    for tag, results in task_results:
        if not results:
            continue
        if tag == "macro":
            for r in results:
                title = r.get("title", "News")
                content = r.get("content", "").strip().replace("\n", " ")
                pub_raw = r.get("published_date")
                # On daily close sessions, skip macro index articles explicitly dated from previous days
                # so yesterday's Wall Street close never masquerades as today's session!
                pub_label = _format_pub_date_label(pub_raw, today_iso, default_label="Oggi")
                if is_close_macro and "DATA ARTICOLO PRECEDENTE:" in pub_label:
                    continue
                url = r.get("url", "")
                source_str = f" ({url})" if url else ""
                snippet = content[:250] + "..." if len(content) > 250 else content
                macro_items.append(f"• [{pub_label}] {title}{source_str}\n  Sintesi: {snippet}")
        else:
            max_age = 168.0 if is_long_horizon else 48.0
            filtered = filter_and_rank_news_results(tag, results, max_age_hours=max_age)
            if filtered:
                ticker_results_map[tag] = filtered
            elif not any(r.get("published_date") for r in results if isinstance(r, dict)):
                # Preserve backward compatibility for synthetic/mocked calls without published_date
                clean_fallback = [
                    r for r in results
                    if isinstance(r, dict)
                    and not any(p in (r.get("url") or "").lower() for p in NOISE_URL_PATTERNS)
                    and not any(p in (r.get("title") or "").lower() for p in NOISE_TITLE_PATTERNS)
                ]
                if clean_fallback:
                    ticker_results_map[tag] = clean_fallback

    ticker_items = []
    for clean_t in clean_tickers:
        results = ticker_results_map.get(clean_t)
        if not results:
            continue
        company_name = TICKER_NAME_MAP.get(clean_t, clean_t)
        display_tag = clean_to_raw.get(clean_t, clean_t)
        sub_items = [f"\n📊 NOTIZIE E DATI REALI PER ${display_tag} ({company_name}):"]
        for r in results[:3]:
            title = r.get("title", "News")
            content = r.get("content", "").strip().replace("\n", " ")
            pub_label = _format_pub_date_label(r.get("published_date"), today_iso, default_label="Recente")
            url = r.get("url", "")
            source_str = f" ({url})" if url else ""
            snippet = content[:280] + "..." if len(content) > 280 else content
            sub_items.append(f"• [{pub_label}] {title}{source_str}\n  Fatto/Dato concreto: {snippet}")
        ticker_items.append("\n".join(sub_items))

    output_sections = []
    if macro_items:
        output_sections.append(
            "🌍 CONTESTO MACRO E APERTURA/CHIUSURA MERCATI (solo per contesto qualitativo; per i numeri % di chiusura valgono SOLO i Ground Truth Yahoo Finance):\n"
            + "\n".join(macro_items)
        )
    if ticker_items:
        output_sections.append(
            "🏢 CATALIZZATORI E NOTIZIE SOCIETARIE SUI NOSTRI TITOLI (solo per catalizzatori qualitativi; per la variazione % odierna del titolo vale SOLO il Ground Truth Yahoo Finance):\n"
            + "\n".join(ticker_items)
        )

    return "\n\n".join(output_sections)
