#!/usr/bin/env python3
"""
Stock News & Catalyst Follow-up Commenter for eToro
===================================================
Monitors high-impact corporate news & catalysts for portfolio holdings.
When breaking news occurs for an asset that has a past Stock Focus post on eToro:
  1. Finds the original Stock Focus eToro Post ID from Gist storage.
  2. Synthesizes a focused, professional Italian catalyst update via Gemini.
  3. Publishes the update as a direct comment under that asset's original post.
  4. Records the news hash on Gist to strictly prevent duplicate comments.
"""

import os
import sys
import time
import json
import hashlib
import re
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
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

try:
    from post_verifier import verify_and_clean_comment
except ImportError:
    try:
        from src.post_verifier import verify_and_clean_comment
    except ImportError:
        verify_and_clean_comment = None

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
    from tavily_search import score_fresh_news_article
except ImportError:
    try:
        from src.tavily_search import score_fresh_news_article
    except ImportError:
        score_fresh_news_article = None

try:
    from ai_model_cascade import COMMENT_GEMINI_MODELS, DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
except ImportError:
    try:
        from src.ai_model_cascade import COMMENT_GEMINI_MODELS, DEFAULT_GEMINI_MODELS, build_http_options, build_thinking_config
    except ImportError:
        COMMENT_GEMINI_MODELS = [
            'gemini-4-hydrogen',
            'gemini-3.6-flash',
            'gemini-3-flash-preview',
            'gemini-3.5-flash',
            'gemini-3.5-flash-lite',
            'gemini-3.1-flash-lite',
            'gemini-2.5-flash',
        ]
        DEFAULT_GEMINI_MODELS = list(COMMENT_GEMINI_MODELS)
        def build_http_options(tm, timeout_seconds=35.0, api_version="v1beta"):
            return tm.HttpOptions(timeout=int(timeout_seconds * 1000), api_version=api_version) if hasattr(tm, "HttpOptions") else None
        def build_thinking_config(tm, m, fast_mode=False, budget=None):
            return None


# Keywords indicating operational, financial, or strategic catalysts
CATALYST_KEYWORDS = [
    'earnings', 'revenue', 'profit', 'margin', 'quarter', 'results',
    'chip', 'blackwell', 'gpu', 'semiconductor', 'aip', 'software',
    'fda', 'approval', 'trial', 'drug', 'glp-1', 'phase', 'treatment',
    'contract', 'deal', 'partnership', 'customer', 'enterprise', 'defense',
    'acquisition', 'merger', 'guidance', 'forecast', 'outlook', 'target',
    'upgrade', 'dividend', 'buyback', 'split', 'orders', 'sales',
    'invest', 'expansion', 'patent', 'cloud', 'datacenter', 'launch', 'model'
]

# Words that indicate generic clickbait or noise to filter out
EXCLUDED_HEADLINE_TERMS = [
    'zacks rank', 'should you buy', 'is it time to sell', 'motley fool',
    'why is it falling', 'why is it rising', 'stock price prediction',
    'technical analysis', 'meme stock', 'if you had invested', 'years ago',
    'how much would', 'top stocks to buy', 'stocks to watch', 'best stocks',
]

# ETFs, ETCs, crypto, money-market funds, and closed-end/renewable trusts have no regular corporate news catalysts
NON_EQUITY_ANCHORS = {
    'IB01.L', 'XEON.DE', 'PPFB.DE', 'WDEF.L', 'IEUR', 'INDO.PA',
    'SX7PEX.DE', 'IQQL.DE', 'VOF.L', 'TRIG.L', 'TRX', 'MNODL.L',
    'NVTKL.L', 'MAU.PA', 'SPCX.RTH', 'SPCX', 'ANT.24-7', 'ANT', 'MELI', 'WCLD.L', 'WCLD',
}

_STOPWORDS = {
    'with', 'from', 'that', 'this', 'have', 'will', 'after', 'over', 'into',
    'about', 'amid', 'more', 'than', 'says', 'said', 'news', 'stock', 'shares',
    'company', 'corp', 'group', 'holding', 'holdings', 'report', 'update',
    'dopo', 'della', 'dello', 'degli', 'delle', 'nella', 'sulla', 'sono', 'come',
    'anche', 'perche', 'alla', 'alle', 'titolo', 'azioni',
}


def _story_tokens(text: str) -> set:
    words = re.findall(r'[a-zA-Z0-9]{4,}', (text or '').lower())
    return {w for w in words if w not in _STOPWORDS}


def _is_duplicate_story(
    ticker: str,
    title: str,
    commented_entries: Dict[str, Any],
    lookback_hours: float = 72.0,
    threshold: float = 0.45,
) -> bool:
    """Return True if a paraphrased version of the same story was already commented for ticker."""
    new_toks = _story_tokens(title)
    if len(new_toks) < 2:
        return False
    sym = ticker.replace('$', '').upper().strip()
    now_utc = datetime.now(timezone.utc)
    for info in commented_entries.values():
        if not isinstance(info, dict) or (info.get('ticker') or '').upper() != sym:
            continue
        ts_raw = info.get('commented_at')
        if ts_raw:
            try:
                ts = datetime.fromisoformat(str(ts_raw).replace('Z', '+00:00'))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if (now_utc - ts).total_seconds() / 3600.0 > lookback_hours:
                    continue
            except ValueError:
                pass
        old_toks = _story_tokens(info.get('headline', ''))
        if not old_toks:
            continue
        overlap = len(new_toks & old_toks) / len(new_toks | old_toks)
        if overlap >= threshold:
            return True
    return False


def _clean_company_query_name(company_name: str) -> str:
    """Strip legal suffixes so Google News / Tavily queries match real headlines."""
    name = company_name or ''
    name = re.sub(
        r'\b(?:Inc\.?|Corp\.?|Corporation|Co\.?\s*Ltd\.?|Ltd\.?|PLC|N\.V\.|S\.p\.A\.|AG|Group|Holdings?|UCITS|ETF|Acc)(?=\s|$|,)',
        ' ',
        name,
        flags=re.IGNORECASE,
    )
    name = re.sub(r'[,\s]+', ' ', name).strip()
    return name


def _ticker_was_commented_recently(
    ticker: str,
    commented_entries: Dict[str, Any],
    cooldown_hours: float = 24.0,
) -> bool:
    sym = ticker.replace('$', '').upper().strip()
    now_utc = datetime.now(timezone.utc)
    for info in commented_entries.values():
        if not isinstance(info, dict) or (info.get('ticker') or '').upper() != sym:
            continue
        ts_raw = info.get('commented_at')
        if not ts_raw:
            continue
        try:
            ts = datetime.fromisoformat(str(ts_raw).replace('Z', '+00:00'))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if (now_utc - ts).total_seconds() / 3600.0 < cooldown_hours:
                return True
        except ValueError:
            continue
    return False


def _load_portfolio_config() -> Tuple[Dict[str, str], Dict[str, str]]:
    """Load company names and emojis from portfolio_config.json."""
    config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'portfolio_config.json')
    names = {}
    emojis = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
                emojis = cfg.get('emojis', {})
                for k, v in cfg.get('tickers', {}).items():
                    if isinstance(v, list) and len(v) >= 2:
                        names[k] = v[1]
                    else:
                        names[k] = k
        except Exception as e:
            print(f"⚠️ Error reading portfolio_config.json: {e}")
    return names, emojis


def compute_news_hash(ticker: str, title: str) -> str:
    """Generate a stable unique hash for a ticker + news headline."""
    norm_title = re.sub(r'[^a-zA-Z0-9]', '', title.lower())
    raw = f"{ticker.upper()}:{norm_title}"
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def is_catalyst_headline(title: str, description: str = "") -> bool:
    """Check if the headline/summary represents a meaningful catalyst."""
    text = f"{title} {description}".lower()
    
    # Filter out clickbait/generic
    for term in EXCLUDED_HEADLINE_TERMS:
        if term in title.lower():
            return False
            
    # Check for catalyst keywords
    return any(k in text for k in CATALYST_KEYWORDS)


def fetch_recent_stock_news(ticker: str, company_name: str, max_items: int = 5) -> List[Dict[str, Any]]:
    """
    Fetch recent fresh news catalysts for a single company via Google News RSS
    (localized for Italian tickers) with legal-suffix stripping, falling back to
    Tavily live search when RSS returns nothing for a real equity.
    """
    clean_ticker = ticker.replace('$', '').strip()
    upper_ticker = clean_ticker.upper()
    if upper_ticker in NON_EQUITY_ANCHORS:
        return []

    short_name = _clean_company_query_name(company_name) if (company_name and company_name != clean_ticker) else ''
    is_non_us = '.' in upper_ticker and not upper_ticker.endswith('.US')
    base_sym = upper_ticker.split('.')[0]

    query_parts = []
    if short_name:
        query_parts.append(f'"{short_name}"')
    if not is_non_us or len(base_sym) >= 3:
        query_parts.append(f'"{base_sym}"' if upper_ticker.endswith('.US') else f'"{clean_ticker}"')
    if not query_parts:
        query_parts.append(f'"{clean_ticker}"')

    suffix = "when:2d" if is_non_us else "stock when:2d"
    query = f"({' OR '.join(query_parts)}) {suffix}"
    encoded_query = urllib.parse.quote(query)

    rss_urls = [f"https://news.google.com/rss/search?q={encoded_query}&hl=en-US&gl=US&ceid=US:en"]
    if upper_ticker.endswith('.MI'):
        rss_urls.insert(0, f"https://news.google.com/rss/search?q={encoded_query}&hl=it&gl=IT&ceid=IT:it")

    news_items = []
    seen_hashes = set()
    for url in rss_urls:
        if len(news_items) >= max_items:
            break
        try:
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                xml_data = resp.read()
                root = ET.fromstring(xml_data)
                items = root.findall('.//item')
                for it in items[:max_items * 3]:
                    title = (it.findtext('title') or '').strip()
                    link = (it.findtext('link') or '').strip()
                    pub_date = (it.findtext('pubDate') or '').strip()
                    desc = (it.findtext('description') or '').strip()
                    desc_clean = _strip_html(desc)

                    if not title:
                        continue

                    if score_fresh_news_article is not None:
                        is_fresh, _, _ = score_fresh_news_article(
                            clean_ticker,
                            {
                                'title': title,
                                'url': link,
                                'pub_date': pub_date,
                                'description': desc_clean,
                            },
                            max_age_hours=36.0,
                            require_fresh=True,
                        )
                        if not is_fresh:
                            continue

                    if is_catalyst_headline(title, desc_clean):
                        n_hash = compute_news_hash(clean_ticker, title)
                        if n_hash in seen_hashes:
                            continue
                        seen_hashes.add(n_hash)
                        news_items.append({
                            'ticker': clean_ticker,
                            'company_name': company_name,
                            'title': title,
                            'link': link,
                            'pub_date': pub_date,
                            'description': desc_clean,
                            'hash': n_hash,
                        })
                        if len(news_items) >= max_items:
                            break
        except Exception as e:
            print(f"⚠️ Error fetching Google News RSS for {clean_ticker}: {e}")

    # Fallback to Tavily live news search for real companies when RSS finds nothing
    if not news_items and os.environ.get("TAVILY_API_KEY"):
        try:
            import tavily_search
            t_query = f"{short_name or base_sym} {base_sym} news catalyst"
            results = tavily_search.search_tavily(t_query, max_results=4, days=2) or []
            for r in results:
                title = (r.get('title') or '').strip()
                link = (r.get('url') or '').strip()
                pub_date = (r.get('published_date') or '').strip()
                desc_clean = (r.get('content') or '')[:300].strip()
                if not title or not is_catalyst_headline(title, desc_clean):
                    continue
                if score_fresh_news_article is not None:
                    is_fresh, _, _ = score_fresh_news_article(
                        clean_ticker,
                        {'title': title, 'url': link, 'published_date': pub_date, 'content': desc_clean},
                        max_age_hours=36.0,
                        require_fresh=True,
                    )
                    if not is_fresh:
                        continue
                n_hash = compute_news_hash(clean_ticker, title)
                if n_hash in seen_hashes:
                    continue
                seen_hashes.add(n_hash)
                news_items.append({
                    'ticker': clean_ticker,
                    'company_name': company_name,
                    'title': title,
                    'link': link,
                    'pub_date': pub_date,
                    'description': desc_clean,
                    'hash': n_hash,
                })
                if len(news_items) >= max_items:
                    break
        except Exception as e:
            print(f"⚠️ Tavily fallback error for {clean_ticker}: {e}")

    return news_items


def generate_catalyst_comment_text(
    ticker: str,
    company_name: str,
    news_item: Dict[str, Any],
    api_key: Optional[str] = None,
) -> str:
    """
    Generate a concise, professional Italian follow-up comment for eToro.
    """
    title = news_item['title']
    desc = news_item.get('description', '')
    pub_date = news_item.get('pub_date', '')

    fallback_text = (
        f"⚡ UPDATE ${ticker} ({company_name}) 📰\n\n"
        f"• Notizia del giorno: {title}\n"
        f"• Lettura operativa: seguiamo da vicino l'evoluzione di questo sviluppo e i possibili riflessi sui prossimi trimestri.\n\n"
        f"💬 Come valutate questa novità per ${ticker}? Lasciate un commento qui sotto! 👇"
    )

    api_key = api_key or os.environ.get("GEMINI_API_KEY")
    if not api_key or not GENAI_AVAILABLE:
        return fallback_text

    prompt = f"""Sei Andrea Ravalli, Popular Investor italiano su eToro.
Abbiamo precedentemente pubblicato un post di approfondimento su ${ticker} ({company_name}).
È appena emersa questa importante notizia di mercato / catalyst aziendale:

- Titolo Notizia: {title}
- Dettagli: {desc}
- Data: {pub_date}

Scrivi un breve commento di aggiornamento (news update) in ITALIANO da pubblicare come commento sotto al post originale di ${ticker} su eToro.

REGOLE OBBLIGATORIE:
1. Inizia con: ⚡ UPDATE ${ticker} ({company_name}) 📰
2. • Notizia: [1-2 frasi chiare e oggettive che spiegano i fatti salienti della notizia in italiano]
3. • Impatto Portafoglio: [1-2 frasi sintetiche che spiegano perché questa notizia supporta la nostra tesi di investimento a medio/lungo termine o la crescita dei fondamentali]
4. Concludi con una brevissima domanda stimolante per la community di eToro (max 1 riga).
5. Lunghezza totale: tra 300 e 500 caratteri. Stile sobrio, lucido, professionale. NO cliché da robot, NO 'Ciao a tutti'. NO hashtag generici.
6. NON usare mai il markdown per il grassetto (NON usare **testo** o asterischi).

Output SOLO il testo del commento in italiano."""

    try:
        http_opts = build_http_options(types, timeout_seconds=45.0)
        client = genai.Client(api_key=api_key, http_options=http_opts) if http_opts else genai.Client(api_key=api_key)
        catalyst_models = COMMENT_GEMINI_MODELS if COMMENT_GEMINI_MODELS else DEFAULT_GEMINI_MODELS

        for idx, model_name in enumerate(catalyst_models):
            for attempt in range(2):
                try:
                    print(f"   🤖 Trying model for catalyst comment ({idx+1}/{len(catalyst_models)}): {model_name}...")
                    cfg_kwargs = {"temperature": 0.4, "max_output_tokens": 3072}
                    t_cfg = build_thinking_config(types, model_name, fast_mode=True)
                    if t_cfg is not None:
                        cfg_kwargs["thinking_config"] = t_cfg
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(**cfg_kwargs),
                    )
                    if response and response.text:
                        out = response.text.strip()
                        if API_TRACKER_AVAILABLE:
                            log_api_request(model_name, True, "stock_news_catalyst_comment")

                        # Pass 2: Double-Check & Anti-Hallucination Gate
                        if verify_and_clean_comment:
                            approved, verified_text, audit_info = verify_and_clean_comment(
                                text=out,
                                primary_ticker=ticker,
                                generator_model=model_name,
                                run_ai_review=True,
                            )
                            if approved and verified_text:
                                print(f"   ✅ Catalyst comment passed dual-check ({model_name})!")
                                return verified_text
                            else:
                                print(f"   ⚠️ Catalyst comment failed verification ({model_name}), trying next model...")
                                break
                        return out

                except Exception as exc:
                    err_s = str(exc).lower()
                    if "429" in err_s or "quota" in err_s or "resource_exhausted" in err_s:
                        wait_t = 3.0 * (attempt + 1)
                        print(f"   ⏳ Rate limit/Quota (429) on {model_name}. Pausing {wait_t:.1f}s...")
                        time.sleep(wait_t)
                        continue
                    print(f"   ⚠️ Gemini {model_name} failed: {exc}")
                    break
    except Exception as e:
        print(f"⚠️ Gemini client error: {e}")

    # Fallback text also verified
    if verify_and_clean_comment:
        _, clean_fb, _ = verify_and_clean_comment(fallback_text, primary_ticker=ticker, run_ai_review=False)
        return clean_fb or fallback_text
    return fallback_text



def run_stock_news_commenter(
    dry_run: bool = False,
    specific_ticker: Optional[str] = None,
    max_comments: int = 2,
) -> Dict[str, Any]:
    """
    Main orchestrator:
    1. Reads tracked stock focus posts from Gist.
    2. Fetches fresh news for each stock.
    3. If an un-commented catalyst is found, generates and posts a targeted comment.
    """
    print("=" * 65)
    print("🔍 RUNNING STOCK NEWS & CATALYST FOLLOW-UP COMMENTER")
    print(f"🕒 Timestamp: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"⚙️  Mode: {'DRY RUN (Preview only)' if dry_run else 'LIVE PUBLISH'}")
    print("=" * 65)

    names_map, emojis_map = _load_portfolio_config()
    tracked_posts = gist_storage.get_all_stock_focus_posts()

    if not tracked_posts:
        print("ℹ️ No tracked Stock Focus post IDs currently in Gist.")
        if specific_ticker:
            print(f"ℹ️ Testing with specific ticker: {specific_ticker}")
            tracked_posts = {
                specific_ticker.upper(): {
                    'post_id': 'TEST_POST_ID',
                    'title': f'Stock Focus: ${specific_ticker.upper()}',
                    'company_name': names_map.get(specific_ticker.upper(), specific_ticker.upper()),
                }
            }
        else:
            return {"success": True, "comments_published": 0, "reason": "no_tracked_posts"}

    commented_entries = {}
    try:
        commented_entries = gist_storage.load_data().get('commented_news_hashes', {}) or {}
    except Exception:
        pass

    if specific_ticker:
        tickers_to_check = [specific_ticker.upper()]
    else:
        # Filter out ETFs/funds and sort newest Stock Focus posts first so they don't starve
        eligible = [
            (sym, info) for sym, info in tracked_posts.items()
            if sym.upper() not in NON_EQUITY_ANCHORS
        ]
        eligible.sort(key=lambda kv: str((kv[1] or {}).get('published_at', '')), reverse=True)
        tickers_to_check = [sym for sym, _ in eligible]

    print(f"📋 Checking {len(tickers_to_check)} equity asset(s) with historical Stock Focus posts: {tickers_to_check}")

    published_count = 0
    results = []

    for sym in tickers_to_check:
        if published_count >= max_comments:
            print(f"⏹️ Reached maximum comments per run limit ({max_comments}). Stopping.")
            break

        post_data = tracked_posts.get(sym, {})
        post_id = post_data.get('post_id')
        company_name = names_map.get(sym, sym)

        if not post_id:
            continue

        if not specific_ticker and _ticker_was_commented_recently(sym, commented_entries, cooldown_hours=24.0):
            print(f"   ⏭️  Skipping ${sym}: already received a news update in the last 24h.")
            continue

        print(f"\n📰 Checking fresh news for ${sym} ({company_name}) [eToro Post ID: {post_id}]...")
        news_items = fetch_recent_stock_news(sym, company_name, max_items=4)
        print(f"   Found {len(news_items)} potential catalyst article(s).")

        for item in news_items:
            n_hash = item['hash']
            if gist_storage.is_news_commented(n_hash):
                print(f"   ⏭️  News already commented (hash: {n_hash}): {item['title'][:60]}...")
                continue
            if _is_duplicate_story(sym, item['title'], commented_entries, lookback_hours=72.0):
                print(f"   ⏭️  Skipping paraphrased duplicate story for ${sym}: {item['title'][:60]}...")
                continue

            print(f"\n   🔥 NEW CATALYST DETECTED for ${sym}!")
            print(f"   • Headline: {item['title']}")
            print(f"   • Date: {item['pub_date']}")

            # Generate high quality comment
            comment_text = generate_catalyst_comment_text(sym, company_name, item)
            clean_text = _strip_html(comment_text)
            try:
                from ai_news_generator import sanitize_etoro_cashtags
                clean_text = sanitize_etoro_cashtags(clean_text)
            except Exception:
                pass

            print("\n" + "-" * 50)
            print(f"💬 Generated Comment to post under eToro Post {post_id}:\n")
            print(clean_text)
            print("-" * 50 + "\n")

            if dry_run:
                print("   [DRY RUN] Skipping actual eToro API call.")
                published_count += 1
                results.append({
                    'ticker': sym,
                    'post_id': post_id,
                    'headline': item['title'],
                    'hash': n_hash,
                    'dry_run': True,
                })
                break
            else:
                if not etoro_client.is_configured():
                    print("   ❌ eToro API not configured. Cannot post comment.")
                    break

                # Pre-flight Gatekeeper Check
                if verify_and_clean_comment:
                    ok_gate, clean_text, audit_info = verify_and_clean_comment(
                        text=clean_text,
                        primary_ticker=sym,
                        run_ai_review=False
                    )
                    if not ok_gate:
                        print(f"   🛑 CATALYST COMMENT BLOCKED BY GATEKEEPER: {audit_info.get('issues')}")
                        continue

                res = etoro_client.add_post_comment(
                    post_id=post_id,
                    message=clean_text,
                    language="it"
                )

                if res.get("success"):
                    c_id = res.get("id")
                    print(f"   ✅ Successfully posted catalyst comment! Comment ID: {c_id}")
                    gist_storage.mark_news_commented(n_hash, sym, post_id, item['title'])
                    commented_entries[str(n_hash)] = {
                        'ticker': sym.upper(),
                        'post_id': str(post_id),
                        'headline': item['title'],
                        'commented_at': datetime.now(timezone.utc).isoformat(),
                    }
                    published_count += 1
                    results.append({
                        'ticker': sym,
                        'post_id': post_id,
                        'comment_id': c_id,
                        'headline': item['title'],
                        'hash': n_hash,
                    })
                    time.sleep(3)
                    break
                else:
                    print(f"   ❌ Failed to post comment on eToro: {res.get('error')}")

    print("\n" + "=" * 65)
    print(f"🎉 STOCK NEWS COMMENTER FINISHED: {published_count} news comment(s) processed.")
    print("=" * 65)

    return {
        "success": True,
        "comments_published": published_count,
        "results": results
    }


if __name__ == "__main__":
    cli_dry_run = "--dry-run" in sys.argv
    cli_ticker = None
    if "--ticker" in sys.argv:
        idx = sys.argv.index("--ticker")
        if idx + 1 < len(sys.argv):
            cli_ticker = sys.argv[idx + 1]

    run_stock_news_commenter(dry_run=cli_dry_run, specific_ticker=cli_ticker)
