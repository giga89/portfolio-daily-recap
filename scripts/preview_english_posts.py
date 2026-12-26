#!/usr/bin/env python3
"""
Strict DRY-RUN Preview Generator for All Post Types
===================================================
Generates real posts using live market data (Yahoo Finance, CoinGecko/Binance/
yfinance, Tavily, eToro public rankings) and real AI models (Gemini / Groq),
WITHOUT publishing to eToro/Telegram or mutating Gist state.

Saves outputs to output/preview_english_posts/ and writes a summary report
to preview_report.md (also appended to $GITHUB_STEP_SUMMARY in GitHub Actions).
"""

import json
import os
import sys
import traceback
from datetime import datetime, timezone

os.environ["DRY_RUN"] = "1"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
OUT_DIR = os.path.join(BASE_DIR, "output", "preview_english_posts")
sys.path.insert(0, SRC_DIR)
os.makedirs(OUT_DIR, exist_ok=True)


def _record(results, name, text, extra=None, session_name=None, primary_ticker=None, stock_data=None, benchmark_daily=None, current_date=None):
    import post_verifier
    import etoro_client
    text = (text or "").strip()
    is_clean, issues, _ = post_verifier.verify_post_deterministic(
        text,
        primary_ticker=primary_ticker,
        session_name=session_name,
        benchmark_daily=benchmark_daily,
        stock_data=stock_data,
        current_date=current_date,
    ) if text else (False, ["CRITICAL: Empty output"], "")
    tags = post_verifier.extract_cashtags(text) if text else []
    non_canonical = [t for t in tags if t in ("ABT", "BESI", "BESI.AS", "1211.HK")]
    unresolved = [t for t in tags if t not in etoro_client.MARKET_IDS]
    resolved_ids = etoro_client.get_market_ids_for_tickers([t for t in tags if t in etoro_client.MARKET_IDS][:4])
    cashtag_ok = (len(tags) <= 4) and not non_canonical and not unresolved
    if len(tags) > 4:
        issues = list(issues) + [f"CASHTAG: {len(tags)} tags (>4): {tags}"]
    if non_canonical:
        issues = list(issues) + [f"CASHTAG: Non-canonical eToro ticker(s): {non_canonical}"]
    if unresolved:
        issues = list(issues) + [f"CASHTAG: Unresolved in MARKET_IDS: {unresolved}"]
    entry = {
        "name": name,
        "session_name": session_name or name,
        "chars": len(text),
        "verifier_clean": is_clean,
        "cashtag_ok": cashtag_ok,
        "cashtags": tags,
        "market_ids": resolved_ids,
        "issues": issues,
        "text": text,
        "extra": extra or {},
    }
    results.append(entry)
    fname = name.lower().replace(" ", "_").replace(":", "").replace("$", "").replace(".", "_") + ".txt"
    with open(os.path.join(OUT_DIR, fname), "w", encoding="utf-8") as f:
        f.write(text)
    print(f"\n{'='*65}\n[{name}] chars={len(text)} | verifier={'PASS' if is_clean else 'FAIL'} | tags={tags} | ids={resolved_ids}\n{'='*65}")
    if issues:
        print(f"Issues: {issues}")
    print(text)


def main():
    results = []
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"Running strict DRY-RUN English post previews at {now_str}...")

    # Load live market data once so EU/US open & US close share certified truth
    stock_data = {}
    benchmark_daily = {}
    sheets_data = {"five_year_return": 174.0}
    portfolio_daily = 0.0
    try:
        import finance_fetcher
        import data_collector
        stock_data = finance_fetcher.fetch_stock_data() or {}
        try:
            benchmark_daily = finance_fetcher.fetch_benchmark_daily() or {}
        except Exception as e:
            print(f"benchmark_daily note: {e}")
        try:
            sheets_data_live = data_collector.collect_sheets_data() if hasattr(data_collector, "collect_sheets_data") else None
            if isinstance(sheets_data_live, dict):
                sheets_data = sheets_data_live
        except Exception:
            pass
        vals = [float(v.get("daily_change", 0.0)) for v in stock_data.values() if v.get("has_traded_today")]
        if vals:
            portfolio_daily = sum(vals) / len(vals)
        print(f"Loaded live stock_data ({len(stock_data)} tickers), benchmark_daily={benchmark_daily}")
    except Exception as e:
        print(f"Live market data fetch warning: {e}")
        traceback.print_exc()

    # 1-3. EU Open, US Open, US Close (demonstrating once-per-day promo guard + no ATH + short news + English + no CTA)
    import formatter
    import daily_promo_guard

    promo_claimed_preview = False
    for session in ("European market open", "U.S. market open", "U.S. market close"):
        try:
            os.environ["MARKET_SESSION"] = session
            include_promo = (
                daily_promo_guard.is_preferred_promo_session(session)
                and not promo_claimed_preview
            )
            if include_promo:
                promo_claimed_preview = True
            recap = formatter.generate_recap(
                stock_data=stock_data,
                portfolio_daily=portfolio_daily,
                sheets_data=sheets_data,
                benchmark_data={"SPX500": 128.0, "NSDQ100": 215.0, "EUSTX50": 65.0},
                ath_distance=-21.67,
                include_promo=include_promo,
            )
            import etoro_sender
            etoro_txt = etoro_sender.build_etoro_post_text(recap, session_name=session)
            _record(
                results,
                session,
                etoro_txt,
                extra={"include_promo": include_promo},
                session_name=session,
                stock_data=stock_data,
                benchmark_daily=benchmark_daily,
            )
        except Exception as e:
            _record(results, session, f"ERROR: {e}", session_name=session)
            traceback.print_exc()

    # 4. Crypto Daily Recap
    try:
        import crypto_fetcher
        import ai_news_generator
        cdata = crypto_fetcher.fetch_crypto_daily_data()
        _, ctext = ai_news_generator.generate_crypto_daily_post(cdata)
        _record(results, "Daily crypto recap", ctext, session_name="Daily crypto recap")
    except Exception as e:
        _record(results, "Daily crypto recap", f"ERROR: {e}", session_name="Daily crypto recap")
        traceback.print_exc()

    # 5. Copy Trading Post
    try:
        import ai_news_generator
        import etoro_client
        rankings = None
        if etoro_client.is_configured():
            try:
                rankings = etoro_client.fetch_trader_rankings(period="CurrYear")
            except Exception:
                rankings = None
        ct_text = ai_news_generator.generate_copy_trading_post(
            rankings_data=rankings,
            portfolio_perf=sheets_data.get("five_year_return", 174.0),
        )
        _record(results, "Copy trading post", ct_text, session_name="Copy trading post")
    except Exception as e:
        _record(results, "Copy trading post", f"ERROR: {e}", session_name="Copy trading post")
        traceback.print_exc()

    # 6. Stock Focus (MRVL — direct comparison to Dec 25 live post)
    try:
        import ai_news_generator
        sym, sf_text = ai_news_generator.generate_stock_focus_post(ticker="MRVL")
        _record(results, f"Stock focus {sym}", sf_text, session_name=f"Stock focus ({sym})", primary_ticker=sym)
    except Exception as e:
        _record(results, "Stock focus MRVL", f"ERROR: {e}", session_name="Stock focus (MRVL)", primary_ticker="MRVL")
        traceback.print_exc()

    # 7. Dividend Announcement (ABT.US — direct comparison to Dec 24 live post)
    try:
        import dividend_tracker
        d_data = dividend_tracker.calculate_copier_dividend_impact(ticker="ABT.US", holding_weight_pct=2.41)
        _, d_text = dividend_tracker.generate_dividend_post_text(d_data)
        _record(results, "Dividend Announcement ABT", d_text, session_name="Dividend Announcement", primary_ticker="ABT.US")
    except Exception as e:
        _record(results, "Dividend Announcement ABT", f"ERROR: {e}", session_name="Dividend Announcement")
        traceback.print_exc()

    # 8. Dividend Pay Day (NVDA)
    try:
        import ai_news_generator
        div_txt = ai_news_generator.generate_dividend_post(
            ticker="NVDA",
            company_name="NVIDIA Corporation",
            pay_date="Dec 23, 2026",
            dps_amount="$0.01 / share",
            div_yield="0.03%",
            weight_pct=5.2,
            risk_score=4,
        )
        _record(results, "Dividend Pay Day NVDA", div_txt, session_name="Dividend Pay Day: NVDA", primary_ticker="NVDA")
    except Exception as e:
        _record(results, "Dividend Pay Day NVDA", f"ERROR: {e}", session_name="Dividend Pay Day: NVDA")
        traceback.print_exc()

    # 9. Community Poll (Friday Top Performers — direct comparison to Dec 25 live poll)
    try:
        import poll_generator
        p_res = poll_generator.publish_etoro_poll(poll_id="friday_performers", dry_run=True)
        poll_preview = (
            f"TITLE: {p_res.get('title')}\n"
            f"OPTIONS: {p_res.get('options')}\n"
            f"TAGS: {p_res.get('tickers')[:4]}\n\n"
            f"{p_res.get('message', '')}"
        )
        _record(results, "Community Poll Friday", poll_preview, session_name="Community Poll")
    except Exception as e:
        _record(results, "Community Poll Friday", f"ERROR: {e}", session_name="Community Poll")
        traceback.print_exc()

    # 10. Catalyst comment (MRVL — verifying current year 2026, English, zero CTA)
    try:
        import stock_news_commenter
        c_txt = stock_news_commenter.generate_catalyst_comment_text(
            "MRVL",
            "Marvell Technology Inc",
            {
                "title": "Marvell highlights post-quantum security readiness for next-gen data center infrastructure",
                "description": "New security standards reinforce Marvell's optical and custom silicon roadmap.",
                "pub_date": now_str,
            },
        )
        _record(results, "Catalyst comment MRVL", c_txt, session_name="Catalyst comment", primary_ticker="MRVL")
    except Exception as e:
        _record(results, "Catalyst comment MRVL", f"ERROR: {e}", session_name="Catalyst comment")
        traceback.print_exc()

    # 11. Holiday Meme EU & US (cross-market aware: Christmas both closed, Labor Day EU open, Easter Monday US open)
    try:
        import datetime as _dt
        import market_calendar
        xmas = _dt.date(2026, 12, 25)
        labor_day = _dt.date(2026, 9, 7)
        easter_mon = _dt.date(2026, 4, 6)
        _record(results, "Holiday Meme EU (Christmas)", market_calendar.generate_holiday_post_text("Christmas Day", market="EU", d=xmas), current_date=xmas)
        _record(results, "Holiday Meme US (Christmas)", market_calendar.generate_holiday_post_text("Christmas Day", market="US", d=xmas), current_date=xmas)
        _record(results, "Holiday Meme US (Labor Day)", market_calendar.generate_holiday_post_text("Labor Day", market="US", d=labor_day), current_date=labor_day)
        _record(results, "Holiday Meme EU (Easter Mon)", market_calendar.generate_holiday_post_text("Easter Monday", market="EU", d=easter_mon), current_date=easter_mon)
    except Exception as e:
        _record(results, "Holiday Meme", f"ERROR: {e}")

    # Save JSON + Markdown summary report
    json_path = os.path.join(OUT_DIR, "preview_results.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"generated_at": now_str, "results": results}, f, indent=2, ensure_ascii=False)

    md_lines = [
        f"# English Post Overhaul — Dry-Run Preview ({now_str})",
        "",
        "| Post Type | Chars | Promo | Cashtags (eToro IDs) | Verifier | Issues |",
        "|---|---:|:---:|---|:---:|---|",
    ]
    for r in results:
        promo_flag = "YES (1/day)" if r["extra"].get("include_promo") else ("NO" if "include_promo" in r["extra"] else "-")
        v_flag = "PASS" if (r["verifier_clean"] and r.get("cashtag_ok", True)) else "FAIL"
        ct_str = f"{len(r.get('cashtags', []))}/4: {', '.join('$'+t for t in r.get('cashtags', []))} `{r.get('market_ids', [])}`"
        iss = "; ".join(r["issues"][:2]).replace("|", "/") if r["issues"] else "-"
        md_lines.append(f"| {r['name']} | {r['chars']} | {promo_flag} | {ct_str} | {v_flag} | {iss} |")

    md_lines.append("")
    for r in results:
        md_lines.append(f"## {r['name']} ({r['chars']} chars, verifier: {'PASS' if r['verifier_clean'] else 'FAIL'}, tags: `{r.get('cashtags', [])}` -> `{r.get('market_ids', [])}`)")
        if r["issues"]:
            md_lines.append(f"**Issues:** `{r['issues']}`")
        md_lines.append("```text")
        md_lines.append(r["text"])
        md_lines.append("```")
        md_lines.append("")

    md_text = "\n".join(md_lines)
    md_path = os.path.join(OUT_DIR, "preview_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_text)

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as f:
            f.write(md_text + "\n")

    passed = sum(1 for r in results if r["verifier_clean"] and r.get("cashtag_ok", True))
    print(f"\nDONE: {passed}/{len(results)} previews passed deterministic & cashtag verification. Saved to {OUT_DIR}")


if __name__ == "__main__":
    main()
