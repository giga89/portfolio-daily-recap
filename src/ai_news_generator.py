#!/usr/bin/env python3
"""
AI News Generator
Generates market news recap using Google Gemini API
"""

import os
import json
import time
import re
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple
try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False
    print("⚠️  google-genai not installed, AI news generation will be disabled")

from config import PORTFOLIO_TICKERS

# Import Gist storage module
try:
    from gist_storage import load_data, save_data, load_recap_history, save_to_history
    GIST_STORAGE_AVAILABLE = True
except ImportError:
    GIST_STORAGE_AVAILABLE = False
    print("⚠️  gist_storage module not available, using fallback")

# Import API usage tracker
try:
    from api_usage_tracker import log_api_request, save_usage_report
    API_TRACKER_AVAILABLE = True
except ImportError:
    API_TRACKER_AVAILABLE = False
    print("⚠️  api_usage_tracker module not available, usage tracking disabled")

# Maximum number of $ tags per post
MAX_TAGS_PER_POST = 4

# Default Gemini models imported cleanly from centralized cascade (verified Free Tier order).
try:
    from ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options
except ImportError:
    try:
        from src.ai_model_cascade import DEFAULT_GEMINI_MODELS, build_http_options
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
        def build_http_options(types_module, timeout_seconds=55.0, api_version="v1beta"):
            if types_module is None or not hasattr(types_module, "HttpOptions"):
                return None
            ms = int(max(1000, round(float(timeout_seconds) * 1000)))
            try:
                return types_module.HttpOptions(timeout=ms, api_version=api_version)
            except TypeError:
                return types_module.HttpOptions(timeout=ms)



def _get_external_fallback_models():
    """Return synchronized (groq_models, mistral_models) lists without duplicating definitions."""
    try:
        from independent_fact_checker import GROQ_MODELS, MISTRAL_MODELS
        return list(GROQ_MODELS), list(MISTRAL_MODELS[:3])
    except ImportError:
        try:
            from src.independent_fact_checker import GROQ_MODELS, MISTRAL_MODELS
            return list(GROQ_MODELS), list(MISTRAL_MODELS[:3])
        except ImportError:
            return (
                ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
                ["ministral-14b-latest", "ministral-8b-latest", "codestral-latest"],
            )


def _throttle_request(delay: float = 2.0):
    """Sleep briefly between API requests to avoid breaching RPM limits on Free Tier."""
    time.sleep(delay)

# Valid eToro symbols for tagging (only use these in posts)
# These are confirmed to exist on eToro platform
# Exclude Russian stocks (sanctioned/untradeable) and purged/closed assets
_EXCLUDED_FROM_TAGS = {'MNODL.L', 'NVTKL.L', 'ANT.24-7', 'ANT', 'MELI', 'WCLD.L', 'WCLD'}
ETORO_VALID_SYMBOLS = [t for t in PORTFOLIO_TICKERS.keys() if t not in _EXCLUDED_FROM_TAGS]


def _get_all_portfolio_tags():
    """Get all valid portfolio ticker tags for eToro"""
    # Map to eToro symbols (keys of PORTFOLIO_TICKERS), excluding Russian stocks
    return [t for t in PORTFOLIO_TICKERS.keys() if t not in _EXCLUDED_FROM_TAGS]


HEAVY_ANCHOR_TICKERS = {
    "SPX500", "NSDQ100", "GER40",
    "NVDA", "AMD", "PLTR", "MSFT", "AMZN", "TSM", "GOOG", "GOOGL",
    "BTC", "ETH", "SOL", "CCJ", "LLY", "PRYMI", "ENIMI"
}


def _get_ticker_engagement_scores() -> dict[str, float]:
    """
    Computes community engagement scores (likes + comments) for each portfolio ticker
    based on historical eToro post metrics from data/post_analytics.json.
    Heavy anchor tickers receive a baseline bonus to ensure strong visibility.
    """
    scores = {}
    for anchor in HEAVY_ANCHOR_TICKERS:
        clean_a = anchor.replace(".", "").upper()
        scores[clean_a] = 15.0

    try:
        analytics_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "post_analytics.json")
        if os.path.exists(analytics_file):
            with open(analytics_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            for p in data.get("posts", []):
                likes = p.get("likes", 0)
                comments = p.get("comments", 0) or p.get("comments_count", 0)
                weight = likes * 1.5 + comments * 2.0
                post_tickers = list(p.get("tickers", []))
                if not post_tickers:
                    text = (p.get("title", "") or "") + " " + (p.get("content", "") or "")
                    post_tickers = re.findall(r'\$([A-Z0-9]+(?:\.[A-Z0-9]+)?)', text)
                for t in post_tickers:
                    clean_t = t.replace(".", "").upper()
                    scores[clean_t] = scores.get(clean_t, 0.0) + weight
    except Exception:
        pass
    return scores


def _sort_by_recency_and_engagement(pool, used_tags, engagement_scores=None, prefer_engagement=False):
    """
    Sorts a candidate pool so that least recently used items come first.
    For items with equal recency (e.g. both never used), prefer_engagement=True
    breaks ties using highest engagement score.
    """
    engagement_scores = engagement_scores or {}
    
    last_seen = {}
    for idx, tag in enumerate(used_tags):
        clean = tag.replace('.', '').upper()
        last_seen[tag] = idx
        last_seen[clean] = idx
        
    def sort_key(tag):
        clean = tag.replace('.', '').upper()
        idx = max(last_seen.get(tag, -1), last_seen.get(clean, -1))
        score = engagement_scores.get(clean, 0.0)
        if prefer_engagement:
            return (0 if idx == -1 else 1, idx, -score)
        else:
            return (0 if idx == -1 else 1, idx, 0)

    return sorted(pool, key=sort_key)


def _select_tags_for_rotation(max_tags=MAX_TAGS_PER_POST, excluded_tags=None, allowed_tickers=None):
    """
    Select tags for the current post balancing audience favorites (high-engagement likes/comments)
    and niche/diversified holdings, ensuring fair rotation across all portfolio assets.
    
    Args:
        max_tags: Maximum number of tags to select
        excluded_tags: List of tags to exclude (e.g. already used in this post)
        allowed_tickers: Optional list of tickers to restrict the selection to
    
    Returns:
        List of selected tag strings (without '$')
    """
    engagement_scores = _get_ticker_engagement_scores()
    
    if allowed_tickers:
        all_tags = [t for t in _get_all_portfolio_tags() if t in allowed_tickers or t.replace('.', '') in [a.replace('.', '') for a in allowed_tickers]]
    else:
        all_tags = _get_all_portfolio_tags()
    
    # Exclude tags already used in this post
    if excluded_tags:
        excluded_normalized = [t.replace('.', '').upper() for t in excluded_tags]
        all_tags = [t for t in all_tags if t.replace('.', '').upper() not in excluded_normalized]
    
    if max_tags <= 0 or not all_tags:
        return []

    try:
        data = load_data()
        used_tags = data.get('used_tags', [])

        # Partition available tags into High-Engagement (community favorites) and Niche holdings
        sorted_by_engagement = sorted(
            all_tags,
            key=lambda tag: engagement_scores.get(tag.replace('.', '').upper(), 0.0),
            reverse=True
        )

        # High-interest pool: top 50% of available tags (at least 2 if available)
        split_idx = max(2, len(sorted_by_engagement) // 2) if len(sorted_by_engagement) >= 4 else len(sorted_by_engagement)
        high_pool = sorted_by_engagement[:split_idx]
        niche_pool = sorted_by_engagement[split_idx:] if len(sorted_by_engagement) > split_idx else []

        # Determine slot allocation:
        # If max_tags >= 3 and niche_pool exists: allocate (max_tags - 1) high-interest + 1 niche holding
        # If max_tags == 2 and niche_pool exists: 1 high-interest + 1 niche holding
        # Otherwise: all from high_pool
        if niche_pool and max_tags >= 3:
            high_quota = max_tags - 1
            niche_quota = 1
        elif niche_pool and max_tags == 2:
            high_quota = 1
            niche_quota = 1
        else:
            high_quota = max_tags
            niche_quota = 0

        # 1. Select high-interest candidates using recency + engagement preference
        ordered_high = _sort_by_recency_and_engagement(high_pool, used_tags, engagement_scores, prefer_engagement=True)
        selected_high = ordered_high[:high_quota]

        # 2. Select niche candidates using recency (ensures every niche holding rotates through)
        selected_niche = []
        if niche_quota > 0 and niche_pool:
            candidates_niche = [t for t in niche_pool if t not in selected_high]
            ordered_niche = _sort_by_recency_and_engagement(candidates_niche, used_tags, engagement_scores, prefer_engagement=False)
            selected_niche = ordered_niche[:niche_quota]

        selected = selected_high + selected_niche

        # 3. Safety fill if still short of max_tags
        if len(selected) < max_tags:
            pool_filler = [t for t in all_tags if t not in selected]
            selected.extend(pool_filler[:max_tags - len(selected)])

        # Update used-tags rotation history (keep last 2 full rounds)
        new_used = used_tags + selected
        max_history = len(all_tags) * 2
        if len(new_used) > max_history:
            new_used = new_used[-max_history:]
        data['used_tags'] = new_used
        save_data(data)

        return selected

    except Exception as e:
        print(f"Error in tag rotation: {e}")
        return all_tags[:max_tags]


def _get_ordered_rotation_pools(allowed_tickers, excluded_tags=None, min_favorites_split=2):
    """
    Returns (ordered_high, ordered_niche) lists sorted by recency & community engagement.
    """
    engagement_scores = _get_ticker_engagement_scores()

    if allowed_tickers:
        allowed_norm = {a.replace('.', '').upper() for a in allowed_tickers}
        all_tags = [t for t in _get_all_portfolio_tags() if t in allowed_tickers or t.replace('.', '').upper() in allowed_norm]
    else:
        all_tags = _get_all_portfolio_tags()

    if excluded_tags:
        excluded_norm = {t.replace('.', '').upper() for t in excluded_tags}
        all_tags = [t for t in all_tags if t.replace('.', '').upper() not in excluded_norm]

    try:
        data = load_data()
        used_tags = data.get('used_tags', [])
    except Exception:
        used_tags = []

    sorted_by_engagement = sorted(
        all_tags,
        key=lambda tag: engagement_scores.get(tag.replace('.', '').upper(), 0.0),
        reverse=True,
    )

    split_idx = max(min_favorites_split, len(sorted_by_engagement) // 2) if len(sorted_by_engagement) >= 4 else len(sorted_by_engagement)
    high_pool = sorted_by_engagement[:split_idx]
    niche_pool = sorted_by_engagement[split_idx:] if len(sorted_by_engagement) > split_idx else []

    ordered_high = _sort_by_recency_and_engagement(high_pool, used_tags, engagement_scores, prefer_engagement=True)
    candidates_niche = list(niche_pool) if niche_pool else list(all_tags)
    ordered_niche = _sort_by_recency_and_engagement(candidates_niche, used_tags, engagement_scores, prefer_engagement=False)
    return ordered_high, ordered_niche


def _select_rotation_favorites_and_niche(allowed_tickers, excluded_tags=None, count_favorites=2, count_niche=1):
    """
    Selects `count_favorites` from community favorites (top 50% engagement score)
    and `count_niche` from niche holdings for a specific regional ticker pool.
    Takes rotation history into account so all assets cycle through.
    """
    ordered_high, ordered_niche = _get_ordered_rotation_pools(
        allowed_tickers,
        excluded_tags=excluded_tags,
        min_favorites_split=count_favorites,
    )
    selected_favorites = ordered_high[:count_favorites]
    filtered_niche = [t for t in ordered_niche if t not in selected_favorites]
    if not filtered_niche:
        filtered_niche = [t for t in ordered_high if t not in selected_favorites]
    selected_niche = filtered_niche[:count_niche]

    return selected_favorites, selected_niche


def _get_top_gainers_with_news(
    stock_data: dict = None,
    count: int = 4,
    max_check: int = 12,
    preferred_tickers: list = None,
) -> list[dict]:
    """
    Selects up to `count` portfolio holdings with the largest positive daily movement.
    When `preferred_tickers` is provided (e.g. US_TICKERS in US_CLOSE), prioritizes
    those holdings first (positive movers descending, then remaining preferred movers)
    before falling back to other regions.
    For each candidate, queries Tavily search or company metadata for verified news/catalysts.
    If no news or catalyst is found for a candidate, skips to the next gainer (user requirement).
    """
    from config import PORTFOLIO_TICKERS, EMOJI_MAP
    from portfolio_manager import PORTFOLIO_ASSETS_METADATA
    
    candidates = []
    pref_set = set()
    if preferred_tickers:
        pref_set = {t.upper() for t in preferred_tickers} | {t.split('.')[0].upper() for t in preferred_tickers}
    
    if stock_data:
        excluded_gainers = _EXCLUDED_FROM_TAGS | {'IB01.L', 'XEON.DE', 'SPCX.RTH', 'MAU.PA', 'MELI', 'WCLD.L', 'WCLD'}
        pref_positive = []
        pref_other = []
        positive_candidates = []
        other_candidates = []
        for sym, data in stock_data.items():
            if sym in excluded_gainers:
                continue
            if not data.get('has_traded_today', True):
                continue
            d_chg = data.get('daily_change', 0.0)
            if isinstance(d_chg, (int, float)) and abs(d_chg) > 1e-4:
                entry = {
                    'ticker': sym,
                    'daily_change': float(d_chg),
                    'company_name': data.get('company_name', sym),
                    'emoji': EMOJI_MAP.get(sym, '📊')
                }
                is_pref = bool(pref_set) and (sym.upper() in pref_set or sym.split('.')[0].upper() in pref_set)
                if is_pref:
                    if float(d_chg) > 0:
                        pref_positive.append(entry)
                    else:
                        pref_other.append(entry)
                else:
                    if float(d_chg) > 0:
                        positive_candidates.append(entry)
                    else:
                        other_candidates.append(entry)
        pref_positive.sort(key=lambda x: x['daily_change'], reverse=True)
        pref_other.sort(key=lambda x: x['daily_change'], reverse=True)
        positive_candidates.sort(key=lambda x: x['daily_change'], reverse=True)
        other_candidates.sort(key=lambda x: x['daily_change'], reverse=True)
        if pref_set and (pref_positive or pref_other):
            pref_pool = pref_positive if len(pref_positive) >= count else (pref_positive + pref_other)
            fallback_pool = positive_candidates if len(positive_candidates) >= count else (positive_candidates + other_candidates)
            candidates = pref_pool + fallback_pool
        else:
            candidates = positive_candidates if len(positive_candidates) >= count else (positive_candidates + other_candidates)
    
    # Fallback to key portfolio movers if stock_data is empty or simulated
    if not candidates:
        default_order = ['MRVL', 'PRY.MI', 'WDEF.L', 'ENEL.MI', '1919.HK', 'NVDA', 'TSM', 'CCJ', 'PLTR', 'AZN.L']
        candidates = [
            {
                'ticker': sym,
                'daily_change': 3.6 - (0.3 * idx),
                'company_name': PORTFOLIO_TICKERS.get(sym, (sym, sym))[1] if sym in PORTFOLIO_TICKERS else sym,
                'emoji': EMOJI_MAP.get(sym, '📊')
            }
            for idx, sym in enumerate(default_order)
        ]
        candidates.sort(key=lambda x: x['daily_change'], reverse=True)

    verified_gainers = []
    fallback_48h_gainers = []

    try:
        from tavily_search import (
            search_tavily,
            TICKER_NAME_MAP,
            ETF_SECTOR_NEWS_QUERIES,
            is_tavily_available,
            fetch_fresh_google_news_for_ticker,
            filter_and_rank_news_results,
        )
        tavily_ok = is_tavily_available()
        news_helpers_ok = True
    except ImportError:
        tavily_ok = False
        news_helpers_ok = False

    for cand in candidates[:max_check]:
        sym = cand['ticker']
        clean_sym = sym.replace('$', '').strip().split('.')[0].upper()
        comp_name = cand.get('company_name') or sym

        fresh_articles = []
        fallback_articles = []

        if news_helpers_ok:
            # 1. Free fresh screening via Google News RSS (0 Tavily credits)
            rss_hits = fetch_fresh_google_news_for_ticker(
                sym,
                company_name=comp_name,
                max_age_hours=48.0,
                max_results=3,
            )
            fresh_articles = [a for a in rss_hits if (a.get('age_hours') is not None and a['age_hours'] <= 36.0)]
            if not fresh_articles and rss_hits:
                fallback_articles = rss_hits

            # 2. Enrich or check Tavily (strictly filtered for freshness, relevance, anti-noise)
            if tavily_ok and (not fresh_articles or len(fresh_articles[0].get('content', '')) < 80):
                try:
                    if clean_sym in ETF_SECTOR_NEWS_QUERIES:
                        query = ETF_SECTOR_NEWS_QUERIES[clean_sym]
                    else:
                        search_term = TICKER_NAME_MAP.get(clean_sym, comp_name)
                        query = f"{search_term} stock latest news catalyst today"
                    raw_res = search_tavily(query=query, topic="news", days=2, max_results=3)
                    t_fresh_36 = filter_and_rank_news_results(sym, raw_res, max_age_hours=36.0)
                    t_fresh_48 = filter_and_rank_news_results(sym, raw_res, max_age_hours=48.0) if not t_fresh_36 else t_fresh_36
                    if t_fresh_36:
                        fresh_articles = t_fresh_36 + [a for a in fresh_articles if a.get('title') != t_fresh_36[0].get('title')]
                    elif t_fresh_48 and not fallback_articles:
                        fallback_articles = t_fresh_48
                except Exception as e:
                    print(f"   ⚠️ Tavily check error for {sym}: {e}")

        if fresh_articles:
            best_r = fresh_articles[0]
            content = (best_r.get("content") or "").strip().replace("\n", " ")
            title = best_r.get("title", "")
            pub_date = str(best_r.get("published_date", ""))[:16]
            date_tag = f" [Fonte: {pub_date}]" if pub_date else ""
            cand['news_snippet'] = f"Notizia fresca del giorno{date_tag}: {title}. Sintesi: {content[:260]}"
            cand['fresh_articles'] = fresh_articles[:3]
            verified_gainers.append(cand)
            print(f"   ✅ Top Gainer {len(verified_gainers)}/{count}: ${sym} ({cand['daily_change']:+.2f}%) con notizia FRESCA verificata.")
            if len(verified_gainers) >= count:
                break
        elif fallback_articles:
            best_r = fallback_articles[0]
            content = (best_r.get("content") or "").strip().replace("\n", " ")
            title = best_r.get("title", "")
            pub_date = str(best_r.get("published_date", ""))[:16]
            date_tag = f" [Fonte: {pub_date}]" if pub_date else ""
            cand['news_snippet'] = f"Notizia recente{date_tag}: {title}. Sintesi: {content[:260]}"
            cand['fresh_articles'] = fallback_articles[:3]
            fallback_48h_gainers.append(cand)
            print(f"   🕒 Candidato ${sym} ({cand['daily_change']:+.2f}%) con notizia 36-48h, tengo come riserva.")
        else:
            print(f"   ⏭️ Salto ${sym} ({cand['daily_change']:+.2f}%): nessuna notizia fresca del giorno trovata, passo al successivo...")

    # Promote 36-48h news gainers if < count strict 36h gainers found
    if len(verified_gainers) < count and fallback_48h_gainers:
        for cand in fallback_48h_gainers:
            if cand not in verified_gainers:
                verified_gainers.append(cand)
                if len(verified_gainers) >= count:
                    break

    # Final safety fill if portfolio-wide fresh news is dry: mark explicit no-news fallback
    # (never inject stale static upside_catalysts disguised as daily news)
    if len(verified_gainers) < count:
        for cand in candidates:
            if cand not in verified_gainers:
                cand['is_fallback_no_news'] = True
                cand['news_snippet'] = (
                    "Nessuna news societaria breaking nelle ultime 36h: spiega il movimento odierno "
                    "attraverso il contesto di settore, flussi di mercato e variazione % certificata senza inventare notizie."
                )
                verified_gainers.append(cand)
                if len(verified_gainers) >= count:
                    break

    return verified_gainers[:count]


def _is_valid_ticker(tag):
    """Check if a tag looks like a valid stock/index ticker after normalization"""
    tag_upper = tag.upper()
    if not (1 <= len(tag_upper) <= 10):
        return False
    # Must be uppercase alphanumeric, dots, or hyphens
    return bool(re.match(r'^[A-Z0-9\-\.]+$', tag_upper))


def _limit_tags_in_text(text, allowed_tags, max_tags=MAX_TAGS_PER_POST, preferred_tags=None):
    """
    Ensure text has at most max_tags $ symbols, and only uses allowed tags.
    If preferred_tags is given, reserves slots for those tags present in text
    so upstream index tags never displace selected portfolio holdings.
    Allows at most 1 dynamic trending stock/index tag not in allowed_tags,
    as long as it looks like a valid ticker and fits in the total tag budget.
    Preserves currency amounts like $100, $5.000 untouched.
    """
    tag_pattern = r'\$([A-Za-z0-9\-\.]+)'
    alias_norm_map = {
        "1211HK": "01211.HK",
        "BESI": "BESI.NV",
        "GOOGL": "GOOG",
        "ABT": "ABT.US",
    }

    def _resolve_allowed(raw_body):
        norm = raw_body.replace('.', '').replace('-', '').upper()
        canon_alias = alias_norm_map.get(norm)
        if canon_alias:
            canon_norm = canon_alias.replace('.', '').replace('-', '').upper()
            for t in allowed_tags:
                if t.replace('.', '').replace('-', '').upper() == canon_norm:
                    return t
        for t in allowed_tags:
            if t.replace('.', '').replace('-', '').upper() == norm:
                return t
        return None

    reserved_tags = None
    if preferred_tags:
        present_canon = []
        for raw_m in re.findall(tag_pattern, text):
            body = raw_m.rstrip('.,:;!?')
            if not body or re.match(r'^\d+(?:[.,]\d+)*$', body):
                continue
            matched = _resolve_allowed(body)
            key = matched if matched else body.upper()
            if key not in present_canon:
                present_canon.append(key)
        pref_canon = []
        for p in preferred_tags:
            p_clean = str(p).lstrip("$").strip()
            matched_p = _resolve_allowed(p_clean)
            p_key = matched_p if matched_p else p_clean.upper()
            if p_key and p_key not in pref_canon:
                pref_canon.append(p_key)
        reserved_tags = set([t for t in pref_canon if t in present_canon][:max_tags])

    tags_found = []
    trending_found = False

    def tag_replacer(match):
        nonlocal trending_found
        raw_full = match.group(1)
        tag = raw_full.rstrip('.,:;!?')
        trail = raw_full[len(tag):]
        # Skip pure numerical / currency values (e.g. $100, $5.000)
        if not tag or re.match(r'^\d+(?:[.,]\d+)*$', tag):
            return match.group(0)

        matched_portfolio_tag = _resolve_allowed(tag)
        if matched_portfolio_tag:
            if matched_portfolio_tag in tags_found:
                return f'{matched_portfolio_tag}{trail}'
            if reserved_tags is not None and matched_portfolio_tag not in reserved_tags:
                non_reserved_budget = max(0, max_tags - len(reserved_tags))
                used_non_reserved = sum(1 for x in tags_found if x not in reserved_tags)
                if used_non_reserved >= non_reserved_budget:
                    return f'{matched_portfolio_tag}{trail}'
            if len(tags_found) < max_tags:
                tags_found.append(matched_portfolio_tag)
                return f' ${matched_portfolio_tag}{trail} '
            return f'{matched_portfolio_tag}{trail}'

        # 2. Check if it's a valid trending index/stock tag (allow at most 1)
        if not trending_found and _is_valid_ticker(tag):
            tag_upper = tag.upper()
            if reserved_tags is not None and tag_upper not in reserved_tags:
                non_reserved_budget = max(0, max_tags - len(reserved_tags))
                used_non_reserved = sum(1 for x in tags_found if x not in reserved_tags)
                if used_non_reserved >= non_reserved_budget:
                    return f'{tag_upper}{trail}'
            if tag_upper not in tags_found and len(tags_found) < max_tags:
                tags_found.append(tag_upper)
                trending_found = True
                return f' ${tag_upper}{trail} '
            return f'{tag_upper}{trail}'

        return f'{tag}{trail}'

    result = re.sub(tag_pattern, tag_replacer, text)
    result = re.sub(r' +', ' ', result)
    return result


def _remove_intro_text(text):
    """
    Remove introductory sentences that Gemini sometimes adds before the Market Overview.
    Examples: "Here is your concise daily market recap for today, YYYY-MM-DD:"
    
    Args:
        text: The full recap text
    
    Returns:
        str: Text with intro removed
    """
    # Pattern to match common intro formats
    # Match lines that start with "Here is" or similar until the first real section
    intro_patterns = [
        r'^Here is .*?\n+',
        r'^Below is .*?\n+',
        r'^Here\'s .*?\n+',
    ]
    
    cleaned_text = text
    for pattern in intro_patterns:
        cleaned_text = re.sub(pattern, '', cleaned_text, flags=re.IGNORECASE | re.MULTILINE)
    
    # Also remove any leading whitespace after removal
    return cleaned_text.lstrip()


def sanitize_etoro_cashtags(text: str) -> str:
    """
    Ensure all $TICKER cashtags are properly isolated with whitespace on eToro.
    eToro requires cashtags (e.g. $AAPL, $ENEL.MI) to not be enclosed in parentheses or asterisks
    e.g. ($ENEL.MI) -> $ENEL.MI, **$NVDA** -> $NVDA
    and not immediately glued to punctuation e.g. $IBE.MC. -> $IBE.MC .
    """
    if not text:
        return text
    # Only match real cashtags (letter-initial or 4-5 digit exchange tickers like $01211.HK), never currency ($66,756)
    ct = r'\$(?:[A-Za-z][A-Za-z0-9.\-_]*|\d{4,5}\.[A-Za-z]{2})'

    # 1. Ensure space before '$' if attached to a letter/number
    text = re.sub(rf'([A-Za-z0-9_])({ct})', r'\1 \2', text)
    
    # 2. Remove markdown asterisks around cashtags: **$TICKER** -> $TICKER
    text = re.sub(rf'\*\*\s*({ct})\s*\*\*', r' \1 ', text)
    text = re.sub(rf'\*\s*({ct})\s*\* ', r' \1 ', text)

    # 3. Remove enclosing parentheses or brackets around cashtags: ($TICKER) -> $TICKER
    text = re.sub(rf'\(\s*({ct})\s*\)', r' \1 ', text)
    text = re.sub(rf'\[\s*({ct})\s*\]', r' \1 ', text)
    text = re.sub(rf'\(\s*({ct})', r'( \1', text)
    text = re.sub(rf'({ct})\s*\)', r'\1 )', text)
    
    # 4. Separate punctuation immediately glued to the end of a cashtag (?, !, ,, :, ;)
    text = re.sub(rf'({ct})([?!,:;])', r'\1 \2', text)
    
    # 5. Handle trailing period at end of cashtag (e.g. '$ENEL.MI.' or '$NVDA.')
    text = re.sub(r'(\$(?:[A-Za-z][A-Za-z0-9\-_]*|\d{4,5}\.[A-Za-z]{2})(?:\.[A-Za-z0-9\-_]+)*)\.(\s|$)', r'\1 .\2', text)
    
    # 6. Clean up any excess spaces while preserving newlines
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.split('\n')]
    return '\n'.join(lines)


def _clean_robotic_phrases(text: str) -> str:
    """
    Remove unnatural, robotic self-introductions such as:
    - 'Come Andrea Ravalli, monitoro costantemente...'
    - 'Come Andrea Ravalli, ...'
    - 'In qualità di Andrea Ravalli...'
    - 'Io sono Andrea Ravalli...'
    And strip any '@AndreaRavalli' mentions that generate notifications to followers.
    Also strips markdown asterisks and ensures cashtags are isolated and taggable on eToro.
    """
    if not text:
        return text

    # Remove markdown bold/italic asterisks & underscores (**text**, __text__, *text*)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"__(.*?)__", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\w)\*([^\*\n]+)\*(?!\w)", r"\1", text)
    text = text.replace("**", "")

    patterns = [
        (r"(?i)@AndreaRavalli\b", ""),
        (r"(?i)@andrearavalli\b", ""),
        (r"(?i)Come\s+Andrea\s+Ravalli[,\s]+(io\s+)?(monitoro|gestisco|investo|seguo|ritengo|credo|osservo)?\s*", r"\2 "),
        (r"(?i)Come\s+Andrea\s+Ravalli[,\s]*", ""),
        (r"(?i)In\s+qualit[àa]\s+di\s+Andrea\s+Ravalli[,\s]*", ""),
        (r"(?i)Io\s+sono\s+Andrea\s+Ravalli[,\s]*", ""),
        (r"(?i)Come\s+investitore\s+privato\s+Andrea\s+Ravalli[,\s]*", ""),
    ]
    cleaned = text
    for pat, repl in patterns:
        cleaned = re.sub(pat, repl, cleaned)

    # Auto-correct frequent LLM hallucinations for ETF identities
    # $WDEF.L is WisdomTree Europe Defence UCITS ETF (EU defense/aerospace, accumulating, NO dividends), NEVER Europe Equity Income or "Windows"!
    etf_identity_patterns = [
        (r"(?i)WisdomTree\s+Europe\s+Equity\s+Income(?:\s+UCITS\s+ETF)?", "WisdomTree Europe Defence UCITS ETF"),
        (r"(?i)Windows\s+Europe\s+(?:Equity|Quity)\s+Income(?:\s+UCITS\s+ETF)?", "WisdomTree Europe Defence UCITS ETF"),
        (r"(?i)Europe\s+Equity\s+Income(?:\s+UCITS\s+ETF)?", "WisdomTree Europe Defence UCITS ETF"),
        (r"(?i)European\s+Equity\s+Income(?:\s+UCITS\s+ETF)?", "WisdomTree Europe Defence UCITS ETF"),
        (r"(?i)WisdomTree\s+Europe\s+Income", "WisdomTree Europe Defence UCITS ETF"),
        (r"(?i)Windows\s+Europe\s+Defence", "WisdomTree Europe Defence"),
        (r"(?i)Windows\s+Europe", "WisdomTree Europe"),
    ]
    for pat, repl in etf_identity_patterns:
        cleaned = re.sub(pat, repl, cleaned)

    # Clean up any leftover empty lines or double spaces
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    # Capitalize the first letter if stripped at beginning
    cleaned = re.sub(r"^\s*([a-z])", lambda m: m.group(1).upper(), cleaned)
    
    # Ensure all cashtags are properly isolated for eToro
    cleaned = sanitize_etoro_cashtags(cleaned)
    return cleaned.strip()


def ensure_thematic_emojis(text: str, session_name: Optional[str] = None) -> str:
    """
    Ensures that every micro-topic paragraph starts with a consistent, thematic emoticon:
    - Stocks: uses mapped emoji from EMOJI_MAP / portfolio_config.json (e.g. $MRVL -> 📊, $WDEF.L -> 🛡️, $1919.HK -> 🚢).
    - Macro: uses session emoji (🌍 for EU, 🗽 for US open, 🌆 for US close).
    - Agenda: uses 📅.
    - Fallback: uses '🔹' as requested by user if no specific emoji is known.
    - Preserves greetings and closing community questions cleanly.
    """
    if not text:
        return text

    try:
        from config import EMOJI_MAP
    except Exception:
        EMOJI_MAP = {}
    base_emoji_map = {k.split('.')[0].upper(): v for k, v in EMOJI_MAP.items()}

    session_upper = (session_name or "").upper()
    is_eu = "EUROPEAN" in session_upper or "EU" in session_upper
    is_us_open = ("U.S." in session_upper or "US" in session_upper) and "OPEN" in session_upper
    is_weekly = "WEEKLY" in session_upper
    macro_default_emoji = "🌍" if is_eu else ("🗽" if is_us_open else ("📊" if is_weekly else "🌆"))

    blocks = [b.strip() for b in re.split(r'\n\s*\n', text) if b.strip()]
    formatted_blocks = []

    def _starts_with_emoji_or_bullet(s: str) -> bool:
        if not s:
            return False
        if s.startswith(('•', '-', '*', '✓', '▪', '▫', '►', '🔹', '🔸', '🏆', '🥇', '🥈', '🥉')):
            return True
        first_c = s[0]
        # Emojis and symbol bullets: non-alphanumeric, non-bracket, non-quote, non-currency
        if not (first_c.isalnum() or first_c in ('$', '"', "'", '(', '[', '¿', '¡', '#', '@', '{', '<', '/')):
            return True
        return False

    in_why_copy_footer = False
    for idx, block in enumerate(blocks):
        if (
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━" in block
            or "💡 PERCHÈ COPIARE QUESTO PORTAFOGLIO" in block
            or "💡 PERCHÉ COPIARE QUESTO PORTAFOGLIO" in block
        ):
            in_why_copy_footer = True

        # 1. Skip footers / disclaimer / hashtags / links / deterministic MIGLIORI ranking tables
        if (
            in_why_copy_footer
            or block.startswith(('📌', '👤', '#', 'http', '🏔️', '📊 PERFORMANCE DEL PORTAFOGLIO'))
            or re.match(r'^(?:🏆\s*)?MIGLIORI\s+\d+\s+', block, flags=re.IGNORECASE)
        ):
            formatted_blocks.append(block)
            continue

        # 2. Greeting (first block, short, no finance metrics)
        is_greeting = (
            idx == 0 and len(block) < 160 and
            not re.search(r'\$[A-Za-z0-9\.\-]+', block) and
            not re.search(r'[+-]?\d+[\.,]?\d*%', block)
        )
        if is_greeting:
            formatted_blocks.append(block)
            continue

        # 3. Community engagement question (last or second-to-last block, ends with ?)
        is_question = (
            idx >= len(blocks) - 2 and '?' in block and len(block) < 280 and (
                any(w in block.lower() for w in [
                    'commenti', 'voi come', 'cosa ne pensate', 'dite la vostra',
                    'come avete vissuto', 'vi aspettate', 'secondo voi', 'monitorerete',
                    'monitorate', 'seguite', 'soddisfatt', 'sorpres', 'domande',
                ]) or (
                    not re.search(r'\$[A-Za-z0-9\.\-]+', block) and
                    not re.search(r'[+-]?\d+[\.,]?\d*%', block)
                )
            )
        )
        if is_question:
            formatted_blocks.append(block)
            continue

        # 4. Body paragraph: check if it already has an emoji or bullet
        macro_index_tags = {'NSDQ100', 'SPX500', 'SX7PEX.DE', 'EUSTX50', 'CHINA50', 'SWDA.L', 'GER40', 'DJ30'}
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        new_lines = []
        for line in lines:
            stock_match = re.search(r'\$([A-Za-z0-9\.\-]+)', line)
            matched_ticker = stock_match.group(1).upper() if stock_match else ""
            stk_emoji = (
                EMOJI_MAP.get(matched_ticker)
                or base_emoji_map.get(matched_ticker.split('.')[0])
            ) if matched_ticker and matched_ticker not in macro_index_tags else None

            if line.startswith('🔹') and stk_emoji:
                # Upgrade generic bullet 🔹 to the holding's dedicated thematic emoji
                rest = re.sub(r'^🔹\s*', '', line)
                new_lines.append(f"{stk_emoji} {rest}")
            elif _starts_with_emoji_or_bullet(line):
                new_lines.append(line)
            else:
                # Need to determine appropriate emoji or bullet
                is_outlook = any(w in line.lower() for w in ['prossima seduta', 'seduta di domani', 'riflettori saranno puntati', 'prossima sessione'])
                is_agenda = any(w in line.lower() for w in ['agenda', 'appuntamenti', 'dati macro', 'calendario', 'market movers', 'sussidi', 'disoccupazione'])
                is_macro = (
                    matched_ticker in macro_index_tags or
                    any(w in line.lower() for w in ['futures', 'wall street', 'listini', 's&p', 'nasdaq', 'stoxx', 'sentiment', 'seduta americana', 'seduta europea', 'vecchio continente'])
                )

                if is_outlook:
                    new_lines.append(f"🔮 {line}")
                elif is_agenda:
                    new_lines.append(f"📅 {line}")
                elif stk_emoji:
                    new_lines.append(f"{stk_emoji} {line}")
                elif is_macro:
                    new_lines.append(f"{macro_default_emoji} {line}")
                elif matched_ticker:
                    new_lines.append(f"🔹 {line}")
                else:
                    new_lines.append(f"🔹 {line}")

        formatted_blocks.append('\n'.join(new_lines))

    return '\n\n'.join(formatted_blocks)


def _format_us_close_stock_microtopic_instruction(rank: int, g: dict) -> str:
    """
    Formats direction-safe Italian prompt instructions for a US_CLOSE portfolio stock micro-topic.
    Prevents labeling negative stocks as 'variazione positiva' on deep red days when <3 holdings closed green.
    """
    chg = float(g.get('daily_change', g.get('change_pct', 0.0)) or 0.0)
    snippet = g.get('news_snippet', '')
    rank_labels = {1: "Primo", 2: "Secondo", 3: "Terzo"}
    ord_lbl = rank_labels.get(rank, f"{rank}°")
    if chg > 0.05:
        lead = (
            f"Titolo del portafoglio con la maggiore variazione positiva di oggi ({chg:+.2f}%, RIALZO CERTIFICATO)."
            if rank == 1
            else f"{ord_lbl} titolo per variazione positiva di oggi ({chg:+.2f}%, RIALZO CERTIFICATO)."
        )
        dir_guard = (
            f"REGOLA TASSATIVA DI SEGNO: ${g['ticker']} ha chiuso IN RIALZO ({chg:+.2f}%). "
            f"Descrivilo esclusivamente in positivo/rialzo; è VIETATO dire che è sceso/in calo o usare il segno meno."
        )
    elif chg < -0.05:
        lead = (
            f"{ord_lbl} titolo in evidenza del portafoglio nella seduta odierna, che ha chiuso IN CALO ({chg:+.2f}%, RIBASSO CERTIFICATO)."
        )
        dir_guard = (
            f"REGOLA TASSATIVA DI SEGNO: ${g['ticker']} ha chiuso IN CALO ({chg:+.2f}%). "
            f"Descrivilo coerentemente in flessione/calo riportando il segno meno ({chg:+.2f}%); "
            f"è SEVERAMENTE VIETATO definirlo in rialzo, positivo, brillante o attribuirgli guadagni di giornata!"
        )
    else:
        lead = f"{ord_lbl} titolo in evidenza del portafoglio, sostanzialmente stabile/invariato oggi ({chg:+.2f}%)."
        dir_guard = f"Descrivi ${g['ticker']} come sostanzialmente stabile ({chg:+.2f}%), senza inventare forti rialzi o crolli."

    if g.get('is_fallback_no_news'):
        return (
            f"{lead} {dir_guard} {snippet} "
            f"NON inventare contratti, upgrade o trimestrali non presenti nelle fonti."
        )

    return (
        f"{lead} {dir_guard} Apri direttamente con la news fresca del giorno riportata qui: {snippet}. "
        f"Cita dettagli concreti (chi ha promosso il titolo, accordo, prodotto, numeri o target price) e vieta vecchie trimestrali non uscite oggi."
    )


def _run_post_verification(
    text: str,
    primary_ticker: str = None,
    session_name: str = None,
    generator_model: str = None,
    run_ai_review: bool = True,
    max_tags: int = MAX_TAGS_PER_POST,
    allowed_tickers: list = None,
    benchmark_daily: dict = None,
    stock_data: dict = None,
    preferred_tags: list = None,
    live_news_context: str = None,
) -> tuple[bool, str]:
    """Helper to run pre-publication verification and auto-correction on generated content."""
    try:
        from post_verifier import verify_and_clean_post, limit_cashtags
        approved, final_text, audit = verify_and_clean_post(
            text=text,
            primary_ticker=primary_ticker,
            session_name=session_name,
            generator_model=generator_model,
            run_ai_review=run_ai_review,
            benchmark_daily=benchmark_daily,
            stock_data=stock_data,
            preferred_tags=preferred_tags,
            live_news_context=live_news_context,
        )
        if not approved:
            print(f"⚠️ Post rejected by verifier: {audit.get('explanation')}")
            return False, ""
        # Defensive safeguard: strictly re-enforce tag budget post-verification
        if allowed_tickers:
            final_text = _limit_tags_in_text(final_text, allowed_tickers, max_tags, preferred_tags=preferred_tags)
        else:
            final_text = limit_cashtags(final_text, max_tags=max_tags, preferred_tags=preferred_tags)
        return True, final_text
    except Exception as exc:
        print(f"⚠️ Post verification warning: {exc}")
        return True, text


def _remove_market_section_tags(text):
    """
    Remove all $ tags from the MARKET OVERVIEW section.
    Keep tags only in PORTFOLIO FOCUS section.
    
    Args:
        text: The full recap text
    
    Returns:
        str: Text with tags removed from market section
    """
    # Split into sections
    sections = text.split('💼 PORTFOLIO FOCUS')
    
    if len(sections) == 2:
        market_section = sections[0]
        portfolio_section = sections[1]
        
        # Remove all $ tags from market section
        tag_pattern = r'\$([A-Za-z0-9\-\.]+)'
        market_section_clean = re.sub(tag_pattern, r'\1', market_section)
        
        return market_section_clean + '💼 PORTFOLIO FOCUS' + portfolio_section
    
    return text



# ─── Dynamic greeting helpers ───────────────────────────────────────────────

# Greeting pools indexed by session key.
# Each session can also have day-specific variants keyed by weekday integer
# (0=Monday … 6=Sunday). Falls back to the 'default' list.
_GREETING_POOLS = {
    "EU_OPEN": {
        0: [
            "Buon lunedì! Si riparte, vediamo subito cosa ci aspetta sull'apertura europea...",
            "Lunedì mattina: nuova settimana, nuove opportunità sui mercati europei! Ecco le prime notizie...",
            "Ripartiamo! È lunedì e i mercati europei stanno per accendersi...",
        ],
        4: [
            "Buon venerdì! Ultimo giorno della settimana di trading europeo, vediamo come chiudiamo...",
            "È venerdì e i mercati europei aprono per l'ultima sessione della settimana. Ecco cosa tenere d'occhio...",
            "Siamo all'ultimo sprint! Apertura europea di venerdì in avvicinamento...",
        ],
        "default": [
            "Buongiorno! I mercati europei stanno per aprire, ecco le prime notizie del giorno...",
            "Un nuovo giorno di trading europeo. Ecco gli spunti principali da tenere d'occhio questa mattina...",
            "Eccoci qui, inizia una nuova sessione europea! Vediamo cosa ci riserva il mercato oggi...",
            "Apertura europea in avvicinamento! Ecco le notizie che potrebbero muovere i titoli del nostro portafoglio...",
            "Buongiorno a tutti! Nuova mattinata, nuova sessione europea: partiamo con un rapido sguardo ai mercati...",
        ],
    },
    "US_OPEN": {
        0: [
            "Buon pomeriggio! Si apre la settimana anche a Wall Street: vediamo come si presentano i mercati USA...",
            "Lunedì pomeriggio e Wall Street si sveglia! Ecco le prime notizie per capire come potrebbe andare...",
        ],
        4: [
            "Buon pomeriggio di venerdì! Ultimo giorno di Wall Street questa settimana: vediamo come si chiuderà...",
            "Venerdì pomeriggio: apertura USA in arrivo. Sarà un finale di settimana in rosa o in rosso?",
        ],
        "default": [
            "Buon pomeriggio! Tra poco apre Wall Street: vediamo cosa ci aspetta nella sessione americana...",
            "È l'ora di Wall Street! Ecco gli spunti principali prima dell'apertura USA...",
            "Ci prepariamo all'apertura americana. Ecco le notizie chiave da monitorare per i titoli del nostro portafoglio...",
            "Pomeriggio di borsa! Wall Street sta per aprire e questo è il momento per capire l'umore del mercato...",
            "Buon pomeriggio! La sessione americana si avvicina: facciamo il punto su cosa succede oltreoceano...",
        ],
    },
    "US_CLOSE": {
        0: [
            "Buona sera! La prima sessione della settimana si chiude: vediamo com'è andata sui mercati USA...",
            "Lunedì sera: Wall Street ha chiuso i battenti, ecco il nostro primo resoconto settimanale...",
        ],
        4: [
            "Buona sera e buon weekend anticipato! Wall Street ha chiuso l'ultima sessione della settimana...",
            "È venerdì sera e i mercati USA hanno detto l'ultima parola della settimana. Ecco com'è andata...",
        ],
        "default": [
            "Buonasera! I mercati USA hanno chiuso: ecco il nostro recap di fine giornata...",
            "Giornata conclusa! Analizziamo insieme i movimenti di oggi su Wall Street...",
            "I mercati americani hanno abbassato il sipario. Ecco com'è andata oggi sul nostro portafoglio...",
            "Buonasera a tutti! Chiusura USA completata: vediamo cosa ha combinato il mercato oggi...",
            "Fine sessione! Facciamo un po' di chiarezza su quello che è successo oggi oltre Atlantico...",
        ],
    },
    "WEEKLY_SAT": {
        "default": [
            "Buon sabato! Con i mercati chiusi, è il momento perfetto per fare il punto sulla settimana...",
            "Weekend! È arrivato il momento di guardare la settimana nel suo insieme: com'è andata?",
            "Sabato di analisi! Prendiamoci un attimo per capire cosa ha mosso il portafoglio questa settimana...",
            "Buon fine settimana! Approfittiamo della pausa dai mercati per un bilancio settimanale onesto...",
        ],
    },
    "WEEKLY_SUN": {
        "default": [
            "Buona domenica! Oggi diamo uno sguardo più da vicino ai titoli che hanno guidato la classifica settimanale...",
            "Domenica di recap! Analizziamo insieme i migliori titoli di questa settimana e le ragioni dei loro movimenti...",
            "Eccoci alla domenica! Un'occhiata alla classifica settimanale per capire chi ha brillato di più...",
            "Buona domenica a tutti! Oggi ci concentriamo sui titoli che hanno fatto la differenza in questa settimana...",
            "Buona domenica! Con i mercati pronti a riaprire, facciamo il punto sui driver e i catalizzatori della prossima settimana...",
            "Domenica sera di strategia! Diamo uno sguardo agli appuntamenti chiave, macro ed earnings, che muoveranno i mercati nei prossimi giorni...",
            "Buona domenica a tutti! Prepariamoci alla nuova settimana di borsa: ecco i catalizzatori che monitoreremo con attenzione...",
            "Domenica di anteprima strategica! Prima che suoni la campanella di lunedì, vediamo gli eventi chiave per il nostro portafoglio...",
        ],
    },
}


def _get_dynamic_greeting(session_upper: str, day_of_week: int = None) -> str:
    """
    Return a randomly chosen greeting string for the given session and day.

    Args:
        session_upper: Upper-case session name (e.g. 'EUROPEAN MARKET OPEN').
        day_of_week:   0=Monday … 6=Sunday (default: today).

    Returns:
        A greeting string ready to inject into an AI prompt.
    """
    import random as _random
    from datetime import datetime as _dt

    if day_of_week is None:
        day_of_week = _dt.now().weekday()

    if "EUROPEAN" in session_upper and "OPEN" in session_upper:
        pool_key = "EU_OPEN"
    elif "U.S." in session_upper and "OPEN" in session_upper:
        pool_key = "US_OPEN"
    elif "U.S." in session_upper and "CLOSE" in session_upper:
        pool_key = "US_CLOSE"
    elif "WEEKLY" in session_upper and "SAT" in session_upper:
        pool_key = "WEEKLY_SAT"
    elif "WEEKLY" in session_upper and "SUN" in session_upper:
        pool_key = "WEEKLY_SUN"
    else:
        pool_key = "US_CLOSE"  # generic fallback

    session_pool = _GREETING_POOLS[pool_key]
    # Prefer day-specific list; fall back to 'default'
    candidates = session_pool.get(day_of_week, session_pool["default"])
    return _random.choice(candidates)


def _get_closing_question_instruction(session_upper: str) -> str:
    """
    Return a prompt instruction asking Gemini to close the post with a
    contextual, open-ended question to boost follower interaction.

    The instruction includes a few example questions to guide the model;
    Gemini should pick the most fitting one or write a similar variant.
    """
    import random as _random

    if "EUROPEAN" in session_upper and "OPEN" in session_upper:
        examples = [
            "Quali titoli europei state seguendo oggi?",
            "Vi aspettate un'apertura europea positiva o negativa?",
            "C'è qualche notizia europea che vi preoccupa o entusiasma questa mattina?",
        ]
    elif "U.S." in session_upper and "OPEN" in session_upper:
        examples = [
            "Vi aspettate una giornata positiva o negativa per Wall Street oggi?",
            "Quale titolo USA del portafoglio monitorate con più attenzione questa sessione?",
            "Come pensate che reagirà Wall Street alle notizie di oggi?",
        ]
    elif "WEEKLY" in session_upper and "SAT" in session_upper:
        examples = [
            "Qual è stato per voi il titolo più sorprendente di questa settimana?",
            "Cosa vi ha colpito di più nell'andamento del mercato questa settimana?",
            "Siete soddisfatti della direzione del portafoglio questa settimana?",
        ]
    elif "WEEKLY" in session_upper and "SUN" in session_upper:
        examples = [
            "Cosa vi aspettate dalla prossima settimana? Ottimismo o cautela?",
            "Quale titolo pensate potrà sorprendere la prossima settimana?",
            "Qual è il vostro sentiment per la settimana che inizia domani?",
        ]
    else:  # US Close / generic
        examples = [
            "Cosa vi aspettate dalla prossima seduta per i nostri titoli?",
            "Quale catalizzatore o trimestrale monitorerete con più attenzione nella prossima sessione?",
            "Com'è andata la vostra giornata? Soddisfatti dell'andamento del portafoglio?",
            "Qual è stato il movimento di mercato che vi ha sorpreso di più oggi?",
            "Avete domande sull'andamento di oggi o su qualche titolo in particolare?",
        ]

    chosen = _random.choice(examples)
    return (
        f"- Concludi il tuo messaggio con una domanda aperta e naturale per coinvolgere i lettori. "
        f"Scegli la domanda più adatta al contesto di oggi, oppure scrivi una variante simile. "
        f"Esempi: \"{chosen}\" — ma adattala liberamente al contenuto che hai scritto sopra. "
        f"La domanda deve sembrare spontanea, non formulaica."
    )

# ─── End dynamic greeting helpers ───────────────────────────────────────────


def get_recent_tags(limit=None):
    """
    Get list of recently used tags from storage.
    Args:
        limit: Return only the last N tags. If None, return all history.
    """
    if not GIST_STORAGE_AVAILABLE:
        return []
    
    try:
        data = load_data()
        tags = data.get('used_tags', [])
        if limit:
            return tags[-limit:]
        return tags
    except Exception:
        return []


def update_rotation_history(new_tags):
    """
    Update the list of used tags in Gist storage.
    Call this when tags are used outside of this module (e.g. in formatter).
    """
    if not GIST_STORAGE_AVAILABLE or not new_tags:
        return

    try:
        # Normalize tags
        normalized_new = [t.replace('$', '').replace('.', '').upper() for t in new_tags]
        
        data = load_data()
        used_tags = data.get('used_tags', [])
        
        # Add new tags
        updated_used = used_tags + normalized_new
        
        # Keep history limited (e.g. 20 items)
        all_tickers = _get_all_portfolio_tags()
        max_history = len(all_tickers) * 2
        
        data['used_tags'] = updated_used[-max_history:] if len(updated_used) > max_history else updated_used
        save_data(data)
        print(f"🔄 Updated tag rotation history with: {normalized_new}")
            
    except Exception as e:
        print(f"⚠️ Error updating tag rotation: {e}")


def _translate_monthly_recap_to_italian(english_text: str, client=None) -> str:
    """
    Translate a monthly recap from English to Italian.
    Provider cascade: Groq (primary, free tier) → Mistral → Gemini (tertiary).
    Validates translation quality before accepting (tag preservation, length, language).
    Falls back to original English text if all providers fail.

    Args:
        english_text: The English monthly recap text.
        client: An initialized genai.Client instance (used as tertiary fallback).

    Returns:
        str: Italian-translated text, or original English text on failure.
    """
    if not english_text or not english_text.strip():
        return english_text

    # Extract $TICKER tags from original to validate they're preserved
    import re as _re
    original_tags = set(_re.findall(r'\$[A-Z0-9]+(?:\.[A-Z]+)?', english_text))

    translate_prompt = f"""Translate the following financial market recap from English to Italian.

STRICT RULES:
1. Preserve ALL emojis exactly as-is, in the same positions.
2. Preserve ALL $TICKER cashtags exactly (e.g. $NVDA, $WDEF.L, $SPX500) — do NOT translate or modify them.
3. Translate section headers: "🌍 MONTHLY MARKET OVERVIEW" → "🌍 PANORAMICA MENSILE DEL MERCATO"; "💼 PORTFOLIO IMPACT & OUTLOOK" → "💼 IMPATTO SUL PORTAFOGLIO & PROSPETTIVE".
4. Use natural, fluent financial Italian — not word-for-word literal translation.
5. Keep proper nouns as-is: "Federal Reserve", "Nasdaq", "S&P 500", "Nikkei", etc.
6. Output ONLY the translated text — no preamble, no explanation, no markdown code blocks.
7. Keep the same paragraph structure and line breaks.

TEXT TO TRANSLATE:
{english_text}"""

    def _validate_translation(translated: str) -> bool:
        """Check translation quality: length ratio, tag preservation, not still English."""
        if len(translated) < 80:
            return False
        # Length must be at least 60% of original (not truncated)
        ratio = len(translated) / max(len(english_text), 1)
        if ratio < 0.6 or ratio > 2.5:
            print(f"   ⚠️ Translation length ratio {ratio:.2f} out of range (0.6–2.5), rejecting.")
            return False
        # All original $TICKER tags must still be present
        missing = [t for t in original_tags if t not in translated]
        if missing:
            print(f"   ⚠️ Missing $TICKER tags in translation: {missing}, rejecting.")
            return False
        # Sanity: at least some Italian words present (crude but effective)
        italian_markers = ['il ', 'la ', 'del ', 'dei ', 'nel ', 'per ', 'che ', 'con ', 'ha ', 'sono ', 'di ', 'le ']
        found = sum(1 for m in italian_markers if m in translated.lower())
        if found < 3:
            print(f"   ⚠️ Translation doesn't look Italian (only {found}/12 IT markers), rejecting.")
            return False
        return True

    import requests as _requests

    _ext_groq_models, _ext_mistral_models = _get_external_fallback_models()

    # ── Provider 1: Groq (free tier, ultra-fast LPUs) ────────────────────────
    groq_key = os.environ.get("GROQ_API_KEY")
    if groq_key:
        groq_models = _ext_groq_models
        groq_url = "https://api.groq.com/openai/v1/chat/completions"
        groq_headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
        for model in groq_models:
            try:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You are a professional financial Italian translator. Output ONLY the translated text, nothing else."},
                        {"role": "user", "content": translate_prompt},
                    ],
                    "temperature": 0.2,
                    "max_tokens": 2500,
                }
                if "gpt-oss" in model:
                    payload["reasoning_effort"] = "low"
                resp = _requests.post(groq_url, headers=groq_headers, json=payload, timeout=20)
                if resp.status_code == 200:
                    translated = (resp.json()["choices"][0]["message"].get("content") or "").strip()
                    if _validate_translation(translated):
                        print(f"🌐 Monthly recap translated to Italian via Groq ({model})")
                        if API_TRACKER_AVAILABLE:
                            log_api_request(f"groq:{model}", True, "monthly_recap_translate")
                        return translated
                elif resp.status_code == 429:
                    print(f"   ⚠️ Groq {model} rate limited (429), trying next...")
                    time.sleep(1.0)
                    continue
                else:
                    print(f"   ⚠️ Groq {model} HTTP {resp.status_code}")
            except Exception as e:
                print(f"   ⚠️ Groq {model} exception: {e}")
                continue
    else:
        print("   ℹ️ GROQ_API_KEY not set, skipping Groq translation.")

    # ── Provider 2: Mistral (disabled unless MISTRAL_ENABLED=true) ────────────
    mistral_key = os.environ.get("MISTRAL_API_KEY")
    mistral_enabled = os.environ.get("MISTRAL_ENABLED", "").strip().lower() in ("1", "true", "yes")
    if mistral_key and mistral_enabled:
        mistral_models = _ext_mistral_models
        mistral_url = "https://api.mistral.ai/v1/chat/completions"
        mistral_headers = {"Authorization": f"Bearer {mistral_key}", "Content-Type": "application/json"}
        for idx, model in enumerate(mistral_models):
            if idx > 0:
                time.sleep(1.2)
            try:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You are a professional financial Italian translator. Output ONLY the translated text, nothing else."},
                        {"role": "user", "content": translate_prompt},
                    ],
                    "temperature": 0.2,
                    "max_tokens": 2000,
                }
                resp = _requests.post(mistral_url, headers=mistral_headers, json=payload, timeout=20)
                if resp.status_code == 200:
                    translated = (resp.json()["choices"][0]["message"].get("content") or "").strip()
                    if _validate_translation(translated):
                        print(f"🌐 Monthly recap translated to Italian via Mistral ({model})")
                        if API_TRACKER_AVAILABLE:
                            log_api_request(f"mistral:{model}", True, "monthly_recap_translate")
                        return translated
                elif resp.status_code == 429:
                    print(f"   ⚠️ Mistral {model} rate limited (429), cooling down 1.5s...")
                    time.sleep(1.5)
                    continue
                elif resp.status_code in (401, 402, 403):
                    print(f"   ℹ️ Mistral {model} HTTP {resp.status_code} (API non attiva/non autorizzata), skip Mistral.")
                    break
                else:
                    print(f"   ⚠️ Mistral {model} HTTP {resp.status_code}")
            except Exception as e:
                print(f"   ⚠️ Mistral {model} exception: {e}")
                continue

    # ── Provider 3: Gemini (tertiary) ─────────────────────────────────────────
    if client is not None and GENAI_AVAILABLE:
        for model_name in DEFAULT_GEMINI_MODELS:
            try:
                _throttle_request(1.5)
                response = client.models.generate_content(
                    model=model_name,
                    contents=translate_prompt,
                    config=types.GenerateContentConfig(temperature=0.3),
                )
                if response and response.text:
                    translated = response.text.strip()
                    if _validate_translation(translated):
                        print(f"🌐 Monthly recap translated to Italian via Gemini ({model_name})")
                        if API_TRACKER_AVAILABLE:
                            log_api_request(model_name, True, "monthly_recap_translate")
                        return translated
            except Exception as e:
                err = str(e).lower()
                if API_TRACKER_AVAILABLE:
                    log_api_request(model_name, False, "monthly_recap_translate")
                if '429' in err or 'quota' in err or 'resource_exhausted' in err:
                    time.sleep(3.0)
                continue

    print("⚠️ All translation providers failed — keeping English version as fallback.")
    return english_text



def _generate_text_with_groq_or_mistral(prompt: str, system_prompt: str = "") -> Optional[str]:
    """
    Fallback generator using Groq or Mistral when Gemini is rate-limited (429) or unavailable (503).
    """
    import requests as _requests
    _ext_groq_models, _ext_mistral_models = _get_external_fallback_models()

    # 1. Try Groq (LPU inference, ultra-fast)
    groq_key = os.environ.get("GROQ_API_KEY")
    if groq_key:
        groq_models = _ext_groq_models
        groq_url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
        for model in groq_models:
            try:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt or "You are a senior financial analyst. Output ONLY the factual market recap following the requested format."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 2500,
                }
                if "gpt-oss" in model:
                    payload["reasoning_effort"] = "low"
                resp = _requests.post(groq_url, headers=headers, json=payload, timeout=25)
                if resp.status_code == 200:
                    text = (resp.json()["choices"][0]["message"].get("content") or "").strip()
                    if text and len(text) > 100:
                        print(f"✅ Recap generated via Groq ({model})!")
                        if API_TRACKER_AVAILABLE:
                            log_api_request(f"groq:{model}", True, "monthly_recap")
                        return text
                elif resp.status_code == 429:
                    print(f"   ⚠️ Groq {model} rate limited (429), trying next...")
                    time.sleep(1.0)
                else:
                    print(f"   ⚠️ Groq {model} HTTP {resp.status_code}")
            except Exception as e:
                print(f"   ⚠️ Groq {model} error: {e}")

    # 2. Try Mistral (disabled unless MISTRAL_ENABLED=true)
    mistral_key = os.environ.get("MISTRAL_API_KEY")
    mistral_enabled = os.environ.get("MISTRAL_ENABLED", "").strip().lower() in ("1", "true", "yes")
    if mistral_key and mistral_enabled:
        mistral_models = _ext_mistral_models
        mistral_url = "https://api.mistral.ai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {mistral_key}", "Content-Type": "application/json"}
        for idx, model in enumerate(mistral_models):
            if idx > 0:
                time.sleep(1.2)
            try:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt or "You are a senior financial analyst. Output ONLY the factual market recap following the requested format."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 2000,
                }
                resp = _requests.post(mistral_url, headers=headers, json=payload, timeout=25)
                if resp.status_code == 200:
                    text = (resp.json()["choices"][0]["message"].get("content") or "").strip()
                    if text and len(text) > 100:
                        print(f"✅ Recap generated via Mistral ({model})!")
                        if API_TRACKER_AVAILABLE:
                            log_api_request(f"mistral:{model}", True, "monthly_recap")
                        return text
                elif resp.status_code == 429:
                    print(f"   ⚠️ Mistral {model} rate limited (429), cooling down 1.5s...")
                    time.sleep(1.5)
                elif resp.status_code in (401, 402, 403):
                    print(f"   ℹ️ Mistral {model} HTTP {resp.status_code} (API non attiva/non autorizzata), skip Mistral.")
                    break
                else:
                    print(f"   ⚠️ Mistral {model} HTTP {resp.status_code}")
            except Exception as e:
                print(f"   ⚠️ Mistral {model} error: {e}")

    return None


def _validate_monthly_recap_coherence(text: str, ticker_directions: dict) -> tuple[bool, str]:
    """
    Validates that the recap does not contradict known monthly stock performance numbers.
    Specifically checks that tickers with negative monthly performance are not described
    as having rallied, gained, surged, or exhibited positive momentum.
    """
    forbidden_positive_patterns = [
        r'\brally\b', r'\bbalzat[oaie]\b', r'\bbalzo\b', r'\bguadagnat[oaie]\b',
        r'\bguadagnando\b', r'\bslancio\b', r'\brialzo\b', r'\bcrescita\b',
        r'\bgained\b', r'\bsurged\b', r'\bjumped\b', r'\brose\b', r'\brallied\b',
        r'\bpositive momentum\b', r'\bgain of\b', r'\badvance\b', r'\badvanced\b'
    ]
    for ticker, m_change in ticker_directions.items():
        if m_change is not None and m_change < -0.5:
            clean_ticker = ticker.replace('$', '').strip()
            base_ticker = clean_ticker.split('.')[0]
            for line in text.split('\n'):
                line_lower = line.lower()
                ticker_matched = clean_ticker.lower() in line_lower or (len(base_ticker) >= 3 and base_ticker.lower() in line_lower)
                if ticker_matched:
                    for pat in forbidden_positive_patterns:
                        if re.search(pat, line, re.IGNORECASE):
                            return False, f"Ticker ${clean_ticker} has negative return ({m_change:+.2f}%) but line describes it with positive term '{pat}': '{line.strip()}'"
    return True, ""


def _repair_monthly_contradictions(text: str, ticker_directions: dict) -> str:
    """
    Auto-corrects positive phrasing for negative tickers in Italian translated text.
    """
    lines = text.split('\n')
    new_lines = []
    for line in lines:
        line_lower = line.lower()
        for ticker, m_change in ticker_directions.items():
            if m_change is not None and m_change < -0.5:
                clean_ticker = ticker.replace('$', '').strip()
                base_ticker = clean_ticker.split('.')[0]
                if clean_ticker.lower() in line_lower or (len(base_ticker) >= 3 and base_ticker.lower() in line_lower):
                    line = re.sub(r'\bha registrato un (?:forte )?rialzo\b', 'ha subito una correzione', line, flags=re.IGNORECASE)
                    line = re.sub(r'\bha registrato un (?:forte )?rally\b', 'ha registrato una flessione', line, flags=re.IGNORECASE)
                    line = re.sub(r'\bguadagnando il\b', 'cedendo il', line, flags=re.IGNORECASE)
                    line = re.sub(r'\bhanno guadagnato slancio\b', 'hanno registrato una flessione', line, flags=re.IGNORECASE)
                    line = re.sub(r'\bha guadagnato slancio\b', 'ha registrato una flessione', line, flags=re.IGNORECASE)
                    line = re.sub(r'\bbalzato del\b', 'sceso del', line, flags=re.IGNORECASE)
                    line = re.sub(r'\bbalzata del\b', 'scesa del', line, flags=re.IGNORECASE)
        new_lines.append(line)
    return '\n'.join(new_lines)


def generate_monthly_ai_recap(
    max_tags=MAX_TAGS_PER_POST,
    excluded_tags=None,
    stock_data=None,
    benchmark_data=None,
    portfolio_monthly=None
):
    """
    Generate AI-powered monthly market recap summarizing major events over the past month.
    Fully grounded with real stock performance figures, benchmark MTD returns, and Tavily search.

    Args:
        max_tags: Maximum number of $ tags allowed in the AI output
        excluded_tags: List of tags already used elsewhere in the post
        stock_data: Dictionary containing real monthly_change for each portfolio ticker
        benchmark_data: Optional dictionary containing benchmark performance
        portfolio_monthly: Real monthly portfolio gain/loss percentage

    Returns:
        str: Formatted monthly recap in Italian
    """
    api_key = os.environ.get('GEMINI_API_KEY')

    # Models in order of preference
    models_to_try = list(DEFAULT_GEMINI_MODELS)

    # Select tags for this post (with rotation)
    selected_tags = []
    selected_tags_str = "None"
    tag_instruction = ""

    if max_tags > 0:
        portfolio_budget = max(0, max_tags - 1)
        selected_tags = _select_tags_for_rotation(portfolio_budget, excluded_tags)
        selected_tags_str = ', '.join([f'${tag}' for tag in selected_tags]) if selected_tags else "None"
        tag_instruction = f"""
- IMPORTANT: You MUST dedicate exactly 1 tag of the allowed {max_tags} tags to a highly discussed/trending index or stock of the month that you will discuss in the recap. Choose this tag from popular indices like $NSDQ100, $SPX500 (highly recommended to attract copiers), or if there is major news about a specific hot stock this month (e.g. $TSLA, $AAPL, $BTC, etc.), you can tag and discuss that instead. This index/stock MUST be included and explained in the recap.
- In addition to this trending tag, you can use at most {portfolio_budget} tags from this portfolio list: {selected_tags_str}.
- Never exceed the total limit of {max_tags} tags with the $ symbol in the post.
"""
    else:
        tag_instruction = """
- Do NOT use any $ tags in this section.
"""

    # Get target month/year for context (handles early-month catch-up runs)
    import schedule_guard
    _, _, _, _, current_month = schedule_guard.get_monthly_recap_target_month()

    # Fetch real MTD benchmark performance
    bench_mtd = {}
    try:
        from finance_fetcher import fetch_benchmarks_monthly_performance
        bench_mtd = fetch_benchmarks_monthly_performance()
    except Exception as b_err:
        print(f"⚠️ Could not fetch benchmark monthly performance: {b_err}")

    spx_mtd = bench_mtd.get('SPX500', 0.26)
    ndx_mtd = bench_mtd.get('NSDQ100', 0.0)
    eustx_mtd = bench_mtd.get('EUSTX50', 0.0)

    # Build Ground Truth for selected tickers
    ticker_truth_lines = []
    ticker_directions = {}
    for tag in selected_tags:
        clean_tag = tag.replace('$', '').strip()
        data_entry = (stock_data or {}).get(clean_tag, {})
        m_change = data_entry.get('monthly_change')
        company_name = data_entry.get('company_name', clean_tag)
        if m_change is not None:
            direction = "DOWN / PULLBACK / CORRECTION (NEGATIVE RETURN)" if m_change < 0 else "UP / ADVANCE / GAIN (POSITIVE RETURN)"
            ticker_directions[clean_tag] = m_change
            ticker_truth_lines.append(f"- ${clean_tag} ({company_name}): {m_change:+.2f}% -> Actual Monthly Result: {direction}")
        else:
            ticker_truth_lines.append(f"- ${clean_tag} ({company_name}): monthly data N/A")

    # Add notable portfolio winners and losers of the month to context
    top_winners_str = "None"
    top_losers_str = "None"
    if stock_data:
        sorted_m = sorted(
            [(k, v) for k, v in stock_data.items() if v.get('monthly_change') is not None],
            key=lambda x: x[1]['monthly_change'],
            reverse=True
        )
        if sorted_m:
            top_winners_str = ", ".join([f"${k} ({v['monthly_change']:+.2f}%)" for k, v in sorted_m[:4]])
            top_losers_str = ", ".join([f"${k} ({v['monthly_change']:+.2f}%)" for k, v in sorted_m[-4:]])

    ticker_truth_str = "\n".join(ticker_truth_lines) if ticker_truth_lines else "None"
    port_monthly_str = f"{portfolio_monthly:+.2f}%" if portfolio_monthly is not None else "N/A"

    # Get all portfolio tickers for context with descriptions (exclude Russian stocks and closed/purged assets)
    excluded_tickers = {'MNODL.L', 'NVTKL.L', 'ANT.24-7', 'ANT', 'MELI', 'WCLD.L', 'WCLD'}
    portfolio_items = []
    for t, (_, descr) in PORTFOLIO_TICKERS.items():
        if t not in excluded_tickers:
            portfolio_items.append(f"{t} ({descr})")
    portfolio_context = ", ".join(portfolio_items)

    # CRITICAL ticker annotations - prevent AI hallucinations on specific ETFs
    ticker_notes = """
CRITICAL TICKER NOTES — READ CAREFULLY BEFORE WRITING:
- WDEF.L = "WisdomTree Europe Defence UCITS ETF" — this is a DEFENCE/WEAPONS sector ETF (European aerospace & defence companies). It is ACC (accumulation, no dividends paid out). NEVER describe it as dividend-focused, high-yield, or income-generating.
- IB01.L = iShares $ Treasury Bond 0-1yr UCITS ETF — short-duration US Treasuries, used as cash equivalent / safe-haven.
- TRIG.L = The Renewables Infrastructure Group — renewable energy infrastructure fund.
- IQQL.DE = iShares Listed Private Equity UCITS ETF (BlackRock) — tracks the S&P Listed Private Equity Index, exposure to listed private equity companies across financials, industrials and consumer discretionary. NOT a China ETF.
- PPFB.DE = iShares Physical Gold ETC (BlackRock) — direct exposure to the spot price of gold (LBMA Good Delivery gold). A hedge against inflation and currency fluctuations. NOT a bond ETF.
"""

    # Grounding with Tavily news for the past 30 days
    tavily_grounding_section = ""
    try:
        from tavily_search import get_live_market_news_context, is_tavily_available
        if is_tavily_available():
            t_tickers = [t for t in (selected_tags or [])]
            t_news = get_live_market_news_context(session_name="monthly recap", tickers=t_tickers, days=30)
            if t_news:
                tavily_grounding_section = f"""
=====================================================
NOTIZIE VERIFICATE DEL MESE (GROUND TRUTH TAVILY):
=====================================================
{t_news}
=====================================================
"""
                print(f"   🌐 Tavily Live Grounding (Monthly): fornite notizie verificate ({len(t_news)} caratteri).")
    except Exception as tavily_err:
        print(f"   ℹ️ Tavily grounding note: {tavily_err}")

    prompt = f"""You are a senior financial analyst. Generate a comprehensive MONTHLY MARKET RECAP for {current_month}.
Write ENTIRELY in ENGLISH — a separate translation step will convert the output to Italian.

=====================================================
REAL-WORLD PERFORMANCE DATA (MANDATORY GROUND TRUTH):
=====================================================
- PORTFOLIO OVERALL MONTHLY RESULT: {port_monthly_str}
- BENCHMARKS THIS MONTH (MTD):
  * S&P 500 ($SPX500): {spx_mtd:+.2f}%
  * Nasdaq 100 ($NSDQ100): {ndx_mtd:+.2f}%
  * Euro Stoxx 50 ($EUSTX50): {eustx_mtd:+.2f}%
- PORTFOLIO BEST PERFORMERS OF THE MONTH: {top_winners_str}
- PORTFOLIO BIGGEST DECLINES OF THE MONTH: {top_losers_str}
- PORTFOLIO TICKERS IN FOCUS:
{ticker_truth_str}
=====================================================

{tavily_grounding_section}

{ticker_notes}

PORTFOLIO CONTEXT:
These are the tickers in the portfolio:
{portfolio_context}

CRITICAL RULES — ABSOLUTE FACTUAL INTEGRITY REQUIRED:
1. STRICT DIRECTION COMPLIANCE:
   - For ANY stock or asset with a NEGATIVE monthly change (< 0%):
     You MUST describe its performance as a decline, loss, drop, consolidation, pullback, or facing headwinds.
     IT IS STRICTLY FORBIDDEN to describe a negative stock as a "rally", "gain", "rose", "slancio", or having positive price momentum!
   - For stocks with a POSITIVE monthly change (> 0%): Describe them accurately as having gained.
2. BENCHMARK NUMBERS:
   - S&P 500 performance this month was {spx_mtd:+.2f}%. DO NOT claim it surged by a different percentage!
3. CENTRAL BANK RATES & INFLATION:
   - Rely EXCLUSIVELY on the verified news provided above. Do NOT guess or invent interest rate decisions!

Structure your response in TWO sections with a TOPIC-BASED FORMAT:

1. 🌍 MONTHLY MARKET OVERVIEW
Organize this section into MAX 3 MAJOR TOPICS/THEMES that defined {current_month}.
For each topic:
- Use 3 relevant emojis at the start
- Write the topic title
- Write a 2-3 sentence factual summary with specific data points from the verified ground truth
- IMPORTANT: Do NOT use any $ tags in this section

2. 💼 PORTFOLIO IMPACT & OUTLOOK
Organize this section into MAX 5 TOPICS showing how the month's events impacted PORTFOLIO STOCKS listed above.
IMPORTANT: Focus EXCLUSIVELY on the tickers from the portfolio context provided above.
For each topic, if you have available tags from this list: {selected_tags_str}:
- Use 3 relevant emojis + $TAG
- Write a 2-3 sentence summary about real impact and outlook (respecting the ground truth direction)
- If no tags available, just use emojis without tags
{tag_instruction}

STRICT LIMITS:
- MAXIMUM 3 topics for MARKET OVERVIEW, 5 for PORTFOLIO IMPACT (total 8 topics max)
- MAXIMUM {MAX_TAGS_PER_POST} $ tags TOTAL across both sections
- Use $ prefix ONLY for the allowed tags listed above
- Focus on HIGH-IMPACT events that shaped the month
- Total character count must stay under 2200 for this AI section

Output format:
🌍 MONTHLY MARKET OVERVIEW

[emoji emoji emoji] Topic Title
Factual summary with data points...

[emoji emoji emoji] Topic Title
Factual summary with data points...

💼 PORTFOLIO IMPACT & OUTLOOK

[emoji emoji emoji] $TAG
Factual impact and outlook summary...

[emoji emoji emoji] Topic Title
Factual impact and outlook summary...
"""

    print(f"🤖 Generating monthly AI recap for {current_month}...")
    print(f"   Selected tags: {selected_tags_str}")

    recap_text = ""

    # Strategy A: Try Gemini models first
    if GENAI_AVAILABLE and api_key:
        client = None
        try:
            http_opts = build_http_options(types, timeout_seconds=55.0)
            client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        except Exception as e:
            print(f"⚠️ Could not initialize Gemini client: {e}")

        if client:
            config = None
            try:
                config = types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.4
                )
            except Exception as config_err:
                print(f"⚠️ Search tool unavailable: {config_err}")
                config = types.GenerateContentConfig(temperature=0.4)

            for model_name in models_to_try:
                try:
                    print(f"   Trying model: {model_name}...")
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=config
                    )
                    if response and response.text:
                        candidate = response.text.strip()
                        is_valid, reason = _validate_monthly_recap_coherence(candidate, ticker_directions)
                        if not is_valid:
                            print(f"   ⚠️ Candidate from {model_name} failed coherence check: {reason}")
                        else:
                            print(f"✅ Monthly recap generated using {model_name}!")
                            if API_TRACKER_AVAILABLE:
                                log_api_request(model_name, True, "monthly_recap")
                            recap_text = candidate
                            break
                    else:
                        print(f"⚠️ Empty response from {model_name}")
                        continue
                except Exception as model_error:
                    error_msg = str(model_error).lower()
                    print(f"⚠️ Model {model_name} failed: {model_error}")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, False, "monthly_recap")

                    # If 429 quota exhausted or tool error, try direct without tools
                    if ('429' in error_msg or 'quota' in error_msg or 'resource_exhausted' in error_msg) and config and getattr(config, 'tools', None):
                        try:
                            time.sleep(2.0)
                            response = client.models.generate_content(
                                model=model_name,
                                contents=prompt,
                                config=types.GenerateContentConfig(temperature=0.4)
                            )
                            if response and response.text:
                                candidate = response.text.strip()
                                is_valid, _ = _validate_monthly_recap_coherence(candidate, ticker_directions)
                                if is_valid:
                                    print(f"✅ Monthly recap generated using {model_name} (direct, no tools)!")
                                    if API_TRACKER_AVAILABLE:
                                        log_api_request(model_name, True, "monthly_recap")
                                    recap_text = candidate
                                    break
                        except Exception:
                            pass
                    continue

    # Strategy B: Fallback to Groq or Mistral if Gemini failed or was rate-limited
    if not recap_text:
        print("   ℹ️ Gemini unavailable or rate-limited. Falling back to Groq / Mistral for monthly recap generation...")
        recap_text = _generate_text_with_groq_or_mistral(
            prompt=prompt,
            system_prompt="You are a senior financial analyst. Output ONLY factual market recaps strictly adhering to the ground truth data provided."
        ) or ""

    if not recap_text:
        print("❌ All models failed for monthly recap")
        return ""

    # Post-process
    recap_text = _remove_intro_text(recap_text)
    recap_text = _remove_market_section_tags(recap_text)
    recap_text = _limit_tags_in_text(recap_text, selected_tags, MAX_TAGS_PER_POST)

    # Translate English → Italian (via Groq -> Mistral -> Gemini cascade)
    translated_text = _translate_monthly_recap_to_italian(recap_text, client=client if 'client' in locals() else None)

    # Auto-repair any remaining contradictory phrasing in translated Italian
    final_text = _repair_monthly_contradictions(translated_text, ticker_directions)

    # Final coherence verification
    is_valid, reason = _validate_monthly_recap_coherence(final_text, ticker_directions)
    if not is_valid:
        print(f"⚠️ Warning after translation and repair: {reason}")
    else:
        print("✅ Monthly recap passed all factual coherence checks!")

    return "\n" + final_text + "\n"


def generate_market_news_recap(max_tags=MAX_TAGS_PER_POST, excluded_tags=None, market_session=None, stock_data=None, benchmark_daily_data=None):
    """
    Generate AI-powered market news recap structured in 5 thematic emoji micro-topics:
    - EU Open: Macro sentiment, Calendar agenda, 2 Follower favorites (rotation), 1 Niche holding (rotation).
    - US Open: US/Global sentiment, Calendar agenda, 2 Follower favorites (rotation), 1 Niche holding (rotation).
    - US Close: Index wrap-up, 4 Top daily positive movers with verified catalysts/news.
    
    Args:
        max_tags: Maximum number of $ tags allowed in the AI output
        excluded_tags: List of tags already used elsewhere in the post
        market_session: Name of the current market session
        stock_data: Optional dictionary containing today's performance data
        benchmark_daily_data: Optional dictionary containing today's benchmark performance (SPX500, NSDQ100, etc.)
        
    Returns:
        str: Formatted news recap or empty string if API key not set
    """
    if not GENAI_AVAILABLE:
        print("⚠️  google-genai package not available, skipping AI news generation")
        return ""
    
    api_key = os.environ.get('GEMINI_API_KEY')
    
    if not api_key:
        print("⚠️  Warning: GEMINI_API_KEY not set, skipping AI news generation")
        return ""
    
    models_to_try = list(DEFAULT_GEMINI_MODELS)
    
    if not market_session:
        market_session = os.environ.get('MARKET_SESSION', 'Daily recap')
        
    EU_TICKERS = [
        'AZN.L', 'ENEL.MI', 'ENI.MI', 'PRY.MI', 'VOW3.DE', 'BESI.NV',
        'GLEN.L', 'TRIG.L', 'ULVR.L', 'WDEF.L', 'IQQL.DE', 'SX7PEX.DE', 'IEUR',
        'PPFB.DE'
    ]
    ASIA_EM_TICKERS = [
        '01211.HK', '1919.HK', '2318.HK', 'INDO.PA', 'VOF.L'
    ]
    EU_ASIA_TICKERS = EU_TICKERS + ASIA_EM_TICKERS
    US_TICKERS = [
        'NVDA', 'AMD', 'MSFT', 'AMZN', 'GOOG', 'GOOGL', 'PLTR', 'AVGO', 'TSM', 'MRVL', 'LLY',
        'ABBV', 'ABT.US', 'HUM', 'CCJ', 'WMT', 'ETOR', 'IB01.L'
    ]
    
    session_upper = market_session.upper()
    is_eu_open = "EUROPEAN" in session_upper and "OPEN" in session_upper
    is_us_open = ("U.S." in session_upper or "US" in session_upper) and "OPEN" in session_upper
    is_weekly = "WEEKLY" in session_upper
    is_us_close = not is_eu_open and not is_us_open and not is_weekly
    
    # Auto-fetch daily benchmarks if not provided
    if benchmark_daily_data is None:
        try:
            from finance_fetcher import fetch_benchmarks_daily_performance
            benchmark_daily_data = fetch_benchmarks_daily_performance()
        except Exception as b_err:
            print(f"   ℹ️ Benchmark daily performance note: {b_err}")
            benchmark_daily_data = {}
    
    try:
        from config import EMOJI_MAP
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        all_allowed_for_validation = list(PORTFOLIO_TICKERS.keys()) + ["SPX500", "NSDQ100", "GER40", "DJ30", "EURUSD"]
        
        selected_tags = []
        post_preferred_tags = None
        selected_tags_str = "None"
        tag_instruction = ""
        fresh_news_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
        from datetime import datetime as _dt
        
        # Determine selection and tags based on session (scrolling past silent holdings to fresh daily news)
        if is_eu_open:
            ordered_eu_favs, _ = _get_ordered_rotation_pools(EU_TICKERS, excluded_tags=excluded_tags, min_favorites_split=2)
            try:
                from tavily_search import select_tickers_with_fresh_news
                favs, fav_news = select_tickers_with_fresh_news(ordered_eu_favs, count=2, max_scan=12)
                fresh_news_by_ticker.update(fav_news)
            except Exception as sel_err:
                print(f"   ⚠️ Fresh news selection fallback (EU favs): {sel_err}")
                favs = ordered_eu_favs[:2]
            fav1 = favs[0] if len(favs) > 0 else 'AZN.L'
            fav2 = favs[1] if len(favs) > 1 else 'ENEL.MI'

            niche_excluded = list(excluded_tags or []) + [fav1, fav2]
            _, ordered_eu_asia_niche = _get_ordered_rotation_pools(EU_ASIA_TICKERS, excluded_tags=niche_excluded, min_favorites_split=0)
            try:
                from tavily_search import select_tickers_with_fresh_news
                niche, niche_news = select_tickers_with_fresh_news(ordered_eu_asia_niche, count=1, max_scan=12)
                fresh_news_by_ticker.update(niche_news)
            except Exception as sel_err:
                print(f"   ⚠️ Fresh news selection fallback (EU niche): {sel_err}")
                niche = ordered_eu_asia_niche[:1]
            niche1 = niche[0] if len(niche) > 0 else 'WDEF.L'

            # Use heavy European benchmark GER40 (DAX) or SPX500 instead of illiquid ETF
            macro_tag = 'GER40' if (_dt.utcnow().day % 2 == 0) else 'SPX500'
            selected_tags = [fav1, fav2, niche1]
            post_preferred_tags = [fav1, fav2, niche1, macro_tag]
            emoji_fav1 = EMOJI_MAP.get(fav1) or EMOJI_MAP.get(fav1.split('.')[0]) or '🔹'
            emoji_fav2 = EMOJI_MAP.get(fav2) or EMOJI_MAP.get(fav2.split('.')[0]) or '🔹'
            emoji_niche = EMOJI_MAP.get(niche1) or EMOJI_MAP.get(niche1.split('.')[0]) or '🔹'
            selected_tags_str = f"${fav1}, ${fav2}, ${niche1}, ${macro_tag}"
            tag_instruction = f"""
- REGOLA ASSOLUTA SUI TAG: devi usare ESATTAMENTE 4 tag con il simbolo $ nel testo: ${fav1}, ${fav2}, ${niche1}, ${macro_tag}. Non uno di meno, non uno di più.
- Inserisci ${macro_tag} nel Microtema 1 sul quadro macroeconomico. NON aggiungere il simbolo '$' a nessun altro indice (scrivi S&P 500, Nasdaq 100, DAX o Euro Stoxx 50 come testo semplice senza '$').
- Inserisci ${fav1}, ${fav2} e ${niche1} nei rispettivi microtemi dedicati aprendo direttamente con le news fresche del giorno (rating, accordi, sviluppi operativi delle ultime 24-36h).
"""
        elif is_us_open:
            ordered_us_favs, ordered_us_niche = _get_ordered_rotation_pools(US_TICKERS, excluded_tags=excluded_tags, min_favorites_split=2)
            heavy_us_titans = ['NVDA', 'AMD', 'PLTR', 'MSFT', 'AMZN', 'TSM', 'CCJ', 'LLY']
            try:
                from tavily_search import select_tickers_with_fresh_news
                favs, fav_news = select_tickers_with_fresh_news(ordered_us_favs, count=2, max_scan=10)
                fresh_news_by_ticker.update(fav_news)
            except Exception as sel_err:
                print(f"   ⚠️ Fresh news selection fallback (US favs): {sel_err}")
                favs = ordered_us_favs[:2]
            fav1 = favs[0] if len(favs) > 0 else 'NVDA'
            fav2 = favs[1] if len(favs) > 1 else 'MSFT'

            # Guarantee at least one heavy titan in US Open (preferring one with fresh daily news)
            if fav1 not in heavy_us_titans and fav2 not in heavy_us_titans:
                titan_pool = [t for t in ordered_us_favs if t in heavy_us_titans and t not in (excluded_tags or [])]
                if not titan_pool:
                    titan_pool = [t for t in heavy_us_titans if t in US_TICKERS and t not in (excluded_tags or [])]
                if titan_pool:
                    try:
                        from tavily_search import select_tickers_with_fresh_news
                        titan_picks, titan_news = select_tickers_with_fresh_news(titan_pool, count=1, max_scan=len(titan_pool))
                        if titan_picks:
                            fav1 = titan_picks[0]
                            fresh_news_by_ticker.update(titan_news)
                    except Exception:
                        fav1 = titan_pool[0]

            niche_candidates = [t for t in ordered_us_niche if t not in (fav1, fav2)]
            if not niche_candidates:
                niche_candidates = [t for t in US_TICKERS if t not in (fav1, fav2)]
            try:
                from tavily_search import select_tickers_with_fresh_news
                niche, niche_news = select_tickers_with_fresh_news(niche_candidates, count=1, max_scan=10)
                fresh_news_by_ticker.update(niche_news)
            except Exception as sel_err:
                print(f"   ⚠️ Fresh news selection fallback (US niche): {sel_err}")
                niche = niche_candidates[:1]
            niche1 = niche[0] if len(niche) > 0 else 'CCJ'

            macro_tag = 'SPX500' if (_dt.utcnow().day % 2 != 0) else 'NSDQ100'
            selected_tags = [fav1, fav2, niche1]
            post_preferred_tags = [fav1, fav2, niche1, macro_tag]
            emoji_fav1 = EMOJI_MAP.get(fav1) or EMOJI_MAP.get(fav1.split('.')[0]) or '🔹'
            emoji_fav2 = EMOJI_MAP.get(fav2) or EMOJI_MAP.get(fav2.split('.')[0]) or '🔹'
            emoji_niche = EMOJI_MAP.get(niche1) or EMOJI_MAP.get(niche1.split('.')[0]) or '🔹'
            selected_tags_str = f"${fav1}, ${fav2}, ${niche1}, ${macro_tag}"
            tag_instruction = f"""
- REGOLA ASSOLUTA SUI TAG: devi usare ESATTAMENTE 4 tag con il simbolo $ nel testo: ${fav1}, ${fav2}, ${niche1}, ${macro_tag}. Non uno di meno, non uno di più.
- Inserisci ${macro_tag} nel Microtema 1 sul sentiment di Wall Street. NON aggiungere il simbolo '$' a nessun altro indice nel Microtema 1.
- Inserisci ${fav1}, ${fav2} e ${niche1} nei rispettivi microtemi dedicati aprendo direttamente con le news fresche del giorno (upgrade, accordi, lanci o sviluppi delle ultime 24-36h).
"""
        elif is_us_close:
            top_gainers = _get_top_gainers_with_news(stock_data=stock_data, count=4)
            macro_heavy = "SPX500" if (_dt.utcnow().day % 2 == 0) else "NSDQ100"
            macro_change = benchmark_daily_data.get(macro_heavy, 0.0) if benchmark_daily_data else 0.0
            spx_change = benchmark_daily_data.get('SPX500', 0.0) if benchmark_daily_data else 0.0
            ndx_change = benchmark_daily_data.get('NSDQ100', 0.0) if benchmark_daily_data else 0.0
            
            gainers_filtered = [g for g in top_gainers if g['ticker'] != macro_heavy]
            selected_gainers = gainers_filtered[:3] if len(gainers_filtered) >= 3 else top_gainers[:3]
            g1 = selected_gainers[0] if len(selected_gainers) > 0 else {'ticker': 'NVDA', 'company_name': 'NVIDIA', 'daily_change': 0.0, 'news_snippet': 'NVIDIA guida il sentiment del mercato.'}
            g2 = selected_gainers[1] if len(selected_gainers) > 1 else {'ticker': 'MSFT', 'company_name': 'Microsoft', 'daily_change': 0.0, 'news_snippet': 'Microsoft consolida le posizioni.'}
            g3 = selected_gainers[2] if len(selected_gainers) > 2 else {'ticker': 'PLTR', 'company_name': 'Palantir', 'daily_change': 0.0, 'news_snippet': 'Palantir registra volumi importanti.'}
            for g_item in (g1, g2, g3):
                if g_item.get('fresh_articles'):
                    fresh_news_by_ticker[g_item['ticker']] = g_item['fresh_articles']
            
            emoji_g1 = EMOJI_MAP.get(g1['ticker']) or EMOJI_MAP.get(g1['ticker'].split('.')[0]) or '🔹'
            emoji_g2 = EMOJI_MAP.get(g2['ticker']) or EMOJI_MAP.get(g2['ticker'].split('.')[0]) or '🔹'
            emoji_g3 = EMOJI_MAP.get(g3['ticker']) or EMOJI_MAP.get(g3['ticker'].split('.')[0]) or '🔹'
            
            selected_tags = [macro_heavy, g1['ticker'], g2['ticker'], g3['ticker']]
            post_preferred_tags = list(selected_tags)
            selected_tags_str = f"${macro_heavy}, ${g1['ticker']}, ${g2['ticker']}, ${g3['ticker']}"
            g_descrs = f"${g1['ticker']} ({g1.get('daily_change', 0.0):+.2f}%), ${g2['ticker']} ({g2.get('daily_change', 0.0):+.2f}%), ${g3['ticker']} ({g3.get('daily_change', 0.0):+.2f}%)"
            tag_instruction = f"""
- REGOLA ASSOLUTA SUI TAG: devi usare ESATTAMENTE 4 tag con il simbolo $ nel testo: {selected_tags_str}. Non uno di meno, non uno di più.
- Inserisci ${macro_heavy} nel Microtema 1 per inquadrare la chiusura generale di Wall Street (${macro_heavy} {macro_change:+.2f}%, $SPX500 {spx_change:+.2f}%, $NSDQ100 {ndx_change:+.2f}%). Il tuo commento DEVE rispettare rigorosamente il segno e l'entità del movimento reale.
- Inserisci i 3 titoli del portafoglio in evidenza ({g_descrs}) nei rispettivi microtemi 2, 3, 4 dedicati spiegando le notizie fresche del giorno e i catalizzatori reali odierni.
- Nel Microtema 5 (Sguardo alla prossima seduta), se citi società per le trimestrali non comprese nei 4 tag autorizzati, usa solo il nome aziendale semplice SENZA il prefisso '$' (es. 'Microsoft', 'Alphabet') per NON superare la quota tassativa di 4 tag.
"""
        else:
            # Fallback for weekly recap
            selected_tags = _select_tags_for_rotation(max(0, max_tags - 1), excluded_tags, US_TICKERS)
            selected_tags_str = ', '.join([f'${tag}' for tag in selected_tags]) if selected_tags else "Nessuno"
            tag_instruction = f"- Usa esattamente {max_tags} tag con $ inclusi {selected_tags_str} e un indice $SPX500 o $NSDQ100."

        # Get all portfolio tickers for context with descriptions (exclude Russian stocks and closed/purged assets)
        excluded_tickers = {'MNODL.L', 'NVTKL.L', 'ANT.24-7', 'ANT', 'MELI', 'WCLD.L', 'WCLD'}
        portfolio_items = []
        for t, (_, descr) in PORTFOLIO_TICKERS.items():
            if t not in excluded_tickers:
                portfolio_items.append(f"{t} ({descr})")
        portfolio_context = ", ".join(portfolio_items)
        
        # Load previous history to avoid repetition
        history = load_recap_history() if GIST_STORAGE_AVAILABLE else []
        previous_topics_str = ""
        if history:
            previous_topics_str = "\nCRITICAL: DO NOT REPEAT the following news which were already reported recently:\n"
            for entry in history:
                previous_topics_str += f"- {entry['content'][:300]}...\n"
        
        # Temporal context
        from independent_fact_checker import get_current_temporal_context
        temporal_ctx = get_current_temporal_context(session_name=market_session, benchmark_daily_data=benchmark_daily_data)
        
        # Grounding with live Tavily + pre-screened RSS news
        tavily_grounding_section = ""
        live_news_for_verifier = None
        try:
            from tavily_search import get_live_market_news_context, is_tavily_available
            if is_tavily_available() or fresh_news_by_ticker:
                t_tickers = [t for t in (selected_tags or [])]
                t_news = get_live_market_news_context(
                    session_name=market_session,
                    tickers=t_tickers,
                    max_results=2,
                    pre_fetched_ticker_news=fresh_news_by_ticker or None,
                )
                if t_news:
                    live_news_for_verifier = t_news
                    tavily_grounding_section = f"""
=====================================================
NOTIZIE FINANZIARIE REALI & CATALIZZATORI DEL GIORNO (GROUND TRUTH WEB LIVE):
=====================================================
{t_news}
=====================================================
REGOLA D'USO TASSATIVA: Usa ESATTAMENTE queste notizie fresche e verificate come apertura OBBLIGATORIA di ogni paragrafo titolo.
Estrai i fatti concreti del giorno (chi ha promosso il titolo, target price, accordi commerciali, lanci, sviluppi normativi, variazioni di ricavi/stime). NON sostituire la notizia del giorno con descrizioni generiche aziendali!
"""
                    print(f"   🌐 Tavily/RSS Live Grounding: fornite notizie fresche al generatore ({len(t_news)} caratteri).")
        except Exception as tavily_err:
            print(f"   ℹ️ Tavily grounding note: {tavily_err}")

        # Build identity cards (only include static thesis for tickers lacking fresh news)
        holdings_fundamental_section = ""
        try:
            from portfolio_manager import PORTFOLIO_ASSETS_METADATA
            fundamental_lines = []
            for tag in (selected_tags or []):
                clean_tag = tag.replace("$", "").strip()
                meta = PORTFOLIO_ASSETS_METADATA.get(clean_tag) or PORTFOLIO_ASSETS_METADATA.get(clean_tag.split('.')[0])
                if meta:
                    div_note = "SÌ (distribuisce dividendi)" if meta.get("is_dividend_paying") else "NO (accumulazione, ZERO dividendi)"
                    has_fresh = bool(fresh_news_by_ticker.get(tag) or fresh_news_by_ticker.get(clean_tag))
                    if has_fresh:
                        fundamental_lines.append(
                            f"• ${tag}: {meta.get('name', tag)} — Settore: {meta.get('sector', '')} | Dividendi: {div_note}"
                        )
                    else:
                        cat_str = "; ".join(meta.get("upside_catalysts", [])[:2])
                        fundamental_lines.append(
                            f"• ${tag}: {meta.get('name', tag)} — Settore: {meta.get('sector', '')} | Dividendi: {div_note}\n"
                            f"  Contesto operativo: {cat_str}"
                        )
            if fundamental_lines:
                holdings_fundamental_section = (
                    "=====================================================\n"
                    "SCHEDA IDENTITÀ TITOLI IN EVIDENZA (solo vincoli identità/dividendi):\n"
                    "=====================================================\n" +
                    "\n".join(fundamental_lines) + "\n"
                    "=====================================================\n"
                )
        except Exception as meta_err:
            print(f"   ℹ️ Portfolio metadata grounding note: {meta_err}")

        temporal_ground_truth_header = f"""
=====================================================
INFORMAZIONI TEMPORALI TASSATIVE (GROUND TRUTH):
=====================================================
- DATA DI OGGI: {temporal_ctx['formatted_date']} (Anno solare: {temporal_ctx['year']})
- ORA LOCALE ITALIANA: {temporal_ctx['rome_time']}
- ORA A NEW YORK / WALL STREET: {temporal_ctx['ny_time']}
- STATO DEI MERCATI: {temporal_ctx['market_state']}
=====================================================
"""

        temporal_rules_us_close = f"""
- REGOLE TEMPORALI TASSATIVE PER CHIUSURA USA (US_CLOSE):
  * La seduta di Wall Street di oggi è DEFINITIVAMENTE CONCLUSA (mercati chiusi).
  * Tutti gli eventi, dati macro e decisioni di banche centrali della giornata sono GIÀ AVVENUTI nel passato.
  * È SEVERAMENTE VIETATO parlare al futuro di eventi di oggi (è tassativamente vietato scrivere: 'oggi deciderà', 'in attesa della decisione di oggi', 'si attende la riunione di stasera').
  * Parla di quanto accaduto oggi SOLO ED ESCLUSIVAMENTE AL PASSATO ('la Fed ha tagliato/mantenuto i tassi', 'la seduta ha visto...').
  * Se non conosci l'esito reale di una decisione di oggi con certezza assoluta, NON inventarlo e NON menzionare la decisione: concentrati sulle performance effettive e verificate dei titoli del nostro portafoglio.
"""

        benchmarks_close_ground_truth = f"""
=====================================================
DATI CHIUSURA INDICI WALL STREET OGGI (GROUND TRUTH ASSOLUTA):
=====================================================
- Indice primario da commentare: ${macro_heavy} ({macro_change:+.2f}%)
- S&P 500 ($SPX500): {spx_change:+.2f}%
- Nasdaq 100 ($NSDQ100): {ndx_change:+.2f}%
=====================================================
""" if is_us_close else ""

        if is_us_close:
            is_pos = (macro_change > 0.15) or (spx_change > 0.15 and ndx_change > 0.15)
            is_neg = (macro_change < -0.15) or (spx_change < -0.15 and ndx_change < -0.15)
            if is_pos:
                index_tone_rules_us_close = f"""
- REGOLA MATEMATICA E VERBALE SUL TONO DI CHIUSURA DEGLI INDICI (TASSATIVO E RIGIDO):
  * GLI INDICI DI WALL STREET HANNO CHIUSO LA SEDUTA IN RIALZO (${macro_heavy}: {macro_change:+.2f}%, $SPX500: {spx_change:+.2f}%, $NSDQ100: {ndx_change:+.2f}%).
  * È SEVERAMENTE E TASSATIVAMENTE VIETATO definire la seduta generale o di Wall Street come "in flessione", "in calo", "seduta negativa", "giornata negativa", "ha perso X%", "in territorio negativo", "chiudendo a -X%".
  * È TASSATIVAMENTE VIETATO invertire il segno positivo (+) trasformandolo in negativo (-) o dire che un indice positivo "ha perso".
  * DEVI descrivere la chiusura come positiva, in rialzo, con guadagni per i listini USA, citando esplicitamente la percentuale reale positiva con il segno + ({macro_change:+.2f}%).
  * Spiega i fattori reali che hanno sostenuto il rialzo dei mercati (dati economici, trimestrali, comparto tecnologico, flussi istituzionali).
  * NOTA BENE SUI SINGOLI TITOLI DEL PORTAFOGLIO: I singoli titoli (Microtemi 2, 3, 4) con variazione POSITIVA (+X.XX%) DEVONO essere descritti con formule positive (es. 'ottima performance', 'in rialzo', 'salito del...').
"""
                tone_rule_micro1 = f"Ricorda la REGOLA TASSATIVA SUL TONO: La seduta è stata POSITIVA / IN RIALZO (${macro_heavy}: {macro_change:+.2f}%, $SPX500: {spx_change:+.2f}%, $NSDQ100: {ndx_change:+.2f}%). Rispecchia fedelmente il segno positivo (+): è SEVERAMENTE VIETATO usare espressioni come 'in flessione', 'in calo', 'seduta negativa', 'giornata negativa', 'ha perso', 'chiudendo a -...'. DEVI descrivere la chiusura come positiva/in rialzo. Includi il tag ${macro_heavy}."
            elif is_neg:
                index_tone_rules_us_close = f"""
- REGOLA MATEMATICA E VERBALE SUL TONO DI CHIUSURA DEGLI INDICI (TASSATIVO E RIGIDO):
  * GLI INDICI DI WALL STREET HANNO CHIUSO LA SEDUTA IN CALO (${macro_heavy}: {macro_change:+.2f}%, $SPX500: {spx_change:+.2f}%, $NSDQ100: {ndx_change:+.2f}%).
  * È SEVERAMENTE VIETATO usare espressioni come "tono positivo", "tono complessivamente positivo", "chiusura positiva", "seduta positiva", "ottimismo", "rialzo", "guadagni", "in spolvero", "entusiasmo" per descrivere l'andamento dell'indice o di Wall Street.
  * DEVI descrivere la chiusura coerentemente con i numeri: seduta in calo, flessione, chiusura in territorio negativo, prese di beneficio, correzione, seduta pesante o debolezza dei listini, citando esplicitamente la percentuale reale negativa ({macro_change:+.2f}%).
  * NOTA BENE SUI SINGOLI TITOLI DEL PORTAFOGLIO: Il divieto sui toni positivi riguarda ESCLUSIVAMENTE l'indice macro e Wall Street nel Microtema 1. I singoli titoli o ETF del portafoglio (Microtemi 2, 3, 4) che hanno una variazione POSITIVA (+X.XX%) in controtendenza DEVONO essere descritti con formule positive (es. 'ottima performance', 'in rialzo', 'salito del...'). È SEVERAMENTE VIETATO definire 'in flessione' o 'in calo' un titolo con variazione percentuale positiva!
"""
                tone_rule_micro1 = f"Ricorda la REGOLA TASSATIVA SUL TONO: La seduta è stata IN CALO / FLESSIONE (${macro_heavy}: {macro_change:+.2f}%, $SPX500: {spx_change:+.2f}%, $NSDQ100: {ndx_change:+.2f}%). Rispecchia fedelmente il segno negativo (-): è SEVERAMENTE VIETATO inventare toni positivi, rialzi o guadagni per gli indici. DEVI descrivere la chiusura coerentemente con i numeri (calo, flessione, prese di beneficio). Includi il tag ${macro_heavy}."
            else:
                index_tone_rules_us_close = f"""
- REGOLA MATEMATICA E VERBALE SUL TONO DI CHIUSURA DEGLI INDICI (TASSATIVO E RIGIDO):
  * GLI INDICI DI WALL STREET HANNO CHIUSO POCO MOSSI (${macro_heavy}: {macro_change:+.2f}%, $SPX500: {spx_change:+.2f}%, $NSDQ100: {ndx_change:+.2f}%).
  * Descrivi la seduta come poco mossa / invariata / all'insegna della cautela / contrastata ({macro_change:+.2f}%).
  * Rispetta rigorosamente i numeri esatti senza inventare forti rally né forti crolli.
"""
                tone_rule_micro1 = f"Ricorda la REGOLA TASSATIVA SUL TONO: La seduta è stata poco mossa / invariata (${macro_heavy}: {macro_change:+.2f}%, $SPX500: {spx_change:+.2f}%, $NSDQ100: {ndx_change:+.2f}%). Rispecchia la cautela o l'andamento piatto. Includi il tag ${macro_heavy}."

            # Sguardo alla prossima seduta (Micro-tema 5) & Calendario trimestrali
            import market_calendar
            next_sess_info = market_calendar.get_next_trading_session_info(current_date=_dt.utcnow().date(), market="US")
            next_date = next_sess_info["next_date"]
            next_timing_phrase = next_sess_info["timing_phrase"]
            next_timing_short = next_sess_info["timing_short"]
            next_is_tomorrow = next_sess_info["is_tomorrow"]
            next_weekday_it = next_sess_info["next_weekday_it"]
            next_earnings = market_calendar.get_earnings_for_session(next_date)

            if next_earnings:
                earnings_items = [f"• {e['name']} ({e['ticker']}) - data annunciata: {next_sess_info['full_formatted_date']}" for e in next_earnings]
                earnings_gt_str = "\n".join(earnings_items)
                next_session_ground_truth_section = f"""
=====================================================
CALENDARIO TRIMESTRALI DELLA PROSSIMA SEDUTA ({next_timing_short}) [GROUND TRUTH CERTO]:
=====================================================
Le seguenti aziende del portafoglio hanno la pubblicazione dei conti confermata per questa data:
{earnings_gt_str}

REGOLA TASSATIVA SULLE TRIMESTRALI:
- Cita ESCLUSIVAMENTE le aziende sopra elencate per le trimestrali in uscita nella prossima seduta.
- È SEVERAMENTE E TASSATIVAMENTE VIETATO inventare trimestrali per qualsiasi altra azienda non presente in questa lista (es. non dire che NVDA, Apple, Tesla o altre riportano se non sono qui sopra)!
- Per rispettare il limite tassativo di 4 cashtag totali del post, cita queste aziende con il loro NOME AZIENDALE SEMPLICE (es. 'Microsoft', 'Alphabet') SENZA aggiungere il prefisso '$' se non fanno parte dei 4 tag selezionati ({selected_tags_str}).
=====================================================
"""
                micro5_focus_instruction = (
                    f"Commenta l'attesa del mercato per le trimestrali in arrivo: {', '.join([e['name'] for e in next_earnings])}. "
                    f"Spiega su cosa saranno puntati i riflettori degli investitori senza inventare numeri o stime non verificate."
                )
            else:
                next_session_ground_truth_section = f"""
=====================================================
CALENDARIO TRIMESTRALI DELLA PROSSIMA SEDUTA ({next_timing_short}) [GROUND TRUTH CERTO]:
=====================================================
NESSUNA AZIENDA DEL NOSTRO PORTAFOGLIO HA TRIMESTRALI IN PROGRAMMA PER QUESTA DATA ({next_sess_info['full_formatted_date']}).

REGOLA TASSATIVA SULLE TRIMESTRALI:
- È SEVERAMENTE E TASSATIVAMENTE VIETATO inventare che una qualsiasi azienda del nostro portafoglio (es. NVIDIA, Microsoft, Apple, Eli Lilly, ecc.) riporterà la trimestrale o pubblicherà i conti in questa data!
- Nel Microtema 5, concentrati ESCLUSIVAMENTE sui catalizzatori macroeconomici attesi in agenda, sulle decisioni/discorsi di politica monetaria, sulle aste di titoli di Stato o sulle aspettative per la riapertura dei listini.
=====================================================
"""
                micro5_focus_instruction = (
                    "Non ci sono trimestrali del nostro portafoglio in programma per questa data. "
                    "Concentrati sui catalizzatori macroeconomici attesi in agenda, discorsi di banchieri centrali, "
                    "aste obbligazionarie o sul clima e sentiment con cui apriranno i mercati."
                )

            temporal_rules_micro5 = f"""
- REGOLE TASSATIVE PER LO SGUARDO ALLA PROSSIMA SEDUTA (MICRO-TEMA 5):
  * FORMULAZIONE TEMPORALE RIGIDA: La prossima seduta di borsa è: "{next_timing_phrase}".
  * DIVIETO 'DOMANI' SE FINE SETTIMANA: Se oggi è venerdì o pre-festivo ({'OGGI È VENERDÌ' if not next_is_tomorrow else 'OGGI È INFRASETTIMANALE'}), è SEVERAMENTE VIETATO dire 'domani' o 'nella seduta di domani'. DEVI riferirti a '{next_weekday_it}' / 'alla riapertura della prossima settimana'!
  * ZERO RIPETIZIONI DELLA GIORNATA CHIUSA: È SEVERAMENTE VIETATO ripetere i numeri di chiusura, le variazioni percentuali o la rotazione settoriale della giornata appena terminata (già trattati nel Microtema 1). Il Microtema 5 deve guardare SOLO ED ESCLUSIVAMENTE IN AVANTI verso la prossima sessione!
  * NESSUNA INVENZIONE SULLE TRIMESTRALI: Rispetta scrupolosamente il Ground Truth sopra riportato.
"""
        else:
            index_tone_rules_us_close = ""
            tone_rule_micro1 = ""
            next_session_ground_truth_section = ""
            temporal_rules_micro5 = ""
            micro5_focus_instruction = ""
            next_timing_short = ""
            next_timing_phrase = ""

        news_of_the_day_rules = (
            "- REGOLA NOTIZIE TITOLI (NEWS FRESCHE DEL GIORNO VS DESCRIZIONI GENERICHE - TASSATIVO):\n"
            "  * APRI CON LA NOTIZIA DEL GIORNO: ogni paragrafo su un singolo titolo DEVE aprirsi con l'evento concreto delle ultime 24-36 ore presente nel Ground Truth sopra (upgrade/downgrade di analisti e nuovo target price, nuovo contratto/commessa, approvazione regolatoria, quotazione/M&A, dati di vendita mensili, flussi di settore odierni).\n"
            "  * VIETATE LE SCHEDE ENCICLOPEDICHE / EVERGREEN: È SEVERAMENTE VIETATO aprire o riempire il paragrafo con descrizioni generiche valide tutto l'anno come 'resta un pilastro', 'poggia su un portafoglio ordini', 'punta sui 30 Power Brands', 'garantisce accesso ai colossi del private equity', 'punta a 80 miliardi entro il 2030'.\n"
            "  * STOP ALL'ABUSO DELLE TRIMESTRALI (EARNINGS): cita una trimestrale SOLO SE i risultati sono usciti ESATTAMENTE OGGI (o ieri sera a mercato chiuso). Altrimenti parla esclusivamente delle novità correnti del giorno."
        )

        dynamic_greeting = _get_dynamic_greeting(session_upper)
        closing_question_instruction = _get_closing_question_instruction(session_upper)

        asset_identity_rules = (
            "- REGOLE IDENTITÀ ASSET (TASSATIVE): $WDEF.L è WisdomTree Europe Defence UCITS ETF "
            "(difesa e aerospazio UE, ad accumulazione, ZERO dividendi/cedole). È SEVERAMENTE VIETATO chiamarlo "
            "'WisdomTree Europe Equity Income', 'Windows Europe' o attribuirgli dividendi! "
            "$IQQL.DE è iShares Listed Private Equity UCITS ETF (Private Equity, es. KKR, Blackstone), NON World Quality. "
            "Nessuna menzione di XEON, MAU, SPCX, MELI, WCLD o ANT.24-7 / Anthropic (dismessi dal portafoglio)."
        )

        anti_platitude_rules = (
            "- REGOLA ANTI-BANALITÀ E NOTIZIE VERE (TASSATIVA E RIGIDA):\n"
            "  * È SEVERAMENTE VIETATO scrivere frasi fatte, banali, ovvie o prive di dati come: "
            "'continuiamo a seguire con estrema fiducia', 'la tesi rimane solida', 'sostenuta dalla forte domanda', "
            "'rappresenta una copertura strategica importante', 'continua ad offrire ottima stabilità', "
            "'pronti a gestire la volatilità', 'attendiamo sviluppi futuri', 'prospettive incoraggianti'.\n"
            "  * Ogni volta che citi un titolo del portafoglio, DEVI riportare NOTIZIE VERE, RECENTI e CONCRETE: numeri di bilancio, crescita percentuale, guidance, accordi vinti, buyback azionari, investimenti industriali o prodotti specifici.\n"
            "  * Se scrivi anche solo una frase generica o ovvia senza dati o fatti, il post risulterà inaccettabile e verrà bloccato dai filtri di conformità."
        )

        daily_cal_str = temporal_ctx.get("daily_macro_calendar") or ""
        daily_calendar_ground_truth = (
            f"\n=====================================================\n"
            f"AGENDA MACRO & TRIMESTRALI ODIERNA (GROUND TRUTH VERIFICATA):\n"
            f"=====================================================\n"
            f"{daily_cal_str}\n"
            f"REGOLA AGENDA: Cita SOLO eventi reali, orari italiani e stime presenti qui sopra. Se usi eventi marcati [GIÀ TRASCORSO], parlane al passato; se usi eventi marcati [IN AGENDA], parlane al futuro.\n"
            f"=====================================================\n"
        ) if (daily_cal_str and (is_eu_open or is_us_open)) else ""

        open_benchmarks_gt = ""
        if (is_eu_open or is_us_open) and benchmark_daily_data:
            b_lines = []
            if is_eu_open:
                if "GER40" in benchmark_daily_data:
                    b_lines.append(f"- DAX tedesco (GER40): {benchmark_daily_data['GER40']:+.2f}%")
                if "EUSTX50" in benchmark_daily_data:
                    b_lines.append(f"- Euro Stoxx 50 (EUSTX50): {benchmark_daily_data['EUSTX50']:+.2f}%")
                if "SPX500" in benchmark_daily_data:
                    b_lines.append(f"- S&P 500 chiusura USA precedente: {benchmark_daily_data['SPX500']:+.2f}%")
                if "NSDQ100" in benchmark_daily_data:
                    b_lines.append(f"- Nasdaq 100 chiusura USA precedente: {benchmark_daily_data['NSDQ100']:+.2f}%")
                if "CHINA50" in benchmark_daily_data:
                    b_lines.append(f"- China A50 / HK: {benchmark_daily_data['CHINA50']:+.2f}%")
            else:
                for k_sym, k_lbl in [("SPX500", "S&P 500"), ("NSDQ100", "Nasdaq 100"), ("DJ30", "Dow Jones"), ("GER40", "DAX europeo")]:
                    if k_sym in benchmark_daily_data:
                        b_lines.append(f"- {k_lbl}: {benchmark_daily_data[k_sym]:+.2f}%")
            if b_lines:
                open_benchmarks_gt = (
                    "\n=====================================================\n"
                    "DATI REALI INDICI DI RIFERIMENTO (GROUND TRUTH — NON INVERTIRE I SEGNI):\n"
                    "=====================================================\n"
                    + "\n".join(b_lines) + "\n"
                    + "Usa il simbolo '$' SOLO per il singolo indice autorizzato ($" + macro_tag + "); scrivi gli altri indici senza '$'.\n"
                    + "=====================================================\n"
                )

        # Build prompt for each specific session
        if is_eu_open:
            prompt = f"""Sei Andrea Ravalli, investitore privato italiano su eToro. Scrivi un post di buongiorno caldo, professionale e naturale sull'apertura dei mercati europei.
            {temporal_ground_truth_header}
            {open_benchmarks_gt}
            {daily_calendar_ground_truth}
            {tavily_grounding_section}
            {holdings_fundamental_section}
            Usa lo strumento Google Search per notizie finanziarie ed eventi delle ultime 12-24 ore sui mercati europei/asiatici e sui nostri titoli.

            LINEE GUIDA GENERALI:
            - Scrivi in ITALIANO naturale, fluido e colloquiale (come a compagni investitori che ti copiano). No toni accademici o robotici.
            - NON usare mai markdown per il grassetto (no **testo** o asterischi), solo testo semplice.
            - Parla direttamente in prima persona ("Nel nostro portafoglio...", "Monitoriamo...", "La mia strategia..."). Mai presentarsi col proprio nome nel testo!
            {asset_identity_rules}
            {anti_platitude_rules}
            {news_of_the_day_rules}
            - Inizia il messaggio ESATTAMENTE con: "{dynamic_greeting}"

            STRUTTURA RIGIDA DEI 5 MICROTEMI A EMOTICON (TASSATIVO):
            - NON USARE NUMERI PER ORDINARE I MICROTEMI (È SEVERAMENTE VIETATO usare elenchi numerati come '1)', '2)', '3)', '4)', '5)' o '1.', '2.').
            - OGNI microtema DEVE iniziare TASSATIVAMENTE con la sua emoticon dedicata all'inizio della prima riga:
              * Microtema 1 DEVE iniziare con: 🌍
              * Microtema 2 DEVE iniziare con: 📅
              * Microtema 3 DEVE iniziare con: {emoji_fav1}
              * Microtema 4 DEVE iniziare con: {emoji_fav2}
              * Microtema 5 DEVE iniziare con: {emoji_niche}
            - Se per qualsiasi motivo non sai cosa mettere, usa il simbolo di elenco '🔹'.
            - NON omettere mai l'emoticon a inizio riga per nessun microtema.

            🌍 MICRO-TEMA 1: Sentiment generale e avvio dei mercati europei
               Panoramica sintetica su apertura europea (DAX/Euro Stoxx 50), chiusura USA di ieri (S&P 500, Nasdaq) e listini asiatici. Includi ESCLUSIVAMENTE il tag ${macro_tag} con il simbolo '$' (nessun altro '$' in questo paragrafo).

            📅 MICRO-TEMA 2: Appuntamenti macroeconomici di oggi
               Cita gli appuntamenti concreti dall'AGENDA MACRO ODIERNA (es. dati EUR/GBP di stamattina, ZEW, vendite al dettaglio USA, banche centrali) con gli orari italiani e le stime reali, evitando frasi vaghe generiche.

            {emoji_fav1} MICRO-TEMA 3: ${fav1}
               Titolo europeo del portafoglio a rotazione. Riporta news fresche, contratti, rating o catalizzatori industriali concreti.

            {emoji_fav2} MICRO-TEMA 4: ${fav2}
               Secondo titolo europeo del portafoglio a rotazione. Notizie concrete e sviluppi operativi verificati.

            {emoji_niche} MICRO-TEMA 5: ${niche1}
               Titolo di diversificazione (EU o Asia/Emergenti) in portafoglio. Spiega catalizzatori reali e prospettive operative del giorno.

            {tag_instruction}
            - {closing_question_instruction}
            - Mantieni la lunghezza totale generata sotto i 1800 caratteri.

            Output format (ONLY return the plain text of the post in Italian):
            [Il tuo messaggio naturale in italiano]
            """

        elif is_us_open:
            prompt = f"""Sei Andrea Ravalli, investitore privato italiano su eToro. Scrivi un post caldo, professionale e naturale prima dell'apertura di Wall Street (U.S. market open).
            {temporal_ground_truth_header}
            {open_benchmarks_gt}
            {daily_calendar_ground_truth}
            {tavily_grounding_section}
            {holdings_fundamental_section}
            Usa lo strumento Google Search per notizie finanziarie ed eventi delle ultime 12-24 ore sui mercati americani e sui nostri titoli.

            LINEE GUIDA GENERALI:
            - Scrivi in ITALIANO naturale, fluido e colloquiale (come a compagni investitori che ti copiano). No toni accademici o robotici.
            - NON usare mai markdown per il grassetto (no **testo** o asterischi), solo testo semplice.
            - Parla direttamente in prima persona ("Nel nostro portafoglio...", "Oggi all'apertura guardiamo...", "La mia strategia..."). Mai presentarsi col proprio nome nel testo!
            {asset_identity_rules}
            {anti_platitude_rules}
            {news_of_the_day_rules}
            - Inizia il messaggio ESATTAMENTE con: "{dynamic_greeting}"

            STRUTTURA RIGIDA DEI 5 MICROTEMI A EMOTICON (TASSATIVO):
            - NON USARE NUMERI PER ORDINARE I MICROTEMI (È SEVERAMENTE VIETATO usare elenchi numerati come '1)', '2)', '3)', '4)', '5)' o '1.', '2.').
            - OGNI microtema DEVE iniziare TASSATIVAMENTE con la sua emoticon dedicata all'inizio della prima riga:
              * Microtema 1 DEVE iniziare con: 🗽
              * Microtema 2 DEVE iniziare con: 📅
              * Microtema 3 DEVE iniziare con: {emoji_fav1}
              * Microtema 4 DEVE iniziare con: {emoji_fav2}
              * Microtema 5 DEVE iniziare con: {emoji_niche}
            - Se per qualsiasi motivo non sai cosa mettere, usa il simbolo di elenco '🔹'.
            - NON omettere mai l'emoticon a inizio riga per nessun microtema.

            🗽 MICRO-TEMA 1: Sentiment generale con macro news
               Panoramica su futures di Wall Street, rendimenti obbligazionari Treasury a 10 anni e rotazione settoriale. Includi ESCLUSIVAMENTE il tag ${macro_tag} con '$'.

            📅 MICRO-TEMA 2: Appuntamenti del giorno che possono far variare l'indice
               Agenda e market movers della sessione americana usando i dati reali dell'AGENDA MACRO ODIERNA (orari CET e stime reali).

            {emoji_fav1} MICRO-TEMA 3: ${fav1}
               Titolo USA a rotazione tra i più interessanti per i follower. Approfondimento concreto con novità del giorno, partnership, chip AI, contratti cloud o guidance.

            {emoji_fav2} MICRO-TEMA 4: ${fav2}
               Secondo titolo USA a rotazione tra i più interessanti per i follower. Notizie fresche e catalizzatori operativi reali.

            {emoji_niche} MICRO-TEMA 5: ${niche1}
               Titolo USA tra quelli più di nicchia e diversificazione. Aggiornamento concreto sulla pipeline e tesi industriale del giorno.

            {tag_instruction}
            - {closing_question_instruction}
            - Mantieni la lunghezza totale generata sotto i 1800 caratteri.

            Output format (ONLY return the plain text of the post in Italian):
            [Il tuo messaggio naturale in italiano]
            """

        elif is_us_close:
            prompt = f"""Sei Andrea Ravalli, investitore privato italiano su eToro. Scrivi un resoconto serale caldo, professionale e naturale dopo la chiusura dei mercati USA (U.S. market close).
            {temporal_ground_truth_header}
            {benchmarks_close_ground_truth}
            {next_session_ground_truth_section}
            {temporal_rules_us_close}
            {temporal_rules_micro5}
            {index_tone_rules_us_close}
            {tavily_grounding_section}
            {holdings_fundamental_section}
            {previous_topics_str}

            LINEE GUIDA GENERALI:
            - La seduta di oggi è DEFINITIVAMENTE CONCLUSA: parla di quanto accaduto oggi ESCLUSIVAMENTE al PASSATO.
            - Il Microtema 5 guarda invece IN AVANTI verso la prossima seduta: usa le formule temporali e il calendario trimestrali indicati nel Ground Truth.
            - Scrivi in ITALIANO naturale, fluido e colloquiale (un resoconto serale sincero per i tuoi compagni investitori).
            - NON usare mai markdown per il grassetto (no **testo** o asterischi), solo testo semplice.
            - Parla direttamente in prima persona ("Chiudiamo la sessione...", "Nel nostro portafoglio...", "Oggi abbiamo osservato..."). Mai presentarsi col proprio nome nel testo!
            {asset_identity_rules}
            {anti_platitude_rules}
            {news_of_the_day_rules}
            - Inizia il messaggio ESATTAMENTE con: "{dynamic_greeting}"

            STRUTTURA RIGIDA DEI 5 MICROTEMI A EMOTICON (TASSATIVO):
            - NON USARE NUMERI PER ORDINARE I MICROTEMI (È SEVERAMENTE VIETATO usare elenchi numerati come '1)', '2)', '3)', '4)', '5)' o '1.', '2.').
            - OGNI microtema DEVE iniziare TASSATIVAMENTE con la sua emoticon dedicata all'inizio della prima riga:
              * Microtema 1 DEVE iniziare con: 🌆 (oppure 🔹)
              * Microtema 2 DEVE iniziare con: {emoji_g1}
              * Microtema 3 DEVE iniziare con: {emoji_g2}
              * Microtema 4 DEVE iniziare con: {emoji_g3}
              * Microtema 5 DEVE iniziare con: 🔮 (oppure 📅 o 🔹)
            - Se per qualsiasi motivo non sai cosa mettere, usa il simbolo di elenco '🔹'.
            - NON omettere mai l'emoticon a inizio riga per nessun microtema.

            🌆 MICRO-TEMA 1: Chiusura ufficiale Wall Street (${macro_heavy}: {macro_change:+.2f}%)
               Sintesi a bocce ferme dei numeri ufficiali di chiusura di Wall Street (${macro_heavy}: {macro_change:+.2f}%, $SPX500: {spx_change:+.2f}%, $NSDQ100: {ndx_change:+.2f}%).
               Spiega i driver macroeconomici e monetari che hanno guidato la seduta (rendimenti obbligazionari Treasury, dati macroeconomici, dollaro). Concentrati sui dati oggettivi della giornata senza anticipare o fare divagazioni su rotazioni settoriali o strategie di portafoglio.
               {tone_rule_micro1}

            REGOLA CRITICA SULLA FRESCHEZZA DELLE NOTIZIE:
            - Per ogni titolo, privilegia le notizie della giornata odierna o di ieri (accordi, partnership, rating, sviluppi operativi). Se non ci sono trimestrali di oggi, NON citare trimestrali passate.
            - Se il news_snippet include una data [Fonte: YYYY-MM-DD], usala per verificare che sia recente. Se non è recente, spiega il movimento con dati di mercato (volumi, settore, flussi) anziché con notizie stale.
            - MAI presentare una notizia di 3-5 giorni fa come se fosse il catalizzatore della sessione odierna.

            {emoji_g1} MICRO-TEMA 2: ${g1['ticker']} ({g1['daily_change']:+.2f}%)
               {_format_us_close_stock_microtopic_instruction(1, g1)}

            {emoji_g2} MICRO-TEMA 3: ${g2['ticker']} ({g2['daily_change']:+.2f}%)
               {_format_us_close_stock_microtopic_instruction(2, g2)}

            {emoji_g3} MICRO-TEMA 4: ${g3['ticker']} ({g3['daily_change']:+.2f}%)
               {_format_us_close_stock_microtopic_instruction(3, g3)}

            🔮 MICRO-TEMA 5: Sguardo alla prossima seduta ({next_timing_short}) & Catalizzatori
               Guarda in avanti verso {next_timing_phrase}.
               {micro5_focus_instruction}
               Ricorda: è SEVERAMENTE VIETATO ripetere la chiusura di oggi o la rotazione settoriale passata. Se citi società per le trimestrali non comprese nei 4 tag autorizzati, usa solo il nome aziendale semplice senza '$'.

            {tag_instruction}
            - {closing_question_instruction}
            - Mantieni la lunghezza totale generata sotto i 1800 caratteri.

            Output format (ONLY return the plain text of the post in Italian):
            [Il tuo messaggio naturale in italiano]
            """

        elif "WEEKLY" in session_upper and "SAT" in session_upper:
            prompt = f"""Sei Andrea Ravalli, investitore privato italiano su eToro. Scrivi un post di fine settimana (Weekly Recap - Sabato).
            {temporal_ground_truth_header}
            {tavily_grounding_section}
            {holdings_fundamental_section}
            CONTESTO PORTAFOGLIO: {portfolio_context}
            {asset_identity_rules}
            {anti_platitude_rules}
            {news_of_the_day_rules}
            - Inizia con: "{dynamic_greeting}"
            - Fai un bilancio sincero di cosa ha guidato il portafoglio in questa settimana, menzionando i movimenti principali con fatti e numeri precisi.
            - {tag_instruction}
            - {closing_question_instruction}
            - Mantieni sotto i 1800 caratteri.
            Output format: [Il tuo messaggio naturale in italiano]
            """

        elif "WEEKLY" in session_upper and "SUN" in session_upper:
            prompt = f"""Sei Andrea Ravalli, investitore privato italiano su eToro. Scrivi un post domenicale (Weekly Outlook - Domenica).
            {temporal_ground_truth_header}
            {tavily_grounding_section}
            {holdings_fundamental_section}
            CONTESTO PORTAFOGLIO: {portfolio_context}
            {asset_identity_rules}
            {anti_platitude_rules}
            {news_of_the_day_rules}
            - Inizia con: "{dynamic_greeting}"
            - Metti in evidenza i catalizzatori principali della settimana entrante con dati precisi.
            - {tag_instruction}
            - {closing_question_instruction}
            - Mantieni sotto i 1800 caratteri.
            Output format: [Il tuo messaggio naturale in italiano]
            """

        else:
            prompt = f"""Sei Andrea Ravalli, investitore privato italiano su eToro. Scrivi un resoconto di mercato per i tuoi follower.
            {temporal_ground_truth_header}
            {tavily_grounding_section}
            {holdings_fundamental_section}
            CONTESTO PORTAFOGLIO: {portfolio_context}
            {asset_identity_rules}
            {anti_platitude_rules}
            {news_of_the_day_rules}
            - Inizia con: "{dynamic_greeting}"
            - {tag_instruction}
            - {closing_question_instruction}
            - Mantieni sotto i 1800 caratteri.
            Output format: [Il tuo messaggio naturale in italiano]
            """
        
        print("🤖 Generating AI market news recap...")
        print(f"   Selected tags for this post: {selected_tags_str}")
        
        # Skip Google Search tool when Tavily live grounding is already present (avoids Free Tier 429 tool churn)
        if tavily_grounding_section:
            print("   🌐 Using Tavily Live Grounding directly (skipping redundant Google Search tool calls).")
            config = types.GenerateContentConfig(temperature=0.7)
        else:
            config = None
            try:
                config = types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.7
                )
            except Exception as config_err:
                print(f"⚠️ Could not initialize Google Search tool: {config_err}")
                config = types.GenerateContentConfig(temperature=0.7)

        def _finalize_recap_candidate(raw_text: str, model_name_used: str) -> Optional[str]:
            recap_text = _remove_intro_text(raw_text.strip())
            recap_text = _remove_market_section_tags(recap_text)
            recap_text = _limit_tags_in_text(
                recap_text,
                all_allowed_for_validation,
                max_tags,
                preferred_tags=post_preferred_tags,
            )
            recap_text = _clean_robotic_phrases(recap_text)
            recap_text = ensure_thematic_emojis(recap_text, session_name=market_session)

            approved, verified_text = _run_post_verification(
                recap_text,
                primary_ticker=selected_tags[0] if selected_tags else None,
                session_name=market_session or "Daily recap",
                generator_model=model_name_used,
                max_tags=max_tags,
                allowed_tickers=all_allowed_for_validation,
                benchmark_daily=benchmark_daily_data,
                stock_data=stock_data,
                preferred_tags=post_preferred_tags,
                live_news_context=live_news_for_verifier,
            )
            if not approved or not verified_text:
                return None

            recap_text = _limit_tags_in_text(
                verified_text,
                all_allowed_for_validation,
                max_tags,
                preferred_tags=post_preferred_tags,
            )
            recap_text = ensure_thematic_emojis(recap_text, session_name=market_session)
            if selected_tags:
                update_rotation_history(selected_tags)
            if GIST_STORAGE_AVAILABLE:
                save_to_history(recap_text)
            return "\n" + recap_text + "\n"

        # Try each model until one works
        last_error = None
        for model_name in models_to_try:
            try:
                print(f"   Trying model: {model_name}...")
                
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config
                )
                
                if response and response.text:
                    print(f"✅ AI news recap generated successfully using {model_name}!")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "daily_recap")
                    finalized = _finalize_recap_candidate(response.text, model_name)
                    if finalized is None:
                        print(f"⚠️ Market news recap rejected by verifier ({model_name}), trying next model...")
                        continue
                    return finalized
                else:
                    print(f"⚠️  Empty response from {model_name}, trying next model...")
                    continue
                    
            except Exception as model_error:
                error_msg = str(model_error).lower()
                print(f"⚠️  Model {model_name} failed: {model_error}")
                if API_TRACKER_AVAILABLE:
                    log_api_request(model_name, False, "daily_recap")
                
                # 429 QUOTA / RATE LIMIT — pause before cascading
                if '429' in error_msg or 'quota' in error_msg or 'resource_exhausted' in error_msg:
                    if config and getattr(config, 'tools', None):
                        print(f"   ℹ️ Model {model_name} search tool rate-limited (429), trying without search tool...")
                        try:
                            time.sleep(2.0)
                            response = client.models.generate_content(
                                model=model_name,
                                contents=prompt,
                                config=types.GenerateContentConfig(temperature=0.7)
                            )
                            if response and response.text:
                                print(f"✅ AI news recap generated successfully using {model_name} (direct, no tools)!")
                                if API_TRACKER_AVAILABLE:
                                    log_api_request(model_name, True, "daily_recap")
                                finalized = _finalize_recap_candidate(response.text, model_name)
                                if finalized is not None:
                                    return finalized
                        except Exception as e_notools:
                            print(f"   Direct attempt without tools for {model_name} also failed: {e_notools}")

                    print(f"   ⏳ Model {model_name} quota/rate limited (429). Pausing 6s before cascading...")
                    time.sleep(6.0)
                    last_error = model_error
                    continue

                if '503' in error_msg or 'unavailable' in error_msg:
                    max_503_retries = 2
                    retry_wait_secs = 5
                    for attempt in range(1, max_503_retries + 1):
                        print(f"   503 on {model_name} (retry {attempt}/{max_503_retries}), waiting {retry_wait_secs}s...")
                        time.sleep(retry_wait_secs)
                        try:
                            response = client.models.generate_content(
                                model=model_name,
                                contents=prompt,
                                config=config
                            )
                            if response and response.text:
                                print(f"✅ AI news recap generated (after 503 retry {attempt}) using {model_name}!")
                                if API_TRACKER_AVAILABLE:
                                    log_api_request(model_name, True, "daily_recap")
                                finalized = _finalize_recap_candidate(response.text, model_name)
                                if finalized is None:
                                    print(f"   ⚠️ Draft from {model_name} rejected by verification gate after 503 retry.")
                                    break
                                return finalized
                        except Exception as e2:
                            retry_msg = str(e2).lower()
                            if '503' not in retry_msg and 'unavailable' not in retry_msg:
                                print(f"   Non-503 error on 503-retry {attempt}: {e2}")
                                break  # different error, stop retrying this model
                    last_error = model_error
                    continue
                
                time.sleep(2)
                
                # 404 NOT_FOUND may include "not supported" in the message — check for actual
                # tool-compatibility issues (not just model not found) by excluding 404 errors
                is_tool_issue = ('not supported' in error_msg or 'invalid' in error_msg) and '404' not in error_msg
                if is_tool_issue:
                    print(f"   Model {model_name} might not support search tools, trying without...")
                    try:
                        response = client.models.generate_content(
                            model=model_name,
                            contents=prompt
                        )
                        if response and response.text:
                            print(f"✅ AI news recap generated successfully (without tools) using {model_name}!")
                            if API_TRACKER_AVAILABLE:
                                log_api_request(model_name, True, "daily_recap")
                            finalized = _finalize_recap_candidate(response.text, model_name)
                            if finalized is None:
                                print(f"   ⚠️ Draft from {model_name} (without tools) rejected by verification gate.")
                                continue
                            return finalized
                    except Exception as e2:
                        print(f"   Retry failed: {e2}")
                
                if 'quota' in error_msg or 'resource_exhausted' in error_msg or '429' in error_msg:
                    print(f"   Quota exceeded for {model_name}, trying next model...")
                    last_error = model_error
                    continue
                else:
                    last_error = model_error
                    continue
        
        # All models failed
        print(f"❌ All models failed. Last error: {last_error}")
        print("💡 Tip: Wait a few minutes for quota reset, or check your API key at https://makersuite.google.com/")
        return ""
            
    except Exception as e:
        print(f"❌ Error generating AI news recap: {e}")
        print(f"Error type: {type(e).__name__}")
        return ""



def get_why_copy_message(five_year_return=168, avg_yearly_return=15, benchmark_performance=None, market_session=''):
    """
    Returns the fixed message explaining why to copy this portfolio.
    Only includes the @AndreaRavalli tag in U.S. market close session to avoid notification spam on other sessions.
    
    Args:
        five_year_return: Total return since strategy change (fallback 168%)
        avg_yearly_return: CAGR - Compound Annual Growth Rate (fallback 15%)
        benchmark_performance: Dict of {etoro_ticker: performance_value}
        market_session: Current market session name
    
    Returns:
        str: Formatted fixed message with performance data
    """
    # Calculate years to double using Rule of 72
    time_to_double = 72 / avg_yearly_return if avg_yearly_return > 0 else 0
    
    benchmark_lines = ""
    if benchmark_performance:
        for ticker, perf in benchmark_performance.items():
            # Calculate the difference (delta) between our return and benchmark
            delta = five_year_return - perf
            if delta >= 0:
                benchmark_lines += f"✅ VS {ticker}: {delta:+.0f}% (sovraperformance)\n"
            else:
                benchmark_lines += f"📊 VS {ticker}: {delta:+.0f}%\n"
    else:
        # Fallback if no data
        benchmark_lines = "✅ Confronto storico attivo vs S&P500, MSCI World ed Euro Stoxx 50"

    message = f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━
💡 PERCHÉ COPIARE QUESTO PORTAFOGLIO?

📈 STORICO DELLE PERFORMANCE:
+{five_year_return:.0f}% dal cambio di strategia (2020)
~{avg_yearly_return:.0f}% CAGR (rendimento annuo composto)
Raddoppio del capitale stimato in ~{time_to_double:.1f} anni

✅ PUNTI DI FORZA DELLA STRATEGIA:
• Zero leva finanziaria: solo azioni reali ed ETF fisici
• Diversificazione globale su 3 continenti (USA, Europa, Asia)
• Megatrend strutturali (AI, Semiconduttori, Sanità, Energia & Difesa)
• Gestione attiva dei pesi e controllo del rischio (Risk Score contenuto)

📊 DIFFERENZIALE RISPETTO AI BENCHMARK (Dal 2020):
{benchmark_lines.strip()}

🌐 Hub & Analisi Completa Portafoglio (Dividendi, Metriche, Simulatori):
https://giga89.github.io/portfolio-daily-recap/
━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
    return message


def generate_decision_post(
    recent_closes_text: str,
    current_weights: dict = None,
    history_stats_text: str = '',
) -> str:
    """
    Generate a "decision of the week" post explaining recent trading choices.
    Uses Gemini to write an empathetic, transparent narrative for copiers.

    Args:
        recent_closes_text: Text summary of recently closed positions (from etoro_history)
        current_weights: Current portfolio weights {ticker: %} from BullAware
        history_stats_text: Short stats summary from etoro_history

    Returns:
        str: Formatted post text, or empty string on failure
    """
    if not GENAI_AVAILABLE:
        return ""

    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key:
        return ""

    models_to_try = list(DEFAULT_GEMINI_MODELS)

    weights_context = ""
    if current_weights:
        top_holdings = sorted(current_weights.items(), key=lambda x: x[1], reverse=True)[:8]
        weights_context = "Current top holdings: " + ", ".join(
            f"{t} ({w:.1f}%)" for t, w in top_holdings
        )

    prompt = f"""You are Andrea Ravalli, an Italian private investor sharing your eToro portfolio journey with your copiers.
You are transparent, humble, and data-driven. You write in a warm, personal tone — like you're talking to friends who trust you with their money.

TODAY'S TASK: Write a "Decision of the Week" post explaining your recent trading decisions.

RECENT CLOSED POSITIONS (last 30 days):
{recent_closes_text if recent_closes_text else 'No recent closes.'}

{weights_context}

PORTFOLIO HISTORY CONTEXT:
{history_stats_text if history_stats_text else ''}

Write a post (max 1400 characters) in ITALIAN that:
1. Opens with a personal, relatable hook (1-2 sentences about the market mood this week)
2. Explains 1-2 specific decisions you made (why you exited or held, what you were thinking)
3. Connects emotionally with copiers ("so che vederlo in rosso fa male, ma...")
4. Ends with your forward-looking thesis (what you're watching next)

TONE: Transparent, confident but humble, empathetic. Never overconfident.
AVOID: Generic phrases, vague claims, percentage promises.
FORMAT: Plain text, no HTML. Use emojis naturally (2-3 max). No bullet lists.

Output ONLY the post text, no introduction or explanation."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(temperature=0.85)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                if response and response.text:
                    print(f"✅ Decision post generated with {model_name}")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "decision_post")
                    raw_text = _clean_robotic_phrases(response.text.strip())
                    approved, verified_text = _run_post_verification(
                        raw_text,
                        session_name="Decision post",
                        generator_model=model_name,
                    )
                    if not approved or not verified_text:
                        print(f"⚠️ Decision post rejected by verifier ({model_name}), trying next model...")
                        continue
                    return verified_text
            except Exception as exc:
                print(f"⚠️ Decision post model {model_name} failed: {exc}")
                time.sleep(1)

        print("❌ All models failed for decision post")
        return ""

    except Exception as exc:
        print(f"❌ Error generating decision post: {exc}")
        return ""


def generate_empathy_post(
    portfolio_perf: float,
    weekly_perf: float = None,
    market_context: str = '',
    history_stats_text: str = '',
) -> str:
    """
    Generate an empathetic post for copiers during tough market periods or to celebrate gains.
    Connects emotionally, explains the long-term view, and reinforces trust.

    Args:
        portfolio_perf: Current cumulative portfolio performance % (e.g. 156.0)
        weekly_perf: Weekly performance % (negative = drawdown week)
        market_context: Brief market summary for context
        history_stats_text: Short stats from etoro history

    Returns:
        str: Formatted post text, or empty string on failure
    """
    if not GENAI_AVAILABLE:
        return ""

    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key:
        return ""

    models_to_try = list(DEFAULT_GEMINI_MODELS)

    # Determine emotional context
    if weekly_perf is not None and weekly_perf < -2:
        mood = f"difficult week (portfolio: {weekly_perf:+.1f}% this week)"
        angle = "reassure copiers, explain the bigger picture, normalize short-term pain"
    elif weekly_perf is not None and weekly_perf > 3:
        mood = f"strong week (portfolio: {weekly_perf:+.1f}% this week)"
        angle = "celebrate the gain, remind that discipline drove it, stay humble and grounded"
    else:
        mood = "typical market week"
        angle = "check in with copiers, reinforce the strategy thesis, share your mindset"

    prompt = f"""You are Andrea Ravalli, an Italian private investor on eToro sharing your journey with your copiers.
You have been investing since 2020 and your portfolio is up ~{portfolio_perf:.0f}% cumulative.
You are transparent, humble, and human. You write like you're talking to friends.

TODAY'S TASK: Write a warm, empathetic weekly check-in post.

CURRENT CONTEXT:
- Portfolio cumulative return: +{portfolio_perf:.0f}%
- This week's mood: {mood}
- Your angle: {angle}
- Market context: {market_context if market_context else 'Mixed global markets'}
- Portfolio history note: {history_stats_text[:200] if history_stats_text else ''}

Write a post (max 1200 characters) in ITALIAN that:
1. Opens with a human, relatable moment (something you felt or observed this week)
2. Addresses how the week felt for copiers and validates their emotions
3. Zooms out to the bigger picture (the long-term strategy, the "why")
4. Closes with one concrete thing you are watching next week

TONE: Warm, honest, personal. Like a weekly letter to people who trust you.
AVOID: Generic motivational quotes, exaggerated claims, financial advice promises.
FORMAT: Plain text. 2-4 natural emojis. No bullet lists. Conversational paragraphs.

Output ONLY the post text, no introduction or explanation."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(temperature=0.90)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                if response and response.text:
                    print(f"✅ Empathy post generated with {model_name}")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "empathy_post")
                    raw_text = _clean_robotic_phrases(response.text.strip())
                    approved, verified_text = _run_post_verification(
                        raw_text,
                        session_name="Empathy post",
                        generator_model=model_name,
                    )
                    if not approved or not verified_text:
                        print(f"⚠️ Empathy post rejected by verifier ({model_name}), trying next model...")
                        continue
                    return verified_text
            except Exception as exc:
                print(f"⚠️ Empathy post model {model_name} failed: {exc}")
                time.sleep(1)

        print("❌ All models failed for empathy post")
        return ""

    except Exception as exc:
        print(f"❌ Error generating empathy post: {exc}")
        return ""


COPY_TRADING_ETORO_THEMES = [
    {
        "id": "spx500_alpha",
        "title": "Alpha Attivo vs S&P 500 Passivo",
        "tickers": ["SPX500", "NVDA", "MSFT"],
        "angle": (
            "Perché copiare una strategia attiva e diversificata rispetto alla semplice replica passiva dell'indice $SPX500. "
            "Evidenzia l'Alpha storico generato dal 2020 sovrappesando campioni strutturali come $NVDA e $MSFT "
            "e gestendo attivamente il rischio per attutire le correzioni."
        ),
        "fallback_angle": "Confronto attivo con l'indice $SPX500 e selezione disciplinata di leader come $NVDA e $MSFT.",
        "header_prefix": "💡 ALPHA & GESTIONE ATTIVA SU eToro:",
        "hook": (
            "Molti investitori scelgono la replica passiva dell'indice $SPX500 come base del portafoglio. "
            "Ma nei cicli di mercato complessi, la vera differenza la fa la gestione attiva: "
            "selezionare campioni con moat insormontabili come $NVDA e $MSFT e gestire la liquidità per attutire i ribassi genera valore nel tempo."
        ),
        "body": (
            "Attraverso il Copy Trading su eToro puoi replicare in tempo reale e in proporzione ogni nostra operazione. "
            "Un'opportunità per agganciare la crescita a un metodo che punta a sovraperformare il mercato nel medio-lungo termine, "
            "con zero commissioni di gestione e piena libertà di avviare o fermare la copia con il capitale desiderato."
        ),
        "cta": "Preferisci una strategia totalmente passiva su indici o credi che la gestione attiva di qualità crei valore aggiunto nel tempo? Parliamone nei commenti! 👇",
    },
    {
        "id": "ai_secular_megatrend",
        "title": "Megatrend Intelligenza Artificiale & Cloud",
        "tickers": ["NVDA", "PLTR", "TSM"],
        "angle": (
            "Perché investire nell'infrastruttura reale dell'AI invece di inseguire mode passeggere: "
            "computing ($NVDA), fonderie avanzate ($TSM) e software enterprise ($PLTR). "
            "Chiedi quale anello della filiera ha il vantaggio competitivo più duraturo."
        ),
        "fallback_angle": "Esposizione strategica ai leader dell'infrastruttura AI ($NVDA, $PLTR, $TSM).",
        "header_prefix": "🌐 MEGATREND & INNOVAZIONE SU eToro:",
        "hook": (
            "L'Intelligenza Artificiale non è una moda passeggera, ma una rivoluzione infrastrutturale che trasformerà l'economia per i prossimi decenni. "
            "Invece di rincorrere speculazioni effimere, la nostra allocazione punta sui veri nodi della filiera: "
            "il computing di $NVDA, le fonderie avanzate di $TSM e le soluzioni enterprise di $PLTR."
        ),
        "body": (
            "Grazie al Copy Trading su eToro puoi esporti a questo megatrend tecnologico in modo ponderato e professionale a leva zero. "
            "I ribilanciamenti e la gestione delle posizioni avvengono automaticamente sul tuo conto in proporzione esatta al budget scelto."
        ),
        "cta": "Quale tra hardware, fonderie o software enterprise consideri il segmento più insostituibile nei prossimi 5 anni? Dì la tua qui sotto 👇",
    },
    {
        "id": "risk_management_score3",
        "title": "Gestione del Rischio & Zero Leva",
        "tickers": ["MSFT", "AMZN", "IB01.L"],
        "angle": (
            "Affronta l'obiezione reale di chi ha copiato trader troppo aggressivi: perché perdere il 50% richiede un +100% per tornare in pari. "
            "100% posizioni senza leva speculativa e bilanci solidi come $MSFT e $AMZN per reggere i ribassi."
        ),
        "fallback_angle": "Protezione del capitale, Risk Score contenuto e 100% zero leva con campioni dai bilanci solidi come $MSFT e $AMZN.",
        "header_prefix": "🛡️ GESTIONE DEL RISCHIO SU eToro:",
        "hook": (
            "La prima regola per far correre l'interesse composto non è cercare il colpo a breve termine, ma evitare perdite rovinose nei momenti di turbolenza. "
            "Con un Risk Score contenuto e controllato su eToro e il 100% di posizioni senza leva finanziaria, la priorità è la conservazione del capitale."
        ),
        "body": (
            "Ancoriamo il portafoglio a fortezze con flussi di cassa solidissimi come $MSFT e $AMZN. "
            "Replicando la strategia con il Copy Trading su eToro ottieni una copertura bilanciata e trasparente, con liquidità immediata e pieno controllo sul tuo capitale."
        ),
        "cta": "Quanto pesa per te la protezione del capitale e la gestione del drawdown rispetto alla ricerca del massimo rendimento volatile? Scrivimelo nei commenti 👇",
    },
    {
        "id": "real_track_record_consistency",
        "title": "Trasparenza Totale & Storico Certificato dal 2020",
        "tickers": ["SPX500", "PLTR", "CCJ"],
        "angle": (
            "Su eToro parlano i numeri pubblici e verificati: storico mensile aperto dal 2020, win ratio solido e drawdown gestiti "
            "con disciplina rispetto all'indice $SPX500. Metodo e trasparenza totale su posizioni di convinzione come $PLTR e $CCJ."
        ),
        "fallback_angle": "Storico reale pubblico su eToro, win ratio solido e gestione disciplinata rispetto a $SPX500 con $PLTR e $CCJ.",
        "header_prefix": "🎯 TRASPARENZA & STORICO REALE SU eToro:",
        "hook": (
            "Sui mercati finanziari le promesse non contano: contano solo i dati pubblici, verificabili e testati nel tempo. "
            "Su eToro ogni dato della strategia è pubblico e verificabile: storico mensile trasparente, "
            "win ratio solido e gestione disciplinata dei cicli di mercato rispetto all'indice $SPX500."
        ),
        "body": (
            "Le posizioni di convinzione su driver strategici come $PLTR e l'energia di $CCJ sono frutto di disciplina e analisi fondamentale continua. "
            "Con il Copy Trading su eToro puoi replicare con un semplice clic una gestione rodata sul campo nel lungo termine."
        ),
        "cta": "Cosa guardi per prima cosa quando analizzi un portafoglio: la performance degli ultimi 30 giorni o la solidità dello storico pluriennale? 👇",
    },
    {
        "id": "diversification_energy_pharma",
        "title": "Decorrelazione Intelligente: Oltre la Sola Tecnologia",
        "tickers": ["SPX500", "CCJ", "LLY"],
        "angle": (
            "La trappola dei portafogli troppo concentrati solo su tech o passivi su $SPX500. "
            "La nostra forza è la diversificazione reale: energia nucleare strategica con $CCJ per alimentare l'era digitale "
            "e innovazione farmaceutica anticiclica con $LLY per generare sovraperformance in ogni fase del ciclo."
        ),
        "fallback_angle": "Diversificazione concreta tra energia nucleare ($CCJ) e pharma difensivo ($LLY) per superare l'indice $SPX500.",
        "header_prefix": "⚖️ DECORRELAZIONE INTELLIGENTE SU eToro:",
        "hook": (
            "Concentrare tutto il capitale solo su titoli tech o sull'indice passivo $SPX500 può costare caro nei cambi di ciclo economico. "
            "La vera resilienza richiede decorrelazione: affiancare all'innovazione pilastri insostituibili come l'energia nucleare con $CCJ per alimentare i datacenter, "
            "e la stabilità anticiclica dell'innovazione farmaceutica con $LLY."
        ),
        "body": (
            "Questa ripartizione multisettoriale permette di proteggere e accrescere il valore in qualsiasi contesto macroeconomico. "
            "Tramite il Copy Trading su eToro replichi questa diversificazione globale professionale in proporzione al capitale che decidi di allocare."
        ),
        "cta": "Quali settori utilizzi per decorrelare il tuo portafoglio dalla tecnologia? Condividi i tuoi preferiti nei commenti! 👇",
    },
    {
        "id": "how_copy_trading_works",
        "title": "Come Funziona il Copy Trading: Frazioni, Zero Fee & Liquidità",
        "tickers": ["AMZN", "MSFT", "ETOR"],
        "angle": (
            "Sfata il falso mito che per copiare servano grandi capitali o vincoli di uscita: replica proporzionale su asset come $AMZN e $MSFT, "
            "zero commissioni di gestione e libertà totale di fermare la copia quando vuoi."
        ),
        "fallback_angle": "Funzionamento pratico del Copy Trading: zero costi di gestione, piena liquidità e replica automatica su $AMZN e $MSFT.",
        "header_prefix": "🚀 GUIDA PRATICA AL COPY TRADING SU eToro:",
        "hook": (
            "Come funziona davvero il Copy Trading su eToro? Molti credono servano grandi cifre o competenze avanzate, ma il principio è semplice e intuitivo: "
            "con un clic sul profilo puoi replicare automaticamente ogni ordine aperto e futuro su asset come $AMZN e $MSFT."
        ),
        "body": (
            "Le operazioni vengono ripartite in proporzione esatta al tuo budget grazie alle azioni frazionate. "
            "Non ci sono commissioni di gestione patrimoniale, il capitale resta sempre interamente tuo e puoi mettere in pausa o interrompere la copia in qualsiasi momento."
        ),
        "cta": "Hai dubbi o curiosità pratiche sul funzionamento del Copy Trading o sulla gestione automatica dei ribilanciamenti? Scrivimi pure nei commenti 👇",
    },
    {
        "id": "multi_ai_quant_edge",
        "title": "Metodo Scientifico Multi-AI & Decisioni Grounded sui Dati",
        "tickers": ["NVDA", "PLTR", "MSFT"],
        "angle": (
            "Come tagliare fuori FOMO ed emotività su titoli volatili come $PLTR e $NVDA: "
            "verifica delle fonti live, controllo dei fondamentali e regole predefinite prima di ogni ribilanciamento."
        ),
        "fallback_angle": "Approccio razionale Multi-AI e notizie verificate live per gestire titoli volatili come $PLTR e $NVDA battendo l'emotività.",
        "header_prefix": "🔬 METODO QUANTITATIVO MULTI-AI SU eToro:",
        "hook": (
            "L'emotività e il rumore mediatico sono i peggiori nemici degli investitori. Nel nostro portafoglio le decisioni non nascono da opinioni estemporanee, "
            "ma da un metodo Multi-AI quantitativo: verifica delle notizie in tempo reale alla fonte (Tavily) e monitoraggio dei catalizzatori societari su $PLTR e $NVDA."
        ),
        "body": (
            "Eliminare bias cognitivi e FOMO consente di prendere decisioni razionali e basate sui fatti. "
            "Con il Copy Trading su eToro hai accesso diretto ai benefici di questo approccio strutturato senza dover passare ore ad analizzare bilanci e dati di mercato."
        ),
        "cta": "Credi che l'intelligenza artificiale e l'analisi quantitativa dei dati daranno un vantaggio decisivo agli investitori nei prossimi anni? 👇",
    },
    {
        "id": "digital_backbone_cashflow",
        "title": "L'Infrastruttura Digitale Globale & Flussi di Cassa",
        "tickers": ["MSFT", "AMZN", "TSM"],
        "angle": (
            "Cloud e semiconduttori come veri caselli autostradali dell'economia digitale: $MSFT, $AMZN e $TSM. "
            "Focus su margini operativi, potere di prezzo e resilienza della cassa."
        ),
        "fallback_angle": "Infrastruttura del cloud e semiconduttori con $MSFT, $AMZN e $TSM per una crescita composta sostenibile.",
        "header_prefix": "🏢 INFRASTRUTTURA & CASH FLOW SU eToro:",
        "hook": (
            "I migliori investimenti sono quelli in aziende con moat competitivi quasi impossibili da scalfire e flussi di cassa operativi imponenti. "
            "La spina dorsale del nostro portafoglio poggia su campioni come $MSFT e $AMZN per il cloud computing globale e $TSM per la produzione avanzata di semiconduttori."
        ),
        "body": (
            "Investire in leader con elevato potere di prezzo è la miglior difesa contro l'inflazione. "
            "Attraverso il Copy Trading su eToro partecipi alla crescita di queste eccellenze mondiali a leva zero, con un profilo di rischio contenuto e monitorato costantemente."
        ),
        "cta": "Quale tra cloud, semiconduttori o piattaforme enterprise ritieni genererà i flussi di cassa più resilienti nel prossimo ciclo economico? 👇",
    },
    {
        "id": "crypto_asymmetric_allocation",
        "title": "Allocazione Blockchain & Fintech Asimmetrica a Leva Zero",
        "tickers": ["TRX", "ETOR", "MSFT"],
        "angle": (
            "Come dosare una quota in blockchain e fintech con $TRX ed $ETOR senza trasformare il portafoglio in una scommessa: "
            "zero leva, peso controllato e regolamenti stablecoin reali."
        ),
        "fallback_angle": "Presenza mirata e prudente di $TRX ed $ETOR a leva zero come esposizione blockchain e fintech integrata.",
        "header_prefix": "🪙 ALLOCAZIONE ASIMMETRICA BLOCKCHAIN & FINTECH SU eToro:",
        "hook": (
            "Integrare asset digitali ed ecosistemi fintech in una strategia patrimoniale non deve mai trasformarsi in azzardo o trading frenetico. "
            "La nostra allocazione prevede una quota dosata su $TRX ed $ETOR gestita con logica asimmetrica: "
            "100% a leva zero, con un peso calibrato per catturare la crescita dei regolamenti su blockchain e del social investing senza compromettere la stabilità complessiva."
        ),
        "body": (
            "Questo approccio permette di beneficiare dell'adozione on-chain mantenendo un profilo prudente e disciplinato. "
            "Tramite il Copy Trading su eToro replichi esattamente questa ponderazione senza dover gestire chiavi private o complessità tecniche."
        ),
        "cta": "Che percentuale del portafoglio consideri equilibrata per un'allocazione in asset digitali e fintech senza alterare il profilo di rischio complessivo? Scrivilo sotto 👇",
    },
    {
        "id": "active_allocation_conviction",
        "title": "Allocazione Attiva, Selezione Fondamentale & Gestione del Rischio",
        "tickers": ["AMZN", "MSFT", "GOOG"],
        "angle": (
            "Come si decide davvero quanto pesa un titolo in portafoglio: convinzione fondamentale su leader come $AMZN e $MSFT, "
            "limiti di concentrazione e riserve tattiche di liquidità."
        ),
        "fallback_angle": "Gestione attiva basata su selezione fondamentale di leader come $AMZN e $MSFT, pesi calibrati e controllo del rischio.",
        "header_prefix": "📈 ALLOCAZIONE ATTIVA & GESTIONE DEL RISCHIO SU eToro:",
        "hook": (
            "La differenza nel lungo periodo la fa il dimensionamento dei pesi, non la singola scommessa. "
            "Concentrare la ricerca sui fondamentali di leader ad alta generazione di cassa come $AMZN e $MSFT, calibrandone il peso nel portafoglio, permette di contenere gli scossoni."
        ),
        "body": (
            "Con il Copy Trading su eToro ogni movimento, ribilanciamento tattico e gestione delle coperture difensive viene replicato automaticamente in proporzione, "
            "unendo gestione attiva professionale e zero commissioni di gestione."
        ),
        "cta": "Quali criteri fondamentali guardi per primi quando valuti il peso di una società in portafoglio? Parliamone nei commenti 👇",
    },
    {
        "id": "dividends_cash_compound",
        "title": "Dividendi Crescenti & Flusso di Cassa Reinvestito",
        "tickers": ["MSFT", "ENEL.MI", "ABBV"],
        "angle": (
            "Il dibattito eterno: cedole costanti come $ENEL.MI oppure bassa cedola e crescita composta come $MSFT? "
            "Come combinare entrambi nel portafoglio reinvestendo ogni accredito."
        ),
        "fallback_angle": "Flussi di cassa solidi da dividendi e reinvestimento automatico con $MSFT ed $ENEL.MI.",
        "header_prefix": "💰 DIVIDENDI & CRESCITA COMPOSTA SU eToro:",
        "hook": (
            "Un portafoglio equilibrato non vive solo di aspettative di crescita, ma anche di rendimenti tangibili e flussi di cassa regolari. "
            "La combinazione tra utility difensive ad alto dividendo come $ENEL.MI e colossi con dividendi in crescita costante come $MSFT "
            "crea un motore di cassa continuo che sostiene la performance in ogni fase di mercato."
        ),
        "body": (
            "Con il Copy Trading su eToro tutti i dividendi staccati dalle società in portafoglio vengono automaticamente accreditati sul tuo conto di copia e reinvestiti, "
            "accelerando la crescita del capitale in modo del tutto trasparente e a zero commissioni di gestione."
        ),
        "cta": "Quanto peso dai ai dividendi nella tua strategia personale rispetto alle plusvalenze in conto capitale? Fammelo sapere nei commenti 👇",
    },
    {
        "id": "european_global_moats",
        "title": "Campioni Globali & Moat Difensivi Europei",
        "tickers": ["SX7PEX.DE", "NVDA", "PRY.MI"],
        "angle": (
            "Stati Uniti vs Europa: è davvero saggio restare sbilanciati solo sul tech USA ($NVDA)? "
            "Il ruolo di banche e industriali europei come $SX7PEX.DE tra valutazioni a sconto, buyback e dividendi."
        ),
        "fallback_angle": "Integrazione strategica di campioni bancari europei ($SX7PEX.DE) e colossi USA ($NVDA) per una diversificazione globale bilanciata.",
        "header_prefix": "🌍 DIVERSIFICAZIONE GLOBALE SU eToro:",
        "hook": (
            "Una reale diversificazione internazionale non può limitarsi ai soli campioni statunitensi del silicio come $NVDA. "
            "Integrare leader bancari e industriali europei solidi come $SX7PEX.DE offre valutazioni attraenti, ottimi flussi di dividendi e una preziosa decorrelazione geografica e valutaria."
        ),
        "body": (
            "Questa sintesi tra crescita tecnologica USA e valore fondamentale europeo crea un'architettura resiliente e bilanciata. "
            "Attraverso il Copy Trading su eToro replichi questa visione macro globale in un unico portafoglio gestito con disciplina e senza leva speculativa."
        ),
        "cta": "Quale bilanciamento geografico preferisci attualmente tra mercati USA ed eccellenze europee? Scrivilo nei commenti qui sotto 👇",
    },
]


def generate_copy_trading_post(
    history_stats_text: str = "",
    gain_history: list = None,
    portfolio_perf: float = None,
    rankings_data: dict = None,
    theme_index: int = None,
) -> str:
    """
    Generate an educational + persuasive Copy Trading post for eToro with dynamic
    thematic rotation, heavy high-traffic tickers ($SPX500, $NVDA, $PLTR, etc.),
    and real verified metrics.
    """
    from datetime import datetime as _dt
    if theme_index is None:
        theme_index = _dt.utcnow().toordinal() % len(COPY_TRADING_ETORO_THEMES)
    theme = COPY_TRADING_ETORO_THEMES[theme_index % len(COPY_TRADING_ETORO_THEMES)]

    if not GENAI_AVAILABLE:
        return _copy_trading_fallback(history_stats_text, gain_history, portfolio_perf, rankings_data, theme)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return _copy_trading_fallback(history_stats_text, gain_history, portfolio_perf, rankings_data, theme)

    models_to_try = list(DEFAULT_GEMINI_MODELS)

    # Build rankings and copier context if available from live eToro API
    today_dt = _dt.utcnow()
    today_str = today_dt.strftime("%d/%m/%Y")
    curr_year = today_dt.year
    rankings_context = ""
    if rankings_data:
        copiers = rankings_data.get("copiers", 0)
        copiers_gain = rankings_data.get("copiersGain")
        aum = rankings_data.get("aumValue", 0)
        risk = rankings_data.get("riskScore", 4)
        win_ratio = rankings_data.get("winRatio", 0.0)
        ytd_gain = rankings_data.get("gain", 0.0) * 100
        five_y_gain = rankings_data.get("fiveYearGain", 0.0) * 100
        weeks = rankings_data.get("weeksSinceRegistration", 0)
        years = round(weeks / 52, 1) if weeks else 0
        cg_line = f"- Rendimento medio copiatori: {copiers_gain * 100:+.1f}%\n" if copiers_gain is not None else ""
        rankings_context = (
            f"STATISTICHE UFFICIALI eToro (da API al {today_str}):\n"
            f"- Copiatori attivi: {copiers}\n"
            f"{cg_line}"
            f"- Asset in gestione (AUM): ~${aum:,.0f}\n"
            f"- Status: Popular Investor Elite\n"
            f"- Punteggio di Rischio: {risk}/10\n"
            f"- Win Ratio: {win_ratio:.1f}%\n"
            f"- Rendimento YTD {curr_year}: {ytd_gain:+.2f}%\n"
            f"- Rendimento 5 Anni: {five_y_gain:+.1f}%\n"
            f"- Anni di presenza su eToro: ~{years} anni\n"
            f"- Profilo Leva: 100% posizioni a zero/bassa leva (no trading con leva speculativa)\n"
        )

    # Build gain history context (last 12 months)
    gain_context = ""
    if gain_history:
        recent = gain_history[-12:] if len(gain_history) > 12 else gain_history
        lines = []
        for entry in recent:
            month = entry.get("date", entry.get("month", "?"))
            gain = entry.get("gain", entry.get("value", 0.0))
            sign = "+" if float(gain) >= 0 else ""
            lines.append(f"  {month}: {sign}{float(gain):.1f}%")
        gain_context = "GUADAGNO MENSILE (ultimi 12 mesi):\n" + "\n".join(lines)

    perf_context = ""
    if portfolio_perf is not None:
        sign = "+" if portfolio_perf >= 0 else ""
        perf_context = f"Performance cumulativa portafoglio: {sign}{portfolio_perf:.1f}%"

    tickers_str = ", ".join([f"${t}" for t in theme["tickers"]])

    prompt = f"""Sei Andrea Ravalli, Popular Investor Elite italiano su eToro. Data odierna: {today_str}.
Scrivi un post BREVE, diretto e stimolante sul Copy Trading per generare confronto reale nei commenti (NON uno spot promozionale).

TEMA: "{theme['title']}"
ANGOLO:
{theme['angle']}

CASHTAG OBBLIGATORI (tutti presenti e isolati con spazi, senza parentesi):
{tickers_str}

DATI REALI VERIFICATI AL {today_str} (scegli SOLO 2-3 numeri pertinenti al tema, NON elencarli tutti):
{rankings_context if rankings_context else ''}
{history_stats_text if history_stats_text else 'Portafoglio attivo su eToro con storico pubblico e trasparente.'}
{perf_context}
{gain_context}

REGOLE TASSATIVE:
- Italiano naturale, concreto e onesto (mai auto-celebrativo)
- MAX 1000 caratteri, suddiviso in 2-3 brevi paragrafi leggibili
- Zero markdown (**asterischi**), zero hashtag '#'
- Coerenza temporale: oggi è il {today_str} (NON scrivere mai "inizio {curr_year}" se siamo negli ultimi mesi dell'anno!)
- Se menzioni i copiatori, rispetta il dato reale sopra (MAI dire "100% in profitto" se non esplicitamente confermato dai dati!)
- Nessuna promessa futura (aggiungi un accenno sintetico che i rendimenti passati non garantiscono risultati futuri)
- Attacco forte: apri con una tesi opinabile, un'obiezione reale dei copiatori o un numero secco (VIETATO iniziare con "Cari amici", "Molti investitori credono...", o con l'emoji 🌆)
- Al max 2-3 emoji funzionali
- Chiusura OBBLIGATORIA con una domanda secca A/B facile da rispondere in 1 riga (es. "Voi state su X o su Y? Perché?")

Restituisci SOLO il testo del post in italiano:
"""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(temperature=0.85)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                if response and response.text:
                    print(f"✅ Copy trading post generated with {model_name} [Theme: {theme['title']}]")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "copy_trading_post")
                    raw_text = _clean_robotic_phrases(response.text.strip())
                    approved, verified_text = _run_post_verification(
                        raw_text,
                        session_name="Copy trading post",
                        generator_model=model_name,
                    )
                    if not approved or not verified_text:
                        print(f"⚠️ Copy trading post rejected by verifier ({model_name}), trying next model...")
                        continue
                    return verified_text
            except Exception as exc:
                print(f"⚠️ Copy trading post model {model_name} failed: {exc}")
                time.sleep(1)

        print("❌ All models failed for copy trading post — using fallback")
        return _copy_trading_fallback(history_stats_text, gain_history, portfolio_perf, rankings_data, theme)

    except Exception as exc:
        print(f"❌ Error generating copy trading post: {exc}")
        return _copy_trading_fallback(history_stats_text, gain_history, portfolio_perf, rankings_data, theme)


def _copy_trading_fallback(
    history_stats_text: str = "",
    gain_history: list = None,
    portfolio_perf: float = None,
    rankings_data: dict = None,
    theme: dict = None,
) -> str:
    """Fallback copy trading post when Gemini is unavailable — uses real stats data and dynamic theme architecture."""
    if not theme:
        theme = COPY_TRADING_ETORO_THEMES[0]

    header_prefix = theme.get("header_prefix", "💡 PERCHÉ COPIARE IL MIO PORTAFOGLIO SU eToro:")
    header = f"{header_prefix} {theme['title'].upper()}"

    perf_line = ""
    if portfolio_perf is not None:
        sign = "+" if portfolio_perf >= 0 else ""
        perf_line = f"\n📈 Performance storica cumulativa: {sign}{portfolio_perf:.1f}%"

    copier_line = ""
    if rankings_data:
        copiers = rankings_data.get("copiers", 0)
        risk = rankings_data.get("riskScore", 4)
        if copiers > 0:
            copier_line = f"\n👥 {copiers} copiatori attivi | 🛡️ Risk Score {risk}/10 (basso rischio)"
        else:
            copier_line = f"\n🛡️ Risk Score {risk}/10 (basso rischio)"
    else:
        copier_line = "\n🛡️ Risk Score contenuto (zero leva finanziaria)"

    win_line = ""
    if rankings_data and rankings_data.get("winRatio"):
        win_line = f"\n🎯 Win Ratio: {rankings_data.get('winRatio'):.1f}%"
    elif history_stats_text:
        for line in history_stats_text.splitlines():
            if "win rate" in line.lower():
                win_line = f"\n🎯 {line.strip()}"
                break

    tickers = theme.get("tickers", [])
    tickers_str = " ".join([f"${t}" for t in tickers])
    hook = theme.get("hook")
    body = theme.get("body")
    cta = theme.get("cta", "Hai curiosità o dubbi sul funzionamento della copia o sulla strategia? Scrivimelo nei commenti qui sotto 👇")

    if hook and body:
        missing_tickers = [f"${t}" for t in tickers if f"${t}" not in hook and f"${t}" not in body]
        extra_tickers_line = f"\n\n📌 Focus Asset: {' '.join(missing_tickers)}" if missing_tickers else ""
        
        return (
            f"{header}\n\n"
            f"{hook}\n\n"
            f"{body}{extra_tickers_line}\n\n"
            f"📊 Metriche e Profilo di Rischio eToro:{perf_line}{copier_line}{win_line}\n\n"
            f"⚠️ Ricorda: i rendimenti passati non sono garanzia di risultati futuri. Investire comporta rischi.\n\n"
            f"{cta}"
        )
    else:
        return (
            f"{header}\n\n"
            f"Con il Copy Trading puoi replicare in tempo reale e in proporzione tutte le mie operazioni su asset come {tickers_str}, "
            "con il capitale che scegli tu — mantenendo sempre il pieno controllo e potendo fermare la copia in qualsiasi momento.\n\n"
            f"La mia strategia punta su fondamentali solidi, diversificazione globale e zero leva speculativa.{perf_line}{copier_line}{win_line}\n\n"
            f"🎯 Focus Strategico: {theme.get('fallback_angle', '')}\n\n"
            "Investire con metodo, disciplina e trasparenza nel lungo periodo fa la differenza per costruire valore composto.\n\n"
            "⚠️ Ricorda: i rendimenti passati non sono garanzia di risultati futuri. Investire comporta rischi.\n\n"
            f"{cta}"
        )


# ── 1. Daily Stock Focus Deep-Dive Post ────────────────────────────────────────

def generate_stock_focus_post(ticker: str = None) -> tuple[str, str]:
    """
    Generates a deep-dive asset post for eToro & Telegram:
    "Perché ho il titolo X, possibili upside e possibili downside".
    Includes primary tags across exchanges (e.g. $ENI.MI and $E) + 2-3 related competitor tags.

    Returns:
        tuple: (ticker_symbol, formatted_post_text)
    """
    from portfolio_manager import load_config, get_ticker_all_tags, get_related_tickers, get_asset_metadata
    from gist_storage import get_used_stock_focus_tickers, save_used_stock_focus_ticker
    import random

    config = load_config()
    tickers = config.get("tickers", {})

    if not tickers:
        print("⚠️ No tickers in portfolio config for stock focus post")
        return "", ""

    import time

    # Case-insensitive ticker lookup dictionary for robustness
    ticker_map = {t.upper(): t for t in tickers.keys()}

    # Exclude ETFs/ETCs/closed-end & renewable trusts, crypto, money market, frozen/purged assets from auto-rotation
    # so Stock Focus posts anchor real single companies that generate breaking corporate news.
    excluded_focus = {
        'IB01.L', 'XEON.DE', 'PPFB.DE', 'WDEF.L', 'IEUR', 'INDO.PA',
        'SX7PEX.DE', 'IQQL.DE', 'VOF.L', 'TRIG.L', 'TRX', 'MNODL.L',
        'NVTKL.L', 'MAU.PA', 'SPCX.RTH', 'SPCX', 'ANT.24-7', 'ANT', 'MELI', 'WCLD.L', 'WCLD',
    }
    stock_candidates = sorted([t for t in tickers.keys() if t not in excluded_focus])
    if not stock_candidates:
        stock_candidates = sorted(list(tickers.keys()))

    fresh_news_items = []
    if ticker and ticker.upper() in ticker_map:
        ticker = ticker_map[ticker.upper()]
    else:
        used_tickers = get_used_stock_focus_tickers()
        unused = [t for t in stock_candidates if t not in used_tickers]
        if unused:
            pool = unused
        else:
            least_recent = [t for t in stock_candidates if t not in used_tickers[-len(stock_candidates)//2:]]
            pool = least_recent if least_recent else stock_candidates

        # Prefer an equity candidate that actually has a fresh breaking news catalyst today
        chosen = None
        try:
            import stock_news_commenter
            start_idx = int(time.time_ns()) % len(pool)
            rotated = pool[start_idx:] + pool[:start_idx]
            for cand in rotated[:5]:
                cand_name = get_asset_metadata(cand).get("name", tickers.get(cand, [cand, cand])[1])
                items = stock_news_commenter.fetch_recent_stock_news(cand, cand_name, max_items=2)
                if items:
                    chosen = cand
                    fresh_news_items = items
                    print(f"   📰 Stock Focus anchored on fresh catalyst for {cand}: {items[0]['title'][:70]}")
                    break
        except Exception as _news_err:
            print(f"   ℹ️ Fresh news pre-check skipped for Stock Focus: {_news_err}")

        if chosen:
            ticker = chosen
        else:
            ticker = pool[int(time.time_ns()) % len(pool)]

    save_used_stock_focus_ticker(ticker)
    meta = get_asset_metadata(ticker)
    yahoo_ticker = meta.get("yahoo_ticker", ticker)
    company_name = meta.get("name", tickers.get(ticker, [ticker, ticker])[1])
    primary_tags = meta.get("primary_tags") or get_ticker_all_tags(ticker)
    related_tags = meta.get("related_tickers") or get_related_tickers(ticker)

    primary_tags_str = " ".join(primary_tags)
    related_tags_str = " ".join(related_tags)

    sector_str = meta.get("sector", "Settore")
    asset_class_str = meta.get("asset_class", "Stock")
    thesis_str = meta.get("thesis", "")
    dividend_policy_str = meta.get("dividend_policy", "Nessuna informazione")
    is_dividend = meta.get("is_dividend_paying", False)
    upsides = meta.get("upside_catalysts", [])
    downsides = meta.get("downside_risks", [])

    upsides_formatted = "\n".join([f"• {u}" for u in upsides]) if upsides else "• Crescita fondamentale e posizionamento competitivo"
    downsides_formatted = "\n".join([f"• {d}" for d in downsides]) if downsides else "• Rischi macroeconomici e di settore"

    print(f"📌 Generating Stock Focus post for {ticker} ({company_name})...")
    print(f"   Sector: {sector_str} | Asset Class: {asset_class_str} | Div Paying: {is_dividend}")
    print(f"   Primary tags: {primary_tags_str} | Related tags: {related_tags_str}")

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("⚠️ GEMINI_API_KEY not set, skipping stock focus post generation")
        return ticker, ""

    models_to_try = list(DEFAULT_GEMINI_MODELS)

    # Fetch live weight for this specific ticker
    weight_str = ""
    try:
        from finance_fetcher import fetch_portfolio_weights
        weights = fetch_portfolio_weights()
        w = weights.get(ticker, 0.0)
        if w > 0:
            weight_str = f"- Peso attuale certificato in portafoglio: {w:.2f}%\n"
    except Exception:
        pass

    dividend_constraint = (
        "DIVIETO ASSOLUTO DI PARLARE DI DIVIDENDI O CEDOLE: questo asset è ad ACCUMULAZIONE (Acc) o non stacca dividendi. NON usare mai parole come 'dividendo', 'cedola', 'flusso cedolare', 'income', 'rendimento da dividendo' o 'payout'! Concentrati al 100% sulla crescita del capitale, trend industriale e tesi fondamentale."
        if not is_dividend
        else f"POLITICA DIVIDENDI CERTIFICATA: {dividend_policy_str}. Se citi i dividendi, attieniti scrupolosamente a questi dati senza esagerare."
    )

    if not fresh_news_items and ticker not in excluded_focus:
        try:
            import stock_news_commenter
            fresh_news_items = stock_news_commenter.fetch_recent_stock_news(ticker, company_name, max_items=2)
        except Exception:
            fresh_news_items = []

    news_context_block = ""
    if fresh_news_items:
        top_n = fresh_news_items[0]
        news_context_block = (
            f"\n- NOTIZIA FRESCA DEL GIORNO (APRI IL POST PARTENDO DA QUESTO FATTO CONCRETO):\n"
            f"  Titolo: {top_n['title']}\n"
            f"  Data: {top_n.get('pub_date', '')}\n"
            f"  Dettagli: {top_n.get('description', '')[:250]}\n"
        )

    focus_openings = [
        f"Il punto che il mercato sottovaluta su {company_name} {primary_tags[0]}",
        f"Pro e contro reali di tenere {company_name} {primary_tags[0]} in portafoglio",
        f"Perché tengo {company_name} {primary_tags[0]} (e cosa potrebbe farmi cambiare idea)",
        f"🔍 FOCUS ASSET: Perché ho in portafoglio {company_name} {primary_tags[0]}",
    ]
    import datetime as _dt_sf
    opening_line = (
        f"📰 {company_name} {primary_tags[0]}: ecco perché la notizia di oggi conta davvero"
        if fresh_news_items
        else focus_openings[_dt_sf.date.today().toordinal() % len(focus_openings)]
    )

    prompt = f"""Sei un investitore privato esperto su eToro.
Scrivi un post di approfondimento sintetico e stimolante su un singolo strumento del tuo portafoglio, pensato per aprire un dibattito reale (Bull vs Bear) nei commenti e fare da punto di appoggio ai futuri aggiornamenti sul titolo.

DATI VERIFICATI E CERTIFICATI DELLO STRUMENTO IN FOCUS:
- Strumento: {company_name}
- Ticker: {ticker} (Yahoo: {yahoo_ticker})
{weight_str}- Tipo Asset: {asset_class_str}
- Settore / Industria: {sector_str}
- Politica Dividendi Reale: {dividend_policy_str}
- Tesi di Investimento Reale: {thesis_str}
- Catalizzatori di Crescita Certificati (Upside):
{upsides_formatted}
- Rischi di Mercato Certificati (Downside):
{downsides_formatted}
- Tag principali da includere nel testo: {primary_tags_str}
- Tag di titoli correlati/competitor da includere nel testo: {related_tags_str}{news_context_block}

REGOLE MANDATARIE PER IL TESTO (in ITALIANO):
1. Apertura esatta: "{opening_line}" (SENZA parentesi tonde attorno al tag!)
2. Se presente una NOTIZIA FRESCA sopra, riassumila subito in 1-2 righe concrete e collegala al motivo per cui hai il titolo in portafoglio ({weight_str.strip() if weight_str else ''}). Altrimenti spiega in 2-3 righe concrete perché lo detieni.
3. Parla in prima persona naturale ("Nel mio portafoglio...", "La scommessa qui è..."). VIETATO scrivere "Come Andrea Ravalli..." o presentarti per nome.
4. Sezione "🚀 A FAVORE (UPSIDE)": 2 punti secchi basati rigorosamente sui catalizzatori forniti sopra.
5. Sezione "⚠️ CONTRO (DOWNSIDE)": 2 punti secchi basati rigorosamente sui rischi forniti sopra.
6. GUARDRAIL ANTI-ALLUCINAZIONE DIVIDENDI:
   {dividend_constraint}
7. GUARDRAIL ANTI-ALLUCINAZIONE SETTORE & IDENTITÀ:
   Parla solo del business/settore certificato ({sector_str}). Se l'asset è $WDEF.L, è WisdomTree Europe Defence UCITS ETF (difesa e aerospazio UE ad accumulazione, ZERO dividendi).
8. Inserisci in modo fluido i tag principali ({primary_tags_str}) e correlati ({related_tags_str}).
9. Lunghezza compatta e leggibile: 900-1150 caratteri max, zero hashtag '#'.
10. Usa solo emoji standard (🔍, 🚀, ⚠️, 📊, 👇).
11. REGOLE CASHTAG ETORO: ogni cashtag DEVE avere spazio prima e dopo, MAI tra parentesi tonde e MAI attaccato alla punteggiatura.
12. CHIUSURA OBBLIGATORIA BULL VS BEAR (A/B): chiudi con una sola domanda secca che metta a confronto il principale upside con il principale rischio sopra (es. "Per voi pesa di più [upside] o [rischio]? Oggi comprate, tenete o restate fuori? 👇").

Output ONLY the post text in Italian, no extra conversational preamble."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config_gen = types.GenerateContentConfig(temperature=0.7)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config_gen,
                )
                if response and response.text:
                    print(f"✅ Stock Focus post generated for {ticker} using {model_name}")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "stock_focus_post")
                    cleaned_post = _clean_robotic_phrases(response.text.strip())
                    approved, verified_text = _run_post_verification(
                        cleaned_post,
                        primary_ticker=ticker,
                        session_name=f"Stock focus ({ticker})",
                        generator_model=model_name,
                    )
                    if not approved or not verified_text:
                        print(f"⚠️ Stock focus post on {ticker} rejected by verifier ({model_name}), trying next model...")
                        continue
                    return ticker, verified_text
            except Exception as exc:
                print(f"⚠️ Stock focus model {model_name} failed: {exc}")
                time.sleep(1)

        print(f"❌ All models failed for stock focus post on {ticker}")
        return ticker, ""

    except Exception as exc:
        print(f"❌ Error generating stock focus post: {exc}")
        return ticker, ""


# ── 2. Saturday Afternoon: Weekly Portfolio Outlook ───────────────────────────

def generate_weekly_portfolio_outlook() -> str:
    """
    Generates Saturday afternoon post:
    "Cosa ci aspetta nella prossima settimana per i titoli in portafoglio" (earnings, catalysts, events).

    Returns:
        str: Formatted post in Italian
    """
    from portfolio_manager import load_config
    config = load_config()
    tickers = config.get("tickers", {})
    ticker_names = [f"{name} (${t})" for t, (_, name) in list(tickers.items())[:15]]
    context_str = ", ".join(ticker_names)

    print("📅 Generating Saturday Portfolio Outlook post...")

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("⚠️ GEMINI_API_KEY not set, skipping portfolio outlook post")
        return ""

    models_to_try = list(DEFAULT_GEMINI_MODELS)

    prompt = f"""Sei Andrea Ravalli, un investitore privato italiano su eToro.
Scrivi il post del Sabato pomeriggio per i tuoi follower e copier focalizzato su:
"COSA CI ASPETTA NELLA PROSSIMA SETTIMANA PER I TITOLI IN PORTAFOGLIO".

Usa il tuo strumento di ricerca Google per cercare le notizie, le trimestrali (earnings), gli eventi societari e i catalizzatori previsti per la prossima settimana relativi ai titoli del nostro portafoglio.

PORTAFOGLIO PRINCIPALE:
{context_str}

REGOLE PER IL TESTO (in ITALIANO):
1. Inizio caldo ed empatico: "📅 ANTEPRIMA SETTIMANALE: I catalizzatori dei nostri titoli per la prossima settimana"
2. Analizza 3-4 appuntamenti o eventi chiave previsti per i nostri titoli nella prossima settimana (es. risultati trimestrali, lanci prodotti, assemblee, date ex-dividendo o attesa per dati di settore).
3. Spiega in modo chiaro ed esaustivo cosa monitoreremo e come questi eventi si inseriscono nella nostra tesi di investimento.
4. Usa i tag delle aziende menzionate (es. $NVDA, $LLY, $MSFT, $AZN.L).
5. Mantieni la lunghezza totale sotto i 1500 caratteri.
6. Stile trasparente, appassionato ed empatico.

Output ONLY the post text in Italian."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config_gen = types.GenerateContentConfig(temperature=0.85)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config_gen,
                )
                if response and response.text:
                    print(f"✅ Portfolio Outlook post generated using {model_name}")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "portfolio_outlook_post")
                    raw_text = _clean_robotic_phrases(response.text.strip())
                    approved, verified_text = _run_post_verification(
                        raw_text,
                        session_name="Weekly portfolio outlook",
                        generator_model=model_name,
                    )
                    if not approved or not verified_text:
                        print(f"⚠️ Portfolio outlook rejected by verifier ({model_name}), trying next model...")
                        continue
                    return verified_text
            except Exception as exc:
                print(f"⚠️ Portfolio outlook model {model_name} failed: {exc}")
                time.sleep(1)

        print("❌ All models failed for portfolio outlook post")
        return ""

    except Exception as exc:
        print(f"❌ Error generating portfolio outlook post: {exc}")
        return ""


# ── 3. Saturday Afternoon: Global Macro Outlook ───────────────────────────────

def generate_weekly_macro_outlook() -> str:
    """
    Generates Saturday afternoon post:
    "Cosa ci aspetta nella prossima settimana a livello macroeconomico globale" (FED/ECB, CPI, NFP, GDP).

    Returns:
        str: Formatted post in Italian
    """
    print("🌍 Generating Saturday Global Macro Outlook post...")

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("⚠️ GEMINI_API_KEY not set, skipping macro outlook post")
        return ""

    models_to_try = list(DEFAULT_GEMINI_MODELS)

    from independent_fact_checker import get_current_temporal_context
    temporal_ctx = get_current_temporal_context(session_name="Weekly macro outlook")
    temporal_ground_truth_header = f"""
=====================================================
INFORMAZIONI TEMPORALI TASSATIVE (GROUND TRUTH):
=====================================================
- DATA DI OGGI: {temporal_ctx['formatted_date']} (Anno solare: {temporal_ctx['year']})
- ORA LOCALE ITALIANA: {temporal_ctx['rome_time']}
- STATO DEI MERCATI: {temporal_ctx['market_state']}
=====================================================
"""

    prompt = f"""Sei Andrea Ravalli, un investitore privato italiano su eToro.
Scrivi il post del Sabato pomeriggio per i tuoi follower e copier focalizzato su:
"COSA CI ASPETTA NELLA PROSSIMA SETTIMANA A LIVELLO MACROECONOMICO GLOBALE".
{temporal_ground_truth_header}
Usa il tuo strumento di ricerca Google per consultare il calendario macroeconomico globale della prossima settimana (dati USA, Europa, Cina, banche centrali FED/BCE).

REGOLE PER IL TESTO (in ITALIANO):
1. Inizio chiaro e d'impatto: "🌍 MACRO OUTLOOK: Il calendario e gli eventi chiave della prossima settimana sui mercati"
2. Elenca e spiega i 3-4 principali appuntamenti macroeconomici previsti per la settimana in arrivo (es. decisioni sui tassi di interesse FED o BCE, dati sull'inflazione CPI/PCE, report sul lavoro NFP, PIL, stime di crescita o tensioni geopolitiche).
3. Fornisci la tua interpretazione di come questi dati potrebbero influenzare i mercati globali e l'impatto potenziale sul nostro portafoglio.
4. OBBLIGATORIO - INSERISCI I TAG NEL TESTO: Devi obbligatoriamente includere ed integrare nel testo i tag degli indici di mercato principali (es. $SPX500, $NSDQ100, $EuroStoxx) E ALMENO 2-3 TAG di titoli del nostro portafoglio particolarmente sensibili ai dati macro (es. $NVDA, $ENI.MI, $IEUR, $MSFT, $CCJ, $ABBV).
5. Mantieni la lunghezza totale sotto i 1500 caratteri.
6. Stile lucido, professionale, accessibile ed esaustivo.

Output ONLY the post text in Italian."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config_gen = types.GenerateContentConfig(temperature=0.85)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config_gen,
                )
                if response and response.text:
                    print(f"✅ Global Macro Outlook post generated using {model_name}")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "macro_outlook_post")
                    raw_text = response.text.strip()
                    approved, verified_text = _run_post_verification(
                        raw_text,
                        session_name="Weekly macro outlook",
                        generator_model=model_name,
                    )
                    if not approved or not verified_text:
                        print(f"⚠️ Macro outlook rejected by verifier ({model_name}), trying next model...")
                        continue
                    return verified_text
            except Exception as exc:
                print(f"⚠️ Macro outlook model {model_name} failed: {exc}")
                time.sleep(1)

        print("❌ All models failed for macro outlook post")
        return ""

    except Exception as exc:
        print(f"❌ Error generating macro outlook post: {exc}")
        return ""


# ── 4. Daily Crypto Market & Sentiment Recap ─────────────────────────────────

def generate_crypto_daily_post(crypto_data: dict = None) -> tuple[str, str]:
    """
    Generates a daily cryptocurrency recap for eToro & Telegram:
    - Analyzes 4 crypto assets ($BTC, $ETH, $SOL, $TRX)
    - Incorporates exact live spot prices, 24h % change, 24h volumes, and Fear & Greed Index
    - Factual analysis of daily catalysts and market sentiment
    - Concludes with an engaging question to spark discussion on eToro

    Returns:
        tuple: (title, formatted_post_text)
    """
    import crypto_fetcher
    if not crypto_data:
        crypto_data = crypto_fetcher.fetch_crypto_daily_data()

    sentiment = crypto_data.get("sentiment", {})
    sent_score = sentiment.get("score", 50)
    sent_cls = sentiment.get("classification_it", "Neutrale")
    sent_emoji = sentiment.get("emoji", "⚖️")

    cryptos = crypto_data.get("cryptos", {})
    crypto_list = list(cryptos.values())

    # Build dynamic crypto cards string for fallback and prompt
    blocks = []
    cashtags_list = []
    hashtags_list = ["#Crypto", "#eToro", "#Investimenti"]

    for d in crypto_list:
        sym = d.get("symbol", "")
        name = d.get("name", sym)
        emoji = d.get("emoji", "🪙")
        cashtag = d.get("cashtag", f"${sym}")
        cashtags_list.append(cashtag)
        hashtags_list.append(f"#{name.replace(' ', '')}")

        portfolio_note = " | Posizione attiva in portafoglio" if sym == "TRX" else ""
        block = (
            f"{emoji} {cashtag} ({name}): {d.get('price_formatted', 'N/D')} ({d.get('change_24h', 0.0):+.2f}%)\n"
            f"↳ Volume 24h: {d.get('volume_formatted', 'N/D')} | Range: {d.get('low_formatted', 'N/D')} - {d.get('high_formatted', 'N/D')}{portfolio_note}"
        )
        blocks.append(block)

    blocks_str = "\n\n".join(blocks)
    cashtags_str = " ".join(cashtags_list)
    hashtags_str = " ".join(hashtags_list)

    # Build factual summary metrics string
    facts_list = []
    for sym, d in cryptos.items():
        portfolio_tag = " [IN PORTAFOGLIO ANDREA]" if sym == "TRX" else ""
        facts_list.append(
            f"• {d.get('emoji', '🪙')} {d.get('name', sym)} ({d.get('cashtag', f'${sym}')}){portfolio_tag}: "
            f"Prezzo {d.get('price_formatted', 'N/D')}, Variazione 24h: {d.get('change_24h', 0.0):+.2f}%, "
            f"Volume 24h: {d.get('volume_formatted', 'N/D')}, Range: {d.get('low_formatted', 'N/D')} - {d.get('high_formatted', 'N/D')}"
        )
    facts_str = "\n".join(facts_list)

    # Fallback template if Gemini is unavailable
    fallback_text = f"""⚡ FLASH CRYPTO DEL GIORNO & SENTIMENT 🪙

📊 Indice Crypto Fear & Greed: {sent_score}/100 · {sent_cls} {sent_emoji}

Ecco i dati certi e i livelli chiave della sessione sulle 4 crypto monitorate:

{blocks_str}

💡 SINTESI DI MERCATO:
La sessione evidenzia una fase di consolidamento con volumi e sentiment allineati all'attuale contesto macro. $BTC e $ETH continuano a dettare la direzione della liquidità globale, mentre i principali altcoin monitorati e $TRX (detenuto in portafoglio) mostrano dinamiche di transazione e adozione on-chain resilienti.

💬 Quale di questi 4 asset ritenete abbia il miglior rapporto rischio/rendimento nei prossimi mesi? Avete posizioni crypto aperte? 👇

{hashtags_str}"""

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ℹ️ GEMINI_API_KEY missing, using high-quality fallback template for crypto recap")
        return "Daily crypto recap", fallback_text

    models_to_try = list(DEFAULT_GEMINI_MODELS)

    prompt = f"""Sei Andrea Ravalli, un Popular Investor italiano su eToro.
Scrivi un post giornaliero in ITALIANO dedicato all'aggiornamento del mercato CRYPTO da pubblicare su eToro e Telegram.

DATI CERTI E REALI DELLA SESSIONE:
- Indice Crypto Fear & Greed: {sent_score}/100 ({sent_cls} {sent_emoji})
- Dati di mercato verificati per le 4 crypto su eToro:
{facts_str}

REGOLE PER IL POST:
1. Titolo d'impatto: "⚡ FLASH CRYPTO DEL GIORNO & SENTIMENT 🪙"
2. Cita subito il punteggio esatto del Crypto Fear & Greed Index ({sent_score}/100) spiegando cosa significa per il sentiment attuale.
3. Riporta i dati certi per ciascuna delle 4 crypto ({cashtags_str}): prezzo esatto, variazione 24h % e volume 24h. Ricorda che $TRX è detenuto anche nel nostro portafoglio.
4. Fornisci un commento sintetico, lucido e professionale sui fatti del giorno, sui flussi di liquidità e sui driver di mercato.
5. Includi OBBLIGATORIAMENTE i cashtag ({cashtags_str}) nel testo e gli hashtag finali ({hashtags_str}).
6. Concludi con una domanda aperta e stimolante per invitare i follower di eToro a commentare.
7. Lunghezza: 900-1400 caratteri. Tono autorevole, equilibrato e non da "hype" finanziario.

Output ONLY the post text in Italian."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config_gen = types.GenerateContentConfig(temperature=0.8)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config_gen,
                )
                if response and response.text:
                    print(f"✅ Crypto Daily Recap post generated using {model_name}")
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "crypto_daily_post")
                    cleaned_post = _clean_robotic_phrases(response.text.strip())
                    approved, verified_text = _run_post_verification(
                        cleaned_post,
                        session_name="Daily crypto recap",
                        generator_model=model_name,
                    )
                    if not approved or not verified_text:
                        print(f"⚠️ Crypto recap rejected by verifier ({model_name}), trying next model...")
                        continue
                    return "Daily crypto recap", verified_text
            except Exception as exc:
                err_str = str(exc).lower()
                is_quota = '429' in err_str or 'quota' in err_str or 'resource_exhausted' in err_str
                print(f"⚠️ Crypto recap model {model_name} failed: {exc}")
                if is_quota:
                    print(f"   ⏳ Model {model_name} rate limited (429). Pausing 6s before cascading...")
                    time.sleep(6.0)
                else:
                    time.sleep(1.0)

        print("❌ All models failed for crypto recap post, using fallback")
        return "Daily crypto recap", fallback_text

    except Exception as exc:
        print(f"❌ Error generating crypto recap post: {exc}")
        return "Daily crypto recap", fallback_text


# ══════════════════════════════════════════════════════════════════════════
# DIVIDEND PAY DAY & CORPORATE EARNINGS EVENT GENERATORS
# ══════════════════════════════════════════════════════════════════════════

def _format_dividend_date_phrase(pay_date: str) -> str:
    """Return 'oggi ({pay_date})' only when pay_date matches today UTC, else 'con valuta {pay_date}'."""
    from datetime import datetime as _dt_div, timezone as _tz_div
    today_utc = _dt_div.now(_tz_div.utc).date()
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            if _dt_div.strptime(pay_date.strip(), fmt).date() == today_utc:
                return f"oggi ({pay_date})"
        except ValueError:
            continue
    return f"con valuta {pay_date}"


def _dividend_post_fallback(
    ticker: str,
    company_name: str,
    pay_date: str,
    dps_amount: Optional[str] = None,
    div_yield: Optional[str] = None,
    weight_pct: Optional[float] = None,
    risk_score: Optional[int] = None,
) -> str:
    clean_ticker = ticker.replace("$", "").strip().upper()
    cashtag = f"${clean_ticker}"
    weight_str = f"{weight_pct:.2f}%" if weight_pct else "strategico"
    dps_str = f" ({dps_amount})" if dps_amount else ""
    yield_str = f" (yield ~{div_yield})" if div_yield and div_yield != "Sostenibile" else ""
    date_phrase = _format_dividend_date_phrase(pay_date)
    risk_phrase = f"Risk Score {risk_score}/10" if risk_score is not None else "profilo prudente"
    q_yield = f"un rendimento intorno al {div_yield}" if div_yield and div_yield != "Sostenibile" else "questa cedola"

    text = (
        f"💰 ACCREDITO DIVIDENDO: {cashtag}{yield_str}\n\n"
        f"Accredito registrato per {company_name} ({cashtag}){dps_str} {date_phrase}.\n\n"
        f"• Cassa reale sul conto, senza vendere nemmeno un'azione (peso in portafoglio: {weight_str}).\n"
        f"• Liquidità pronta per essere reinvestita o usata sui ribassi ({risk_phrase}, zero leva).\n\n"
        f"Con {q_yield}, preferite incassare subito la cedola di {cashtag} o puntare su titoli senza dividendo che reinvestono tutto in crescita?\n\n"
        f"📌 {cashtag}\n\n"
        f"👤 Portafoglio completo: https://www.etoro.com/people/andrearavalli"
    )
    return sanitize_etoro_cashtags(text)


def generate_dividend_post(
    ticker: str,
    company_name: str,
    pay_date: str,
    dps_amount: Optional[str] = None,
    div_yield: Optional[str] = None,
    weight_pct: Optional[float] = None,
    risk_score: Optional[int] = None,
) -> str:
    """
    Generate a concise, real-data Italian post for eToro celebrating a Dividend Pay Day.
    Uses live risk_score when provided instead of hardcoding a stale value.
    """
    clean_ticker = ticker.replace("$", "").strip().upper()
    cashtag = f"${clean_ticker}"
    fallback = _dividend_post_fallback(ticker, company_name, pay_date, dps_amount, div_yield, weight_pct, risk_score=risk_score)

    if not GENAI_AVAILABLE:
        return fallback

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return fallback

    weight_str = f"{weight_pct:.2f}%" if weight_pct else "rilevante"
    dps_info = f"Tranche/DPS: {dps_amount}" if dps_amount else "Dividendo confermato"
    yield_info = f"Rendimento: {div_yield}" if div_yield else ""
    date_phrase = _format_dividend_date_phrase(pay_date)
    risk_info = f"Risk Score live {risk_score}/10" if risk_score is not None else "profilo prudente"

    prompt = f"""Sei Andrea Ravalli, Popular Investor Elite italiano su eToro ({risk_info}, zero leva).
Scrivi un post BREVE e stimolante per un dividendo accreditato (Pay Day):
- Titolo: {company_name} ({cashtag})
- Timing esatto: {date_phrase} (NON dire mai "oggi" se la frase sopra non contiene "oggi"!)
- Dettaglio cedola: {dps_info}
- {yield_info}
- Peso in portafoglio: {weight_str}

REGOLE TASSATIVE:
- Italiano diretto, concreto, zero cliché tipo "linfa vitale della nostra strategia" o "giorno di festa"
- 650-950 caratteri max, zero markdown (**), zero hashtag '#'
- Metti subito i numeri (cedola, yield, peso, data esatta) in 2-3 righe pulite
- Spiega in 1-2 righe il valore pratico per chi copia (cassa reale sul conto senza vendere quote)
- Chiusura con una domanda secca A/B per far commentare (es. "Con {div_yield or 'questa cedola'}, preferite incassare subito o puntare su titoli che reinvestono tutto in crescita/buyback? 👇")
- Chiudi sempre con:
📌 {cashtag}

👤 Segui e copia la strategia: https://www.etoro.com/people/andrearavalli

Output ONLY the final Italian post text, with no introductory meta-comments."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(temperature=0.75)
        for model_name in DEFAULT_GEMINI_MODELS:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                if response and response.text:
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "dividend_post")
                    text = _clean_robotic_phrases(response.text.strip())
                    text = sanitize_etoro_cashtags(text)
                    if len(text) > 100:
                        print(f"✅ Dividend Pay Day post generated with {model_name}")
                        return text
            except Exception as e:
                err_str = str(e).lower()
                if '429' in err_str or 'quota' in err_str or 'resource_exhausted' in err_str:
                    time.sleep(2.0)
                continue
    except Exception as exc:
        print(f"⚠️ Error querying Gemini for dividend post: {exc}")

    return fallback


def _earnings_post_fallback(
    ticker: str,
    company_name: str,
    quarter: str,
    eps_actual: Optional[str] = None,
    eps_est: Optional[str] = None,
    eps_beat: bool = True,
    rev_actual: Optional[str] = None,
    rev_growth_yoy: Optional[str] = None,
    guidance_text: Optional[str] = None,
    thesis_impact: Optional[str] = None,
    weight_pct: Optional[float] = None,
    box3_data: Optional[Dict[str, Any]] = None,
) -> str:
    clean_ticker = ticker.replace("$", "").strip().upper()
    cashtag = f"${clean_ticker}"
    weight_str = f"{weight_pct:.2f}%" if weight_pct else "strategico"
    beat_str = "superando le stime degli analisti" if eps_beat else "in linea con la traiettoria operativa"
    eps_line = f"• Utile per Azione (EPS): {eps_actual} (vs stime {eps_est})" if eps_actual and eps_est else (f"• EPS: {eps_actual}" if eps_actual else "")
    rev_line = f"• Ricavi trimestrali: {rev_actual} ({rev_growth_yoy})" if rev_actual and rev_growth_yoy else (f"• Ricavi: {rev_actual}" if rev_actual else "")

    # Format Box 3 line based on fallback tier (C, B, or A)
    box3_line = ""
    if box3_data:
        mode = box3_data.get("mode")
        if mode == "metric" and box3_data.get("metric"):
            sub = box3_data.get("sub", "Margine Operativo")
            box3_line = f"• {box3_data.get('title', 'Redditività')}: {box3_data['metric']} ({sub})\n"
        elif mode == "bullets" and box3_data.get("lines"):
            box3_line = "\n".join(box3_data["lines"]) + "\n"
        elif mode == "text" and box3_data.get("text"):
            box3_line = f"• Driver strategico: {box3_data['text']}\n"
    elif guidance_text:
        box3_line = f"• Focus operativo: {guidance_text}\n"

    thesis_line = f"\nTesi di portafoglio: {thesis_impact}\n" if thesis_impact else ""

    text = (
        f"📊 EARNINGS FLASH: RISULTATI TRIMESTRALI {quarter.upper()}\n\n"
        f"{company_name} ({cashtag}) ha appena alzato il velo sui conti del {quarter}, {beat_str}.\n\n"
        f"I punti chiave della trimestrale:\n"
        f"{eps_line}\n"
        f"{rev_line}\n"
        f"{box3_line}"
        f"{thesis_line}\n"
        f"Con un peso del {weight_str} nel nostro portafoglio su eToro, confermiamo l'importanza di posizionarsi su business con bilanci solidi, forte generazione di cassa libera e barriere all'entrata difendibili.\n\n"
        f"Come valutate la reazione del mercato sui conti di {cashtag}?\n\n"
        f"📌 {cashtag}\n\n"
        f"👤 Segui e copia la strategia: https://www.etoro.com/people/andrearavalli"
    )
    return sanitize_etoro_cashtags(text)


def generate_earnings_post(
    ticker: str,
    company_name: str,
    quarter: str = "Q3 2026",
    eps_actual: Optional[str] = None,
    eps_est: Optional[str] = None,
    eps_beat: bool = True,
    rev_actual: Optional[str] = None,
    rev_growth_yoy: Optional[str] = None,
    guidance_text: Optional[str] = None,
    thesis_impact: Optional[str] = None,
    weight_pct: Optional[float] = None,
    box3_data: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Generate an Italian post for eToro commenting on corporate earnings release.
    Analyzes EPS, revenue growth, box3 driver/highlights, and portfolio thesis impact.
    """
    clean_ticker = ticker.replace("$", "").strip().upper()
    cashtag = f"${clean_ticker}"
    fallback = _earnings_post_fallback(
        ticker, company_name, quarter, eps_actual, eps_est, eps_beat,
        rev_actual, rev_growth_yoy, guidance_text, thesis_impact, weight_pct,
        box3_data=box3_data,
    )

    if not GENAI_AVAILABLE:
        return fallback

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return fallback

    weight_str = f"{weight_pct:.2f}%" if weight_pct else "strategico"
    beat_sentiment = "BATTUTE LE STIME (BEAT)" if eps_beat else "IN LINEA / SFIDE TEMPORANEE"

    # Contextualize Box 3 focus for prompt
    box3_context = "Guidance confermata e continuazione dell'esecuzione strategica."
    if box3_data:
        mode = box3_data.get("mode")
        if mode == "metric" and box3_data.get("metric"):
            box3_context = f"Redditività/Margini: {box3_data['metric']} ({box3_data.get('sub', 'Margine Operativo')})"
        elif mode == "bullets" and box3_data.get("lines"):
            box3_context = "Punti operativi chiave: " + "; ".join(box3_data["lines"])
        elif mode == "text" and box3_data.get("text"):
            box3_context = f"Driver strategico del business: {box3_data['text']}"
    elif guidance_text:
        box3_context = f"Focus operativo: {guidance_text}"

    prompt = f"""Sei Andrea Ravalli, Popular Investor Elite italiano su eToro.
Scrivi un post tempestivo, chiaro e penetrante per commentare i risultati trimestrali appena pubblicati per uno dei titoli del nostro portafoglio:
- Società: {company_name} ({cashtag})
- Trimestre: {quarter}
- Risultato EPS: {eps_actual or 'N/D'} vs Stime analisti: {eps_est or 'N/D'} ({beat_sentiment})
- Fatturato/Ricavi: {rev_actual or 'N/D'} (Crescita YoY: {rev_growth_yoy or 'N/D'})
- Focus Operativo / Driver Chiave: {box3_context}
- Tesi d'investimento nel portafoglio: {thesis_impact or 'Esposizione su megatrend strutturale di lungo termine.'}
- Peso in portafoglio: {weight_str}

OBIETTIVO DEL POST:
1. Riassumere con chiarezza i numeri della trimestrale (EPS, Ricavi, Margini).
2. Spiegare cosa significano questi risultati per la nostra tesi di investimento a lungo termine.
3. Mantenere l'orientamento di valore: focus sui fondamentali industriali e generazione di cassa, non sul rumore a breve termine.
4. Concludere con una domanda aperta per stimolare la discussione tra copier e investitori.

REGOLE TASSATIVE:
- Lingua: ITALIANO, professionale, concreto e analitico.
- Massimo 1400 caratteri.
- ZERO hashtag '#' (usa solo cashtag ${clean_ticker}).
- Includi sempre alla fine:
📌 {cashtag}

👤 Segui e copia la strategia: https://www.etoro.com/people/andrearavalli

Output ONLY the final Italian post text, with no introductory meta-comments."""

    try:
        http_opts = build_http_options(types, timeout_seconds=55.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(temperature=0.75)
        for model_name in DEFAULT_GEMINI_MODELS:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                if response and response.text:
                    if API_TRACKER_AVAILABLE:
                        log_api_request(model_name, True, "earnings_post")
                    text = _clean_robotic_phrases(response.text.strip())
                    text = sanitize_etoro_cashtags(text)
                    if len(text) > 100:
                        print(f"✅ Earnings post generated with {model_name}")
                        return text
            except Exception as e:
                err_str = str(e).lower()
                if '429' in err_str or 'quota' in err_str or 'resource_exhausted' in err_str:
                    time.sleep(2.0)
                continue
    except Exception as exc:
        print(f"⚠️ Error querying Gemini for earnings post: {exc}")

    return fallback



