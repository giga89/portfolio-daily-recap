#!/usr/bin/env python3
"""
eToro Social Feed Sender
========================
Formats and publishes portfolio recaps directly to the eToro Social Feed.
Supports:
  • Uploading image attachments (Top & Flop / Winners & Losers card)
  • Converting recap text with cashtags (e.g. $NVDA, $PLTR)
  • Returning direct post links
"""

import os
import re
from typing import Optional, List, Tuple
import etoro_client


def _strip_html(text: str) -> str:
    """Remove HTML tags and markdown asterisks used by Telegram/HTML formatters."""
    text = re.sub(r"<b>(.*?)</b>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<i>(.*?)</i>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<u>(.*?)</u>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<a[^>]*>(.*?)</a>", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    # Remove markdown bold/italic asterisks & underscores (**text**, __text__, *text*)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"__(.*?)__", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\w)\*([^\*\n]+)\*(?!\w)", r"\1", text)
    text = text.replace("**", "")
    # Remove '#' hashtags (useless on eToro, only $cashtags work)
    text = re.sub(r"#([A-Za-z0-9_]+)", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def build_etoro_post_text(
    plain_recap: str,
    portfolio_daily: Optional[float] = None,
    top_performers: Optional[List[Tuple[str, float]]] = None,
    session_name: str = "Daily recap",
) -> str:
    """
    Format a clean post suitable for the eToro Social Feed.
    Max 4000 chars.
    """
    clean_text = _strip_html(plain_recap)

    # Cleanly truncate if needed to fit eToro limit
    if len(clean_text) > 3700:
        cut = clean_text.rfind('\n\n', 0, 3700)
        if cut == -1:
            cut = clean_text.rfind('\n', 0, 3700)
        if cut == -1:
            cut = 3700
        clean_text = clean_text[:cut].rstrip()

    try:
        from ai_news_generator import sanitize_etoro_cashtags
        clean_text = sanitize_etoro_cashtags(clean_text)
    except Exception:
        pass
    return clean_text.strip()[:3950]


LAST_PUBLISHED_POST_ID = None


def send_etoro_post(
    text: str,
    image_path: Optional[str] = None,
    language: str = "en",
    session_name: Optional[str] = None,
    stock_data: Optional[dict] = None,
    benchmark_daily: Optional[dict] = None,
) -> bool:
    """
    Format and send a post to the eToro Social Feed using official eToro API.

    Args:
        text (str): Post content in plain text / markdown / HTML.
        image_path (str, optional): Local path to image file to attach.
        language (str): Post language code (default "en").
        session_name (str, optional): Market session label for deterministic checks.
        stock_data (dict, optional): Certified Yahoo Finance stock performance dict.
        benchmark_daily (dict, optional): Certified Yahoo Finance index performance dict.

    Returns:
        bool: True if published successfully, False otherwise
    """
    global LAST_PUBLISHED_POST_ID
    if not etoro_client.is_configured():
        print("   ⏭️  eToro API not configured (ETORO_USER_KEY missing).")
        return False

    print("📢 Publishing post to eToro Social Feed...")
    attachment_objects = []

    # Upload attachment if provided
    if image_path and os.path.exists(image_path):
        print(f"   🖼️ Uploading media attachment: {os.path.basename(image_path)}")
        att = etoro_client.upload_attachment(image_path)
        if att and att.get("url"):
            attachment_objects.append(att)
            print(f"   ✓ Media attached: {att.get('url', '')[:80]}...")
        else:
            print("   ⚠️ Media upload failed, continuing with text-only post.")

    clean_content = _strip_html(text)
    try:
        from post_verifier import (
            verify_post_deterministic,
            clean_etoro_formatting,
            limit_cashtags,
            sanitize_or_prune_post_content,
        )
        is_clean, issues, verified_draft = verify_post_deterministic(
            clean_content,
            session_name=session_name,
            benchmark_daily=benchmark_daily,
            stock_data=stock_data,
        )
        if not is_clean:
            print(f"⚠️ Pre-publication verifier flagged issues: {issues}. Tentativo di auto-depurazione / epurazione...")
            sanitized_content, is_now_clean, remaining_issues = sanitize_or_prune_post_content(
                clean_content,
                session_name=session_name,
                benchmark_daily=benchmark_daily,
                stock_data=stock_data,
            )
            if is_now_clean:
                print(f"✅ [AUTO-EPURAZIONE]: Post depurato/epurato con successo. Procedo alla pubblicazione su eToro.")
                clean_content = limit_cashtags(clean_etoro_formatting(sanitized_content), max_tags=4)
            else:
                print(f"🛑 ETORO POST BLOCKED BY PRE-PUBLICATION GATE (anche dopo tentativi di epurazione): {remaining_issues}")
                return False
        else:
            clean_content = limit_cashtags(clean_etoro_formatting(verified_draft), max_tags=4)
    except Exception as e_ver:
        print(f"⚠️ Pre-publication verifier check in etoro_sender: {e_ver}")

    try:
        from ai_news_generator import sanitize_etoro_cashtags
        clean_content = sanitize_etoro_cashtags(clean_content)
    except Exception:
        pass

    # Automatically resolve all mentioned cashtags to unique eToro market IDs (strictly max 4)
    found_tickers = re.findall(r"\$([A-Za-z0-9\.\-]+)", clean_content)
    unique_tickers = []
    seen_market_ids = set()
    for t in found_tickers:
        t_clean = t.rstrip(".,:;!?")
        tu = t_clean.upper()
        # Skip numeric currency/scale amounts ($100, $10,000., $197.16M, $4.2B, $1.8T)
        if not tu or re.match(r"^\d+(?:[.,]\d+)*[KMBT%]?$", tu):
            continue
        mid = etoro_client.MARKET_IDS.get(tu)
        if mid is not None and mid not in seen_market_ids:
            seen_market_ids.add(mid)
            unique_tickers.append(t_clean)
    valid_tickers = unique_tickers[:4]
    market_ids = etoro_client.get_market_ids_for_tickers(valid_tickers)
    if market_ids:
        print(f"   🏷️ Tagged eToro markets (max 4): {valid_tickers} -> IDs {market_ids}")

    res = etoro_client.create_post(
        content=clean_content,
        language=language,
        attachment_objects=attachment_objects if attachment_objects else None,
        market_ids=market_ids if market_ids else None,
    )

    if res.get("success"):
        post_id = res.get("id")
        LAST_PUBLISHED_POST_ID = post_id
        _, _, username = etoro_client.get_credentials()
        print(f"   ✅ Published on eToro! Profile: https://www.etoro.com/people/{username}")
        if post_id:
            print(f"   🔗 Post ID: {post_id}")
        return True
    else:
        LAST_PUBLISHED_POST_ID = None
        print(f"   ❌ Failed to publish on eToro: {res.get('error')}")
        return False


def build_stock_focus_cross_link_comment(recent_count: int = 3) -> str:
    """
    Build a cross-linking comment referencing the last 3 Stock Focus posts.
    """
    import time
    from stock_focus_card import TICKER_THEMES

    # Retrieve last used tickers from gist / local analytics
    try:
        from gist_storage import get_used_stock_focus_tickers
        used = get_used_stock_focus_tickers()
    except Exception:
        used = []

    if not used or len(used) < recent_count:
        default_top = ["PLTR", "NVDA", "CCJ", "SX7PEX.DE", "LLY"]
        used = (used + [t for t in default_top if t not in used])

    recent = used[-recent_count:]
    recent.reverse()  # most recent first

    lines = [
        "💡 <b>PORTFOLIO POSITION DEEP-DIVES</b>",
        "If you want to explore individual holdings and our long-term thesis, here are the latest Stock Focus posts:\n"
    ]

    for idx, ticker in enumerate(recent, 1):
        info = TICKER_THEMES.get(ticker, {})
        sector = info.get("sector", "Company")
        thesis = info.get("thesis", "Long-term fundamental growth thesis.")
        lines.append(f"{idx}️⃣ <b>${ticker}</b> · {sector}\n   ↳ <i>{thesis}</i>\n")

    lines.append("Full notes and breakdowns are available on my profile.")
    return "\n".join(lines)


def send_delayed_cross_link_comment(
    post_id: str,
    delay_seconds: int = 600,
    language: str = "en",
) -> bool:
    """
    Wait `delay_seconds` (default 10 minutes) then post the cross-linking comment under `post_id`.
    """
    import time
    if not post_id or not etoro_client.is_configured():
        return False

    if delay_seconds > 0:
        print(f"⏳ Waiting {delay_seconds // 60} minutes ({delay_seconds}s) before posting cross-link comment...")
        time.sleep(delay_seconds)

    comment_msg = build_stock_focus_cross_link_comment(recent_count=3)
    clean_msg = _strip_html(comment_msg)

    print(f"💬 Posting cross-link comment to eToro post {post_id}...")
    res = etoro_client.add_post_comment(
        post_id=post_id,
        message=clean_msg,
        language=language,
    )
    return res.get("success", False)

