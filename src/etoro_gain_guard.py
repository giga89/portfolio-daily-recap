#!/usr/bin/env python3
"""
Anti-glitch guard for eToro performance, monthly returns, and profile metrics.

Detects mathematically impossible or contradictory values returned by eToro APIs
(for example: Gain=-21.36% when PeakToValley=-4.42% and ProfitableMonthsPct=100%,
or sudden WinRatio drops while Trades count is unchanged) and provides clean
USD-adjusted market-data fallback estimates.
"""

import json
import math
import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

DEFAULT_ETORO_CID = 7743547
_RANKINGS_CACHE_TTL_SEC = 120.0
_RANKINGS_CACHE: Dict[Tuple[int, str], Tuple[float, Optional[Dict[str, Any]]]] = {}
_ETORO_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}
_LSE_USD_OVERRIDES = {"IB01.L": "USD"}
_MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fetch_etoro_period_rankings(
    period: str,
    cid: int = DEFAULT_ETORO_CID,
    force: bool = False,
) -> Optional[Dict[str, Any]]:
    """Fetch public eToro rankings payload for a period with a 120s in-memory cache."""
    cache_key = (cid, period)
    now_ts = time.time()
    if not force and cache_key in _RANKINGS_CACHE:
        ts, cached_data = _RANKINGS_CACHE[cache_key]
        if (now_ts - ts) < _RANKINGS_CACHE_TTL_SEC:
            return cached_data

    url = f"https://www.etoro.com/sapi/rankings/cid/{cid}/rankings/?Period={period}"
    try:
        resp = requests.get(url, headers=_ETORO_HEADERS, timeout=12)
        if resp.status_code == 200:
            data = resp.json().get("Data")
            if isinstance(data, dict):
                _RANKINGS_CACHE[cache_key] = (now_ts, data)
                return data
    except Exception as exc:
        print(f"WARNING: etoro_gain_guard could not fetch rankings ({period}): {exc}")

    _RANKINGS_CACHE[cache_key] = (now_ts, None)
    return None


def is_etoro_gain_anomalous(
    gain_pct: float,
    period: str = "CurrMonth",
    rankings_data: Optional[Dict[str, Any]] = None,
    reference_gain_pct: Optional[float] = None,
    tolerance_pp: float = 2.5,
    cid: int = DEFAULT_ETORO_CID,
    allow_network: bool = False,
) -> Tuple[bool, str]:
    """
    Validate an eToro percentage gain against PeakToValley, ProfitableMonthsPct,
    and an optional market-derived reference return.

    Returns (is_anomalous, reason).
    """
    if gain_pct is None:
        return True, "non-finite gain"
    try:
        g = float(gain_pct)
    except (TypeError, ValueError):
        return True, "non-finite gain"
    if not math.isfinite(g):
        return True, "non-finite gain"

    if rankings_data is None and allow_network:
        rankings_data = fetch_etoro_period_rankings(period, cid=cid)

    if isinstance(rankings_data, dict):
        p2v = rankings_data.get("PeakToValley")
        if p2v is None:
            p2v = rankings_data.get("peakToValley")
        if p2v is not None:
            try:
                p2v_f = float(p2v)
                if math.isfinite(p2v_f) and p2v_f <= 0 and g < (p2v_f - tolerance_pp):
                    return (
                        True,
                        f"eToro {period} Gain ({g:+.2f}%) is mathematically impossible vs PeakToValley ({p2v_f:+.2f}%)",
                    )
            except (TypeError, ValueError):
                pass

        if period == "CurrMonth":
            prof_mo = rankings_data.get("ProfitableMonthsPct")
            if prof_mo is None:
                prof_mo = rankings_data.get("profitableMonthsPct")
            if prof_mo is not None:
                try:
                    prof_mo_f = float(prof_mo)
                    if math.isfinite(prof_mo_f) and prof_mo_f >= 99.9 and g <= -1.0:
                        return (
                            True,
                            f"eToro CurrMonth Gain ({g:+.2f}%) contradicts ProfitableMonthsPct={prof_mo_f:.1f}%",
                        )
                except (TypeError, ValueError):
                    pass

    if reference_gain_pct is not None:
        try:
            ref_f = float(reference_gain_pct)
            if math.isfinite(ref_f) and abs(g - ref_f) >= 12.0:
                return (
                    True,
                    f"eToro {period} Gain ({g:+.2f}%) diverges by {abs(g - ref_f):.2f}pp from market estimate ({ref_f:+.2f}%)",
                )
        except (TypeError, ValueError):
            pass

    return False, "OK"


def is_perf_jump_anomalous(
    new_perf: float,
    prev_perf: float,
    daily_change_pct: Optional[float] = None,
    days_gap: int = 1,
) -> Tuple[bool, str]:
    """Check Gist perf_history continuity before persisting a new cumulative return point."""
    try:
        new_f = float(new_perf)
        prev_f = float(prev_perf)
    except (TypeError, ValueError):
        return True, "non-finite performance value"
    if not (math.isfinite(new_f) and math.isfinite(prev_f)):
        return True, "non-finite performance value"

    base = 1.0 + prev_f / 100.0
    if base <= 0:
        return False, "OK"

    implied_ret = ((1.0 + new_f / 100.0) / base - 1.0) * 100.0
    if (
        days_gap <= 4
        and daily_change_pct is not None
        and math.isfinite(float(daily_change_pct))
        and abs(float(daily_change_pct)) < 5.0
        and abs(implied_ret - float(daily_change_pct)) >= 12.0
    ):
        d_f = float(daily_change_pct)
        return (
            True,
            f"Implied equity jump ({implied_ret:+.2f}%) in {days_gap}d contradicts daily change ({d_f:+.2f}%)",
        )

    if days_gap <= 2 and abs(implied_ret) >= 15.0:
        return (
            True,
            f"Extreme implied equity jump ({implied_ret:+.2f}%) in {days_gap}d",
        )

    return False, "OK"


def _infer_ticker_currency(ticker: str) -> str:
    """Infer native trading currency for a portfolio ticker."""
    if ticker in _LSE_USD_OVERRIDES:
        return _LSE_USD_OVERRIDES[ticker]
    upper = ticker.upper()
    if upper.endswith((".MI", ".DE", ".PA", ".AS", ".NV")):
        return "EUR"
    if upper.endswith(".L"):
        return "GBP"
    if upper.endswith(".HK"):
        return "HKD"
    return "USD"


def _load_default_weights_and_tickers() -> Tuple[Dict[str, float], Dict[str, str]]:
    """Load portfolio weights and Yahoo ticker mapping from repository JSON files."""
    weights: Dict[str, float] = {}
    ticker_map: Dict[str, str] = {}

    weights_path = os.path.join(_ROOT_DIR, "data", "portfolio_weights.json")
    if os.path.exists(weights_path):
        try:
            with open(weights_path, "r", encoding="utf-8") as f:
                raw_w = json.load(f)
            if isinstance(raw_w, dict):
                weights = {str(k): float(v) for k, v in raw_w.items()}
        except Exception:
            pass

    cfg_path = os.path.join(_ROOT_DIR, "portfolio_config.json")
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                raw_cfg = json.load(f)
            tickers_section = raw_cfg.get("tickers", {}) if isinstance(raw_cfg, dict) else {}
            for etoro_sym, meta in tickers_section.items():
                if isinstance(meta, (list, tuple)) and meta:
                    ticker_map[str(etoro_sym)] = str(meta[0])
                elif isinstance(meta, str):
                    ticker_map[str(etoro_sym)] = meta
        except Exception:
            pass

    return weights, ticker_map


def _strip_tz(index: Any) -> Any:
    if getattr(index, "tz", None) is not None:
        return index.tz_localize(None)
    return index


def _extract_close_series(df: Any, symbol: str) -> Any:
    """Safely extract a single ticker's Close series from a yfinance download DataFrame."""
    import pandas as pd

    if df is None or df.empty:
        return pd.Series(dtype=float)

    if isinstance(df.columns, pd.MultiIndex):
        if "Close" in df.columns.get_level_values(0):
            close_df = df["Close"]
            if symbol in close_df.columns:
                return close_df[symbol].dropna()
        elif "Close" in df.columns.get_level_values(-1):
            try:
                return df.xs("Close", axis=1, level=-1)[symbol].dropna()
            except Exception:
                return pd.Series(dtype=float)
        return pd.Series(dtype=float)

    if symbol in df.columns:
        return df[symbol].dropna()
    if "Close" in df.columns:
        return df["Close"].dropna()
    return pd.Series(dtype=float)


def _fallback_stock_data_month_return(
    weights: Dict[str, float],
    stock_data: Optional[Dict[str, Any]],
) -> Optional[float]:
    if not stock_data or not weights:
        return None
    weighted_sum = 0.0
    covered_weight = 0.0
    for ticker, w in weights.items():
        info = stock_data.get(ticker)
        if not isinstance(info, dict):
            continue
        val = info.get("monthly_change")
        if val is None:
            continue
        try:
            fval = float(val)
            wf = float(w)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fval) and wf > 0:
            weighted_sum += fval * wf
            covered_weight += wf
    if covered_weight >= 50.0:
        return round(weighted_sum / covered_weight, 2)
    return None


def estimate_month_usd_return(
    weights: Optional[Dict[str, float]] = None,
    stock_data: Optional[Dict[str, Any]] = None,
    target_year: Optional[int] = None,
    target_month: Optional[int] = None,
) -> Optional[float]:
    """
    Estimate USD-adjusted weighted monthly portfolio return from market closes
    and FX pairs via yfinance. Falls back to stock_data monthly_change if needed.
    """
    now_utc = datetime.now(timezone.utc)
    y = int(target_year) if target_year is not None else now_utc.year
    m = int(target_month) if target_month is not None else now_utc.month

    default_weights, ticker_map = _load_default_weights_and_tickers()
    use_weights = dict(weights) if weights else default_weights
    if not use_weights:
        return None

    try:
        import pandas as pd
        import yfinance as yf

        month_start = date(y, m, 1)
        next_month_start = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
        dl_start = (month_start - timedelta(days=7)).strftime("%Y-%m-%d")
        dl_end = next_month_start.strftime("%Y-%m-%d")
        month_start_ts = pd.Timestamp(month_start)
        next_month_ts = pd.Timestamp(next_month_start)

        fx_pairs = {"EUR": "EURUSD=X", "GBP": "GBPUSD=X", "HKD": "HKDUSD=X"}
        yf_syms = sorted(
            {
                ticker_map.get(sym, sym)
                for sym in use_weights.keys()
                if ticker_map.get(sym, sym)
            }
            | set(fx_pairs.values())
        )
        if not yf_syms:
            return _fallback_stock_data_month_return(use_weights, stock_data)

        df = yf.download(
            yf_syms,
            start=dl_start,
            end=dl_end,
            progress=False,
            auto_adjust=True,
        )

        fx_ret: Dict[str, float] = {"USD": 0.0}
        for ccy, fx_sym in fx_pairs.items():
            s = _extract_close_series(df, fx_sym)
            if not s.empty:
                s_idx = _strip_tz(s.index)
                prev_s = s[s_idx < month_start_ts]
                curr_s = s[(s_idx >= month_start_ts) & (s_idx < next_month_ts)]
                if not prev_s.empty and not curr_s.empty:
                    p0 = float(prev_s.iloc[-1])
                    p1 = float(curr_s.iloc[-1])
                    if math.isfinite(p0) and math.isfinite(p1) and p0 > 0:
                        fx_ret[ccy] = (p1 / p0) - 1.0
                else:
                    fx_ret[ccy] = 0.0
            else:
                fx_ret[ccy] = 0.0

        weighted_sum = 0.0
        covered_weight = 0.0
        for etoro_sym, w in use_weights.items():
            try:
                wf = float(w)
            except (TypeError, ValueError):
                continue
            if wf <= 0:
                continue
            yf_sym = ticker_map.get(etoro_sym, etoro_sym)
            s = _extract_close_series(df, yf_sym)
            if s.empty:
                continue
            s_idx = _strip_tz(s.index)
            prev_s = s[s_idx < month_start_ts]
            curr_s = s[(s_idx >= month_start_ts) & (s_idx < next_month_ts)]
            if prev_s.empty or curr_s.empty:
                continue
            p0 = float(prev_s.iloc[-1])
            p1 = float(curr_s.iloc[-1])
            if not (math.isfinite(p0) and math.isfinite(p1) and p0 > 0):
                continue
            loc_ret = (p1 / p0) - 1.0
            ccy = _infer_ticker_currency(etoro_sym)
            usd_ret = (1.0 + loc_ret) * (1.0 + fx_ret.get(ccy, 0.0)) - 1.0
            if math.isfinite(usd_ret):
                weighted_sum += usd_ret * wf
                covered_weight += wf

        if covered_weight >= 65.0:
            return round((weighted_sum / covered_weight) * 100.0, 2)
    except Exception as exc:
        print(f"WARNING: estimate_month_usd_return yfinance error for {y}-{m:02d}: {exc}")

    return _fallback_stock_data_month_return(use_weights, stock_data)


def reconstruct_clean_ytd_from_monthly(
    monthly_map: Dict[int, float],
    target_month: int,
    clean_month_gain: float,
) -> float:
    """Compound months 1..target_month-1 from monthly_map with clean_month_gain for target_month."""
    comp = 1.0
    for m_idx in range(1, target_month):
        val = monthly_map.get(m_idx)
        if val is not None:
            comp *= 1.0 + float(val) / 100.0
    comp *= 1.0 + float(clean_month_gain) / 100.0
    return round((comp - 1.0) * 100.0, 2)


def _prev_year_month(year: int, month: int) -> Tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _recompute_year_total(row: Dict[str, Optional[float]]) -> float:
    comp = 1.0
    has_val = False
    for m_name in _MONTHS_SHORT:
        val = row.get(m_name)
        if val is not None:
            comp *= 1.0 + float(val) / 100.0
            has_val = True
    return round((comp - 1.0) * 100.0, 2) if has_val else 0.0


def sanitize_monthly_returns_matrix(
    matrix: Dict[str, Dict[str, Optional[float]]],
    cid: int = DEFAULT_ETORO_CID,
    rankings_curr_month: Optional[Dict[str, Any]] = None,
    rankings_curr_year: Optional[Dict[str, Any]] = None,
    rankings_one_year: Optional[Dict[str, Any]] = None,
    mtd_fallback: Optional[float] = None,
    allow_network: bool = True,
    now: Optional[datetime] = None,
) -> Tuple[Dict[str, Dict[str, Optional[float]]], bool, str]:
    """
    Validate active and immediately preceding month in a Year x Month returns matrix.
    Replaces mathematically anomalous eToro values with clean USD market estimates
    and recomputes the affected year's compounded Total.
    """
    out: Dict[str, Dict[str, Optional[float]]] = {y: dict(row) for y, row in matrix.items()}
    now_dt = now if now is not None else datetime.now(timezone.utc)
    curr_year, curr_month = now_dt.year, now_dt.month
    prev_year, prev_month = _prev_year_month(curr_year, curr_month)

    sanitized_reasons: List[str] = []
    affected_years = set()

    # Check active month against CurrMonth rankings
    curr_y_str = str(curr_year)
    curr_m_name = _MONTHS_SHORT[curr_month - 1]
    if curr_y_str in out and out[curr_y_str].get(curr_m_name) is not None:
        curr_val = float(out[curr_y_str][curr_m_name])  # type: ignore[arg-type]
        rk_cm = rankings_curr_month
        if rk_cm is None and allow_network:
            rk_cm = fetch_etoro_period_rankings("CurrMonth", cid=cid)
        is_bad, reason = is_etoro_gain_anomalous(
            curr_val,
            period="CurrMonth",
            rankings_data=rk_cm,
            cid=cid,
            allow_network=False,
        )
        if is_bad:
            replacement = mtd_fallback
            if replacement is None and allow_network:
                replacement = estimate_month_usd_return(target_year=curr_year, target_month=curr_month)
            if replacement is not None:
                out[curr_y_str][curr_m_name] = round(float(replacement), 2)
                affected_years.add(curr_y_str)
                sanitized_reasons.append(
                    f"{curr_y_str}-{curr_month:02d}: {reason}; replaced with {float(replacement):+.2f}%"
                )

    # Check immediately preceding month against OneYearAgo rankings (handles Jan rollover)
    prev_y_str = str(prev_year)
    prev_m_name = _MONTHS_SHORT[prev_month - 1]
    if prev_y_str in out and out[prev_y_str].get(prev_m_name) is not None:
        prev_val = float(out[prev_y_str][prev_m_name])  # type: ignore[arg-type]
        rk_1y = rankings_one_year
        if rk_1y is None and allow_network:
            rk_1y = fetch_etoro_period_rankings("OneYearAgo", cid=cid)
        is_bad, reason = is_etoro_gain_anomalous(
            prev_val,
            period="OneYearAgo",
            rankings_data=rk_1y,
            cid=cid,
            allow_network=False,
        )
        if is_bad:
            replacement = None
            if allow_network:
                replacement = estimate_month_usd_return(target_year=prev_year, target_month=prev_month)
            if replacement is not None:
                out[prev_y_str][prev_m_name] = round(float(replacement), 2)
                affected_years.add(prev_y_str)
                sanitized_reasons.append(
                    f"{prev_y_str}-{prev_month:02d}: {reason}; replaced with {float(replacement):+.2f}%"
                )

    # Check active year Total against CurrYear rankings
    if curr_y_str in out and curr_y_str not in affected_years:
        curr_total = out[curr_y_str].get("Total")
        if curr_total is not None:
            rk_cy = rankings_curr_year
            if rk_cy is None and allow_network:
                rk_cy = fetch_etoro_period_rankings("CurrYear", cid=cid)
            is_bad, reason = is_etoro_gain_anomalous(
                float(curr_total),
                period="CurrYear",
                rankings_data=rk_cy,
                cid=cid,
                allow_network=False,
            )
            if is_bad:
                affected_years.add(curr_y_str)
                sanitized_reasons.append(f"{curr_y_str} Total: {reason}; recomputed from months")

    for y_str in affected_years:
        out[y_str]["Total"] = _recompute_year_total(out[y_str])

    if sanitized_reasons:
        return out, True, "; ".join(sanitized_reasons)
    return out, False, "OK"


def sanitize_gain_history_entries(
    entries: List[Dict[str, Any]],
    cid: int = DEFAULT_ETORO_CID,
    date_key: str = "date",
    rankings_curr_month: Optional[Dict[str, Any]] = None,
    rankings_one_year: Optional[Dict[str, Any]] = None,
    mtd_fallback: Optional[float] = None,
    allow_network: bool = True,
    now: Optional[datetime] = None,
) -> Tuple[List[Dict[str, Any]], bool, str]:
    """
    Validate active and immediately preceding monthly entries in a raw eToro gain history list.
    Returns (sanitized_entries, was_sanitized, reason).
    """
    if not entries:
        return [], False, "OK"

    now_dt = now if now is not None else datetime.now(timezone.utc)
    curr_year, curr_month = now_dt.year, now_dt.month
    prev_year, prev_month = _prev_year_month(curr_year, curr_month)
    curr_prefix = f"{curr_year}-{curr_month:02d}"
    prev_prefix = f"{prev_year}-{prev_month:02d}"

    out: List[Dict[str, Any]] = []
    reasons: List[str] = []

    for entry in entries:
        item = dict(entry)
        d_str = str(item.get(date_key) or item.get("date") or item.get("start") or "")
        if len(d_str) >= 7 and (d_str.startswith(curr_prefix) or d_str.startswith(prev_prefix)):
            is_curr = d_str.startswith(curr_prefix)
            period = "CurrMonth" if is_curr else "OneYearAgo"
            rk = rankings_curr_month if is_curr else rankings_one_year
            if rk is None and allow_network:
                rk = fetch_etoro_period_rankings(period, cid=cid)
            try:
                g_val = float(item.get("gain", 0.0))
            except (TypeError, ValueError):
                g_val = float("nan")
            is_bad, reason = is_etoro_gain_anomalous(
                g_val,
                period=period,
                rankings_data=rk,
                cid=cid,
                allow_network=False,
            )
            if is_bad:
                replacement = mtd_fallback if is_curr else None
                ty, tm = (curr_year, curr_month) if is_curr else (prev_year, prev_month)
                if replacement is None and allow_network:
                    replacement = estimate_month_usd_return(target_year=ty, target_month=tm)
                if replacement is not None:
                    item["gain"] = round(float(replacement), 2)
                    reasons.append(f"{ty}-{tm:02d}: {reason}; replaced with {float(replacement):+.2f}%")
        out.append(item)

    if reasons:
        return out, True, "; ".join(reasons)
    return out, False, "OK"


def guard_profile_win_rate(
    fresh_profile: Dict[str, Any],
    cached_profile: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Guard against transient eToro WinRatio glitches (e.g. 61.6% -> 25.2% with unchanged trades_1y).
    Returns a copy of fresh_profile with glitched win rates preserved from cached_profile.
    """
    out = dict(fresh_profile or {})
    if not cached_profile:
        return out

    fresh_trades = out.get("trades_1y")
    cached_trades = cached_profile.get("trades_1y")
    if fresh_trades is None or cached_trades is None:
        return out

    try:
        trades_stable = abs(int(fresh_trades) - int(cached_trades)) <= 5
    except (TypeError, ValueError):
        return out

    if not trades_stable:
        return out

    for key in ("win_rate_1y", "win_rate_2y"):
        fresh_wr = out.get(key)
        cached_wr = cached_profile.get(key)
        if fresh_wr is None or cached_wr is None:
            continue
        try:
            f_val = float(fresh_wr)
            c_val = float(cached_wr)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f_val) and math.isfinite(c_val) and abs(f_val - c_val) >= 20.0:
            print(
                f"WARNING: etoro_gain_guard preserved cached {key}={c_val:.1f}% "
                f"(rejected anomalous {f_val:.1f}% with stable trades_1y={fresh_trades})"
            )
            out[key] = cached_wr

    return out
