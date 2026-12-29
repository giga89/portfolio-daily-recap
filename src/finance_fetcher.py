"""
Fetch stock data from Yahoo Finance using yfinance
"""

try:
    import yfinance as yf
except ImportError:
    yf = None
from config import PORTFOLIO_TICKERS, BENCHMARKS
import requests
try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None
import os
import re
import math
import time
from datetime import datetime, timezone
import json
try:
    import pytz
    NY_TZ = pytz.timezone('America/New_York')
except ImportError:
    pytz = None
    NY_TZ = None
try:
    import pandas as pd
except ImportError:
    pd = None
try:
    import numpy as np
except ImportError:
    np = None
try:
    import etoro_client
    ETORO_CLIENT_AVAILABLE = True
except ImportError:
    ETORO_CLIENT_AVAILABLE = False

# Orario di apertura e chiusura della borsa USA (9:30 AM a 4:00 PM ET)
US_OPEN_HOUR = 9
US_OPEN_MINUTE = 30
US_CLOSE_HOUR = 16
US_CLOSE_MINUTE = 00

# eToro public API configuration
ETORO_USERNAME = 'AndreaRavalli'
ETORO_CID = 7743547  # Customer ID, discovered via rankings API
ETORO_API_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}


def _fetch_etoro_cid(username):
    """
    Resolve eToro username to Customer ID (CID) via the public rankings API.
    This is a fallback in case the hardcoded CID ever changes.
    """
    try:
        url = f"https://www.etoro.com/sapi/rankings/rankings?username={username}&Period=CurrYear&blocked=false"
        response = requests.get(url, headers=ETORO_API_HEADERS, timeout=15)
        response.raise_for_status()
        data = response.json()
        if data.get('Status') == 'OK' and data.get('Items'):
            return data['Items'][0]['CustomerId']
    except Exception as e:
        print(f"   ⚠️ Could not resolve eToro CID for {username}: {e}")
    return None


def fetch_portfolio_ytd_from_etoro():
    """
    Fetch portfolio YTD directly from eToro's official Public API / MCP endpoint.
    Uses:
      1. etoro_client.fetch_trader_rankings(period="CurrYear") (official & reliable)
      2. etoro_client.fetch_gain_history(granularity="monthly")
      3. Fallback to legacy web sapi endpoints
    """
    import etoro_gain_guard

    def _compound_year(entries, year_str, date_key):
        ytd_compound = 1.0
        has_entries = False
        for entry in entries:
            d = str(entry.get(date_key) or entry.get("date") or entry.get("start") or "")
            if d.startswith(year_str):
                g = float(entry.get("gain", 0.0)) / 100.0
                ytd_compound *= (1.0 + g)
                has_entries = True
        if not has_entries:
            return None
        return round((ytd_compound - 1.0) * 100.0, 2)

    try:
        current_year = datetime.now().year
        current_year_str = str(current_year)

        # Method 1: Official eToro Public API / MCP rankings endpoint
        if ETORO_CLIENT_AVAILABLE and etoro_client.is_configured():
            print(f"   Fetching YTD from official eToro Public API (user: {ETORO_USERNAME})...")
            rankings = etoro_client.fetch_trader_rankings(period="CurrYear")
            if rankings and "gain" in rankings:
                ytd_val = float(rankings["gain"]) * 100.0
                is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
                    ytd_val,
                    period="CurrYear",
                    allow_network=True,
                )
                if not is_bad:
                    print(f"✓ eToro Portfolio YTD (official API / rankings): {ytd_val:.2f}%")
                    return ytd_val
                print(f"WARNING: Rejecting anomalous eToro CurrYear YTD ({ytd_val:+.2f}%): {reason}")

            # Method 1b: monthly gain history compound for current year (sanitized)
            gain_history = etoro_client.fetch_gain_history(granularity="monthly")
            if gain_history:
                clean_history, sanitized, s_reason = etoro_gain_guard.sanitize_gain_history_entries(
                    gain_history,
                    date_key="date",
                )
                if sanitized:
                    print(f"WARNING: Sanitized eToro monthly gain history for YTD: {s_reason}")
                ytd_val = _compound_year(clean_history, current_year_str, "date")
                if ytd_val is not None:
                    is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
                        ytd_val,
                        period="CurrYear",
                        allow_network=True,
                    )
                    if not is_bad:
                        print(f"✓ eToro Portfolio YTD (official API / monthly gain history): {ytd_val:.2f}%")
                        return ytd_val
                    print(f"WARNING: Reconstructed official API YTD still anomalous ({ytd_val:+.2f}%): {reason}")

        # Method 2: Legacy fallback
        print("   Trying userstats API fallback...")
        try:
            cid = _fetch_etoro_cid(ETORO_USERNAME) or ETORO_CID
            stats_url = f"https://www.etoro.com/sapi/userstats/gain/cid/{cid}/history?IncludeSimulation=true&Period=OneYearAgo"
            response = requests.get(stats_url, headers=ETORO_API_HEADERS, timeout=15)
            response.raise_for_status()
            stats_data = response.json()

            for entry in stats_data.get('yearly', []):
                entry_year = int(entry['start'][:4])
                if entry_year == current_year:
                    ytd_value = float(entry['gain'])
                    is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
                        ytd_value,
                        period="CurrYear",
                        allow_network=True,
                    )
                    if not is_bad:
                        print(f"✓ eToro Portfolio YTD (userstats API): {ytd_value:.2f}%")
                        return ytd_value
                    print(f"WARNING: Rejecting anomalous userstats YTD ({ytd_value:+.2f}%): {reason}")
                    break

            monthly_entries = stats_data.get('monthly', [])
            if monthly_entries:
                clean_monthly, sanitized, s_reason = etoro_gain_guard.sanitize_gain_history_entries(
                    monthly_entries,
                    date_key="start",
                )
                if sanitized:
                    print(f"WARNING: Sanitized userstats monthly entries for YTD: {s_reason}")
                ytd_val = _compound_year(clean_monthly, current_year_str, "start")
                if ytd_val is not None:
                    is_bad, reason = etoro_gain_guard.is_etoro_gain_anomalous(
                        ytd_val,
                        period="CurrYear",
                        allow_network=True,
                    )
                    if not is_bad:
                        print(f"✓ eToro Portfolio YTD (reconstructed from sanitized monthly history): {ytd_val:.2f}%")
                        return ytd_val
                    print(f"WARNING: Reconstructed userstats YTD still anomalous ({ytd_val:+.2f}%): {reason}")
        except Exception as e:
            print(f"   ⚠️ Userstats API fallback failed: {e}")

        return None

    except Exception as e:
        print(f"❌ eToro portfolio YTD fetch error: {e}")
        return None


def fetch_portfolio_ytd_from_bullaware():
    """
    DEPRECATED: Use fetch_portfolio_ytd_from_etoro() instead.
    Kept for backward compatibility - now redirects to eToro API.
    """
    print("   (Redirecting to eToro API - BullAware is deprecated for YTD)")
    return fetch_portfolio_ytd_from_etoro()


def calculate_portfolio_ytd(stock_data, portfolio_weights=None):
    """
    Calculate overall portfolio YTD performance as WEIGHTED average
    
    Args:
        stock_data: dict with stock data including 'yearly_change' for each ticker
        portfolio_weights: dict with {ticker: weight_percentage}
    
    Returns:
        float: weighted portfolio YTD performance as percentage
    """
    if not stock_data:
        return 0.0
        
    # Fetch fresh weights from BullAware if not provided
    if portfolio_weights is None:
        portfolio_weights = fetch_portfolio_weights_from_bullaware()
        
    if not portfolio_weights:
        print("⚠️ No portfolio weights available for YTD calculation. Using equal weight fallback.")
        total = sum(data['yearly_change'] for data in stock_data.values())
        return total / len(stock_data)
        
    weighted_sum = 0.0
    total_weight = 0.0
    
    for ticker, data in stock_data.items():
        if ticker in portfolio_weights:
            weight = portfolio_weights[ticker] / 100.0
            weighted_sum += data['yearly_change'] * weight
            total_weight += weight
            
    if total_weight == 0:
        return 0.0
        
    print(f"📊 Calculated Portfolio YTD: {weighted_sum:.2f}%")
    return weighted_sum


def fetch_portfolio_weights():
    """
    Fetch exact portfolio weights from official eToro API, falling back to BullAware if needed.
    """
    if ETORO_CLIENT_AVAILABLE and etoro_client.is_configured():
        print("📊 Fetching portfolio weights from official eToro API...")
        weights = etoro_client.fetch_portfolio_weights()
        if weights:
            return weights
        print("⚠️ Official eToro API returned empty weights, falling back to BullAware...")

    return fetch_portfolio_weights_from_bullaware()


def fetch_portfolio_weights_from_bullaware():
    """
    Fetch individual stock/ETF portfolio weights from BullAware using direct HTTP and Regex.
    Extracts the 'positions' JSON data embedded in the Next.js page.
    Returns dict with {ticker: weight_percentage}
    """
    if ETORO_CLIENT_AVAILABLE and etoro_client.is_configured():
        weights = etoro_client.fetch_portfolio_weights()
        if weights:
            return weights

    print("📊 Fetching portfolio weights from BullAware...")
    
    try:
        url = "https://bullaware.com/etoro/AndreaRavalli"
        # Mimic a browser to avoid potential blocking (though usually not needed for public pages)
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        # Simple retry loop for weights
        max_retries = 3
        response = None
        
        for attempt in range(max_retries):
            try:
                print(f"   Weights fetch attempt {attempt+1}/{max_retries}...")
                response = requests.get(url, headers=headers, timeout=30)
                response.raise_for_status()
                break # Success
            except requests.exceptions.RequestException as e:
                if attempt == max_retries - 1:
                    print(f"❌ Failed to fetch after {max_retries} attempts: {e}")
                    return {}
                print(f"   ⚠️ Timeout or error, retrying: {e}")
                import time
                time.sleep(2)

        content = response.text
        
        # Regex to find the "positions" array in the JSON structure
        # The JSON is often inside a JS string, so quotes might be escaped as \"
        # We handle both "positions" and \"positions\"
        # We also handle the following comma and "copies" or \"copies\"
        pattern = r'\\?"positions\\?":\s*(\[.*?\]),\s*\\?"copies'
        
        match = re.search(pattern, content)
        if not match:
             # Fallback: maybe copies is not after?
             pattern = r'\\?"positions\\?":\s*(\[\{.*?\}\])'
             match = re.search(pattern, content)
        
        if match:
            positions_json = match.group(1)
            # If the extracted string contains escaped quotes like \", we need to unescape them
            # because json.loads expects standard quotes "".
            # However, usually json.loads can't handle \" unless it's a string value.
            # But here we extracted the *list* string: [{\"symbol\":\"TRX\"...}]
            # If we just pass this to json.loads, it will fail if it has \" keys.
            # We can try to replace \" with " globally in the string if it looks escaped.
            if '\\"' in positions_json:
                positions_json = positions_json.replace('\\"', '"')
                
            try:
                positions = json.loads(positions_json)
                
                weights = {}
                for pos in positions:
                    symbol = pos.get('symbol')
                    value = pos.get('value') # This represents the portfolio allocation percentage (0-100)
                    
                    if symbol and value is not None:
                        # Ensure value is treated as a float
                        try:
                            weight = float(value)
                            # Sanity check: weight should be between 0 and 100
                            if 0 < weight <= 100:
                                weights[symbol] = weight
                        except ValueError:
                            continue
                            
                if weights:
                    # Normalize ticker aliases to canonical eToro symbols:
                    # BYD on eToro is 01211.HK (Yahoo Finance is 1211.HK, mapped in portfolio_config.json)
                    ALIAS_MAP = {
                        "1211.HK": "01211.HK",
                        "BESI": "BESI.NV",
                        "GOOGL": "GOOG",
                        "ABT": "ABT.US",
                    }
                    normalized_weights = {}
                    for sym, w in weights.items():
                        canon_sym = ALIAS_MAP.get(sym, sym)
                        normalized_weights[canon_sym] = w
                    # Exclude purged or frozen positions that BullAware may lag in updating
                    PURGED_ASSETS = {
                        "XEON.DE", "XEON", "MAU.PA", "MAU", "SPCX.RTH", "SPCX",
                        "VWCE.L", "IEMG", "NET", "ENI", "DB1.DE", "PYPL", "WCLD", "WCLD.L",
                        "ANT.24-7", "ANT", "MELI", "MNODL.L", "NVTKL.L", "WDEF.L", "WDEF"
                    }
                    weights = {k: v for k, v in normalized_weights.items() if k not in PURGED_ASSETS and v > 0.001}

                    print(f"✓ Successfully extracted {len(weights)} portfolio weights")
                    
                    # Sort by weight descending for logging
                    sorted_weights = dict(sorted(weights.items(), key=lambda x: x[1], reverse=True))
                    for ticker, weight in list(sorted_weights.items())[:5]:
                        print(f"   {ticker}: {weight:.2f}%")
                    if len(sorted_weights) > 5:
                        print(f"   ... and {len(sorted_weights) - 5} more")
                        
                    return weights
                else:
                     print("⚠️ Valid positions JSON found but no valid weights extracted")
            
            except json.JSONDecodeError as e:
                print(f"❌ Error extracting JSON from regex match: {e}")
        else:
            print("❌ Could not find 'positions' JSON block in BullAware page source")
            # Debug: save content to file if needed
            # with open("bullaware_debug.html", "w") as f: f.write(content)

        return {}

    except Exception as e:
        print(f"⚠️ Could not fetch portfolio weights from BullAware: {e}")
        return {}


def _sanitize_history_close(hist, info=None, symbol=""):
    """
    Ensure yfinance history DataFrame has finite Close values.
    If the trailing Close is NaN (common during Yahoo Finance overnight settlement),
    attempt a safe repair using info['regularMarketPrice'] / info['currentPrice']
    only when both the market timestamp date and price scale match; otherwise drop
    NaN Close rows cleanly.
    """
    if pd is None or hist is None or hist.empty or 'Close' not in hist.columns:
        return hist

    if pd.isna(hist['Close'].iloc[-1]):
        hist = hist.copy()
        prev_valid = hist['Close'].dropna()
        if isinstance(info, dict):
            rmp = info.get('regularMarketPrice') or info.get('currentPrice')
            rmp_val = None
            if rmp is not None and not isinstance(rmp, bool):
                try:
                    candidate = float(rmp)
                    if math.isfinite(candidate) and candidate > 0:
                        rmp_val = candidate
                except (TypeError, ValueError):
                    rmp_val = None

            if rmp_val is not None:
                date_ok = True
                if hasattr(hist.index[-1], 'date'):
                    rmt = info.get('regularMarketTime')
                    if isinstance(rmt, (int, float)) and not isinstance(rmt, bool) and rmt > 0:
                        rmt_dt = datetime.fromtimestamp(rmt, tz=timezone.utc)
                        idx_tz = getattr(hist.index, 'tz', None)
                        if idx_tz is not None:
                            rmt_dt = rmt_dt.astimezone(idx_tz)
                        date_ok = (rmt_dt.date() == hist.index[-1].date())
                    else:
                        date_ok = False

                scale_ok = True
                if not prev_valid.empty:
                    last_valid_val = float(prev_valid.iloc[-1])
                    if last_valid_val > 0:
                        ratio = rmp_val / last_valid_val
                        scale_ok = (0.2 <= ratio <= 5.0)

                if date_ok and scale_ok:
                    hist.iloc[-1, hist.columns.get_loc('Close')] = rmp_val
                    print(f"   🔧 [{symbol}] Repaired trailing NaN Close using regularMarketPrice={rmp_val}")

        hist = hist.dropna(subset=['Close'])
    elif hist['Close'].isna().any():
        hist = hist.dropna(subset=['Close'])

    return hist


def fetch_stock_data():
    """
    Fetch daily, monthly, and YTD data for all portfolio tickers using yfinance
    """
    stock_data = {}
    
    for ticker, (yahoo_ticker, descr) in PORTFOLIO_TICKERS.items():
        yahoo_ticker = yahoo_ticker  # Use
        company_name = descr  # Default to symbol
        etoro_symbol = ticker
        
        try:
            # Fetch stock info
            stock = yf.Ticker(yahoo_ticker)
            info = stock.info
            
            # 1. Ottieni l'orario corrente a New York
            now_ny = datetime.now(NY_TZ)
            
            # 2. Determina se siamo in orario PRE-MARKET (prima delle 9:30 AM ET)
            # L'orario di apertura è fissato alle 9:30 AM ET.
            is_pre_market_hours = now_ny.hour < US_OPEN_HOUR or \
                                (now_ny.hour == US_OPEN_HOUR and now_ny.minute < US_OPEN_MINUTE)

            # Get company name
            company_name = info.get('longName', info.get('shortName', yahoo_ticker))
            
            # Get current price
            current_price = info.get('currentPrice', info.get('regularMarketPrice', 0))
            
            # Fetch historical data for daily and monthly calculations
            hist = stock.history(period='1y')
            hist = _sanitize_history_close(hist, info=info, symbol=etoro_symbol)
            
            if hist.empty:
                print(f"No historical data for {etoro_symbol}")
                continue
            
            # Daily change will be calculated after rigorous date, volume, and market hours verification
            daily_change = 0.0
            
            # Calculate monthly change (MTD - Month-To-Date, or full target month on Monthly recap catch-up runs)
            # Use the same hist data we already fetched (period='1y') to ensure consistency
            is_monthly_session = "MONTHLY" in os.getenv("MARKET_SESSION", "").upper()
            target_month_env = os.getenv("TARGET_MONTH", "").strip()
            m_start_str = None
            m_end_str = None
            if is_monthly_session or target_month_env:
                import schedule_guard
                current_year, current_month, m_start_str, m_end_str, _ = (
                    schedule_guard.get_monthly_recap_target_month(
                        target_month_override=target_month_env or None
                    )
                )
            else:
                current_year = datetime.now().year
                current_month = datetime.now().month
            try:
                # Use the existing hist data instead of making another API call
                if not hist.empty:
                    # Normalize timezone - preserve local calendar date via tz_localize(None)
                    hist_copy = hist.copy()
                    if hist_copy.index.tz is not None:
                        hist_copy.index = hist_copy.index.tz_localize(None)
                    hist_copy.index = pd.to_datetime(hist_copy.index).normalize()
                    
                    if m_start_str and m_end_str:
                        mtd_hist_filtered = hist_copy[
                            (hist_copy.index >= pd.Timestamp(m_start_str))
                            & (hist_copy.index <= pd.Timestamp(m_end_str))
                        ]
                    else:
                        current_month_start = pd.Timestamp(f'{current_year}-{current_month:02d}-01')
                        mtd_hist_filtered = hist_copy[hist_copy.index >= current_month_start]
                    
                    # Debug: log data points for sample tickers to verify
                    if etoro_symbol in ['INDO.PA', 'MSFT', 'NVDA', 'AZN.L', 'GLEN.L']:
                        print(f"  [{etoro_symbol}] MTD data points: {len(mtd_hist_filtered)}, dates: {mtd_hist_filtered.index.tolist()}")
                    
                    if len(mtd_hist_filtered) >= 2:
                        mtd_start = mtd_hist_filtered['Close'].iloc[0]
                        mtd_current = mtd_hist_filtered['Close'].iloc[-1]
                        monthly_change = ((mtd_current - mtd_start) / mtd_start) * 100
                    elif len(mtd_hist_filtered) == 1:
                        # Only one data point for this month - no change possible
                        monthly_change = 0.0
                        if etoro_symbol in ['INDO.PA', 'MSFT', 'NVDA']:
                            print(f"  [{etoro_symbol}] Only 1 MTD point - setting monthly_change to 0.0")
                    else:
                        monthly_change = 0.0
                else:
                    monthly_change = 0.0
            except Exception as e:
                print(f"MTD calculation error for {etoro_symbol}: {e}")
                import traceback
                traceback.print_exc()
                monthly_change = 0.0
            
            # Calculate YTD change (from January 1st of current year)
            current_year = datetime.now().year
            try:
                ytd_hist = stock.history(start=f'{current_year}-01-01')
                ytd_hist = _sanitize_history_close(ytd_hist, info=info, symbol=etoro_symbol)
                if len(ytd_hist) >= 2:
                    ytd_start = ytd_hist['Close'].iloc[0]
                    ytd_current = ytd_hist['Close'].iloc[-1]
                    yearly_change = ((ytd_current - ytd_start) / ytd_start) * 100
                else:
                    yearly_change = 0.0
            except Exception as e:
                print(f"YTD calculation error for {etoro_symbol}: {e}")
                yearly_change = 0.0
            
            
            exchange = info.get('exchange', '')
            # Expanded US exchanges list including NYSE Arca (PCX), Pink Sheets (PNK), BATS, etc.
            us_exchanges = ['NASDAQ', 'NYSE', 'AMEX', 'NMS', 'NYQ', 'NAS', 'NGM', 'PCX', 'PNK', 'BTS', 'NCM']
            is_us_stock = exchange in us_exchanges or 'USD' in yahoo_ticker

            # ------------------------------------------------------------------
            # ROBUST MULTI-LAYER CHECK: Has the asset ACTUALLY traded today?
            # Prevents untraded/unopened assets (e.g. INDO.PA at EU open) from
            # falsely reporting yesterday's daily change as today's performance.
            # ------------------------------------------------------------------
            last_bar = hist.iloc[-1]
            last_bar_ts = hist.index[-1]
            last_bar_date = last_bar_ts.date()

            # Determine local exchange timezone and current local time
            if hist.index.tz is not None:
                now_local = datetime.now(hist.index.tz)
            else:
                if yahoo_ticker.endswith('.L'):
                    tz = pytz.timezone('Europe/London') if pytz else None
                elif any(yahoo_ticker.endswith(ext) for ext in ['.PA', '.MI', '.DE', '.CO', '.AS']):
                    tz = pytz.timezone('Europe/Paris') if pytz else None
                elif yahoo_ticker.endswith('.HK'):
                    tz = pytz.timezone('Asia/Hong_Kong') if pytz else None
                else:
                    tz = NY_TZ
                now_local = datetime.now(tz) if tz else datetime.now(NY_TZ) if NY_TZ else datetime.utcnow()

            today_local = now_local.date()
            local_hour = now_local.hour
            local_minute = now_local.minute
            local_weekday = now_local.weekday()  # 0=Monday ... 6=Sunday

            has_traded_today = True
            untraded_reason = ""
            last_volume = hist['Volume'].iloc[-1] if 'Volume' in hist.columns else 0
            intraday_current_close = None

            # 1. Weekend check (Saturday=5, Sunday=6) - stock exchanges closed
            if local_weekday >= 5 and etoro_symbol != 'TRX':
                has_traded_today = False
                untraded_reason = f"Weekend ({now_local.strftime('%A')})"

            # 2. Exchange market opening hours (Pre-market filter)
            elif is_us_stock and (now_ny.hour < US_OPEN_HOUR or (now_ny.hour == US_OPEN_HOUR and now_ny.minute < US_OPEN_MINUTE)):
                has_traded_today = False
                untraded_reason = f"US pre-market ({now_ny.strftime('%H:%M')} ET < 09:30)"
            elif any(yahoo_ticker.endswith(ext) for ext in ['.PA', '.MI', '.DE', '.CO', '.AS']) and local_hour < 9:
                has_traded_today = False
                untraded_reason = f"European pre-market ({now_local.strftime('%H:%M')} < 09:00 CET)"
            elif yahoo_ticker.endswith('.L') and local_hour < 8:
                has_traded_today = False
                untraded_reason = f"UK pre-market ({now_local.strftime('%H:%M')} < 08:00 London)"
            elif yahoo_ticker.endswith('.HK') and (local_hour < 9 or (local_hour == 9 and local_minute < 30)):
                has_traded_today = False
                untraded_reason = f"Hong Kong pre-market ({now_local.strftime('%H:%M')} < 09:30 HKT)"

            # 3. Historical bar date check: latest bar MUST belong to today in local exchange time
            elif last_bar_date < today_local:
                # Fallback: if market is open today, check 5m intraday bars in case 1d bar hasn't rolled over yet
                recovered_intraday = False
                try:
                    intraday = stock.history(period='1d', interval='5m')
                    if not intraday.empty and 'Close' in intraday.columns:
                        intraday = intraday.dropna(subset=['Close'])
                    if not intraday.empty:
                        intra_ts = intraday.index[-1]
                        if intra_ts.tzinfo is not None and now_local.tzinfo is not None:
                            intra_date = intra_ts.tz_convert(now_local.tzinfo).date()
                        else:
                            intra_date = intra_ts.date()
                        if intra_date == today_local:
                            ivol = intraday['Volume'].sum() if 'Volume' in intraday.columns else 1
                            if pd.isna(ivol) or ivol > 0:
                                intraday_current_close = float(intraday['Close'].iloc[-1])
                                last_bar_date = today_local
                                recovered_intraday = True
                except Exception:
                    pass
                if not recovered_intraday:
                    has_traded_today = False
                    untraded_reason = f"Last bar date ({last_bar_date}) is prior to today ({today_local})"

            # 4. Volume check: zero volume indicates no executed trades today (unopened / placeholder bar)
            elif ('Volume' in hist.columns and (pd.isna(last_volume) or last_volume <= 0)) and etoro_symbol != 'TRX':
                has_traded_today = False
                untraded_reason = "Zero or NaN trading volume today"

            # 5. Market Holidays (deterministic check via market_calendar)
            if has_traded_today:
                try:
                    import market_calendar
                    if is_us_stock:
                        is_h, h_name = market_calendar.is_us_market_holiday(today_local)
                        if is_h:
                            has_traded_today = False
                            untraded_reason = f"US Market Holiday ({h_name})"
                    elif any(yahoo_ticker.endswith(ext) for ext in ['.PA', '.MI', '.DE', '.AS']):
                        is_eu_h, eu_h_name = market_calendar.is_all_eu_markets_closed(today_local)
                        if is_eu_h:
                            has_traded_today = False
                            untraded_reason = f"EU Market Holiday ({eu_h_name})"
                except Exception:
                    pass

            # Calculate daily change ONLY if the asset has genuinely traded today
            if has_traded_today and len(hist) >= 2:
                if intraday_current_close is not None:
                    current = intraday_current_close
                    previous = hist['Close'].iloc[-1]
                else:
                    current = hist['Close'].iloc[-1]
                    previous = hist['Close'].iloc[-2]
                if previous and previous > 0:
                    daily_change = ((current - previous) / previous) * 100
                else:
                    daily_change = 0.0
            else:
                daily_change = 0.0
                if untraded_reason:
                    print(f"  ℹ️ [{etoro_symbol}] Day not yet started / untraded ({untraded_reason}) -> daily_change=0.0%")

            # Sanitize non-finite (NaN / Inf) values
            data_degraded = False
            if not math.isfinite(daily_change):
                print(f"⚠️  {etoro_symbol}: daily_change is NaN/non-finite, setting to 0.0")
                daily_change = 0.0
                has_traded_today = False
                data_degraded = True
            if not math.isfinite(monthly_change):
                print(f"⚠️  {etoro_symbol}: monthly_change is NaN/non-finite, setting to 0.0")
                monthly_change = 0.0
                data_degraded = True
            if not math.isfinite(yearly_change):
                print(f"⚠️  {etoro_symbol}: yearly_change is NaN/non-finite, setting to 0.0")
                yearly_change = 0.0
                data_degraded = True

            stock_data[etoro_symbol] = {
                'yahoo_ticker': yahoo_ticker,
                'company_name': company_name,
                'price': current_price,
                'daily_change': daily_change,
                'weekly_change': 0.0,
                'monthly_change': monthly_change,
                'yearly_change': yearly_change,
                'has_traded_today': has_traded_today,
                'is_us_stock': is_us_stock,
                'last_trade_date': str(last_bar_date),
                'data_degraded': data_degraded,
            }

            # Calculate weekly change (5 full trading days from previous Friday close)
            if len(hist) >= 6:
                current = hist['Close'].iloc[-1]
                week_ago = hist['Close'].iloc[-6]
                weekly_change = ((current - week_ago) / week_ago) * 100
            elif len(hist) >= 2:
                current = hist['Close'].iloc[-1]
                week_ago = hist['Close'].iloc[0]
                weekly_change = ((current - week_ago) / week_ago) * 100
            else:
                weekly_change = 0.0

            if not math.isfinite(weekly_change):
                print(f"⚠️  {etoro_symbol}: weekly_change is NaN/non-finite, setting to 0.0")
                weekly_change = 0.0
                data_degraded = True
            stock_data[etoro_symbol]['weekly_change'] = weekly_change
            stock_data[etoro_symbol]['data_degraded'] = data_degraded
            
            print(f"{etoro_symbol} ({yahoo_ticker}): Daily {daily_change:.2f}%, Monthly {monthly_change:.2f}%, Yearly {yearly_change:.2f}%")
            
        except Exception as e:
            print(f"Error fetching data for {etoro_symbol} ({yahoo_ticker}): {e}")
            continue
    
    return stock_data



def calculate_portfolio_daily_change(stock_data, portfolio_weights=None):
    """
    Wrapper for backward compatibility. Calculates weighted daily change.
    """
    return calculate_portfolio_weighted_change(stock_data, portfolio_weights, metric='daily_change')


def calculate_portfolio_weighted_change(stock_data, portfolio_weights=None, metric='daily_change'):
    """
    Calculate overall portfolio performance for a specific metric as WEIGHTED average
    
    Args:
        stock_data: dict with stock data
        portfolio_weights: dict with {ticker: weight_percentage}
        metric: string key to use from stock_data (e.g. 'daily_change', 'weekly_change')
    
    Returns:
        float: weighted portfolio performance as percentage
    """
    if not stock_data:
        return 0.0
    # Fetch fresh weights from BullAware if not provided
    if portfolio_weights is None:
        portfolio_weights = fetch_portfolio_weights_from_bullaware()
    
    # If still no weights, fallback to equal weights with warning
    if not portfolio_weights:
        print("⚠️  No portfolio weights available. Using equal weight fallback.")
        total = sum(data[metric] for data in stock_data.values())
        return total / len(stock_data)

    # AUTO-SYNC: Update local config based on fetched weights
    try:
        from portfolio_manager import sync_portfolio
        # Update JSON config (add new, remove old)
        port_tickers = sync_portfolio(portfolio_weights)
        
        # RELOAD CONFIG: Update the global variable in config module so subsequent calls use it
        import config
        config.PORTFOLIO_TICKERS = port_tickers
        
    except Exception as e:
        print(f"Error during portfolio sync: {e}")
    
    # Calculate weighted average
    weighted_sum = 0.0
    total_weight = 0.0
    missing_weights = []
    
    for ticker, data in stock_data.items():
        if ticker in portfolio_weights:
            weight = portfolio_weights[ticker] / 100.0  # Convert percentage to decimal
            weighted_sum += data[metric] * weight
            total_weight += weight
        else:
            missing_weights.append(ticker)
    
    if missing_weights:
        print(f"⚠️  No weights found for: {', '.join(missing_weights)}")
        print("   These positions are excluded from the weighted calculation")
    
    if total_weight == 0:
        print("⚠️  Total weight is zero. Using equal weight fallback.")
        total = sum(data[metric] for data in stock_data.values())
        return total / len(stock_data)
    
    # Calculate weighted performance
    weighted_performance = weighted_sum
    
    print(f"📊 Weighted Portfolio {metric} Change: {weighted_performance:.2f}%")
    
    return weighted_performance


def fetch_portfolio_history_from_etoro(start_year=2020):
    """
    Fetch historical monthly returns from eToro's public API and calculate cumulative return.
    Returns a pandas Series of cumulative performance (percentage) indexed by date.
    """
    print("📊 Fetching portfolio history from eToro API...")
    try:
        import etoro_gain_guard

        # Try official eToro Public API first
        if ETORO_CLIENT_AVAILABLE and etoro_client.is_configured():
            gain_data = etoro_client.fetch_gain_history(granularity="monthly")
            if gain_data:
                gain_data, sanitized, s_reason = etoro_gain_guard.sanitize_gain_history_entries(
                    gain_data,
                    date_key="date",
                )
                if sanitized:
                    print(f"WARNING: Sanitized official API monthly history: {s_reason}")
                data = []
                current_date = datetime.now()
                current_year = current_date.year
                current_month = current_date.month

                import calendar
                last_day_of_month = calendar.monthrange(current_year, current_month)[1]
                is_month_end = current_date.day >= (last_day_of_month - 1)

                for entry in gain_data:
                    date_str = entry.get('date', '')
                    gain = float(entry.get('gain', 0.0))
                    if not date_str or len(date_str) < 7:
                        continue
                    year = int(date_str[:4])
                    month = int(date_str[5:7])

                    if year == current_year and month == current_month and not is_month_end:
                        continue

                    if year >= start_year:
                        date = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)
                        data.append({'Date': date, 'Monthly_Return': gain})

                if data:
                    df = pd.DataFrame(data).sort_values('Date')
                    df.set_index('Date', inplace=True)
                    df['Return_Decimal'] = df['Monthly_Return'] / 100.0
                    df['Cumulative_Return'] = ((1 + df['Return_Decimal']).cumprod() - 1) * 100.0

                    start_date = pd.Timestamp(f"{start_year}-01-01")
                    if start_date < df.index[0]:
                        start_row = pd.DataFrame({'Monthly_Return': [0.0], 'Return_Decimal': [0.0], 'Cumulative_Return': [0.0]}, index=[start_date])
                        df = pd.concat([start_row, df])

                    print(f"✓ Fetched {len(data)} months of history from official eToro Public API (from {start_year})")
                    return df['Cumulative_Return']

        # Fallback to legacy web sapi endpoint
        cid = ETORO_CID
        url = f"https://www.etoro.com/sapi/userstats/gain/cid/{cid}/history?IncludeSimulation=true&Period=OneYearAgo"
        
        response = requests.get(url, headers=ETORO_API_HEADERS, timeout=30)
        response.raise_for_status()
        stats_data = response.json()
        
        monthly_entries = stats_data.get('monthly', [])
        if not monthly_entries:
            print("❌ No monthly data returned from eToro API")
            return None

        monthly_entries, sanitized, s_reason = etoro_gain_guard.sanitize_gain_history_entries(
            monthly_entries,
            date_key="start",
        )
        if sanitized:
            print(f"WARNING: Sanitized userstats monthly history: {s_reason}")
        
        # Convert to DataFrame
        data = []
        current_date = datetime.now()
        current_year = current_date.year
        current_month = current_date.month
        
        # Check if we're at the end of the month (last 2 days)
        import calendar
        last_day_of_month = calendar.monthrange(current_year, current_month)[1]
        is_month_end = current_date.day >= (last_day_of_month - 1)
        
        for entry in monthly_entries:
            # Parse "2025-01-01T00:00:00Z" format
            start_str = entry['start']
            year = int(start_str[:4])
            month = int(start_str[5:7])
            gain = float(entry['gain'])
            
            # Skip partial current month data unless we're at month end
            if year == current_year and month == current_month and not is_month_end:
                print(f"   Skipping partial month {year}-{month:02d} (not yet complete)")
                continue
            
            if year >= start_year:
                # Use end of month date
                date = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)
                data.append({'Date': date, 'Monthly_Return': gain})
        
        if not data:
            print(f"⚠️ No data found from year {start_year}")
            return None
        
        df = pd.DataFrame(data).sort_values('Date')
        df.set_index('Date', inplace=True)
        
        # Calculate Cumulative Return  
        # Formula: (1 + r1)*(1 + r2)*... - 1
        df['Return_Decimal'] = df['Monthly_Return'] / 100.0
        df['Cumulative_Return'] = ((1 + df['Return_Decimal']).cumprod() - 1) * 100.0
        
        # Add a starting point (0% at start_year-01-01)
        start_date = pd.Timestamp(f"{start_year}-01-01")
        if start_date < df.index[0]:
            start_row = pd.DataFrame({'Monthly_Return': [0.0], 'Return_Decimal': [0.0], 'Cumulative_Return': [0.0]}, index=[start_date])
            df = pd.concat([start_row, df])
        
        print(f"✓ Fetched {len(data)} months of history from eToro API (from {start_year})")
        return df['Cumulative_Return']
        
    except Exception as e:
        print(f"❌ Error fetching portfolio history from eToro: {e}")
        import traceback
        traceback.print_exc()
        return None


def fetch_portfolio_history_from_bullaware(start_year=2020):
    """
    DEPRECATED: Use fetch_portfolio_history_from_etoro() instead.
    Kept for backward compatibility - now redirects to eToro API.
    """
    print("   (Redirecting to eToro API - BullAware is deprecated for history)")
    return fetch_portfolio_history_from_etoro(start_year=start_year)


def fetch_benchmarks_history(start_date='2020-01-01'):
    """
    Fetch historical daily closing data for benchmarks.
    Returns a DataFrame with columns for each benchmark's cumulative return (%).
    """
    print(f"📈 Fetching benchmark history since {start_date}...")
    bench_history = pd.DataFrame()
    
    for etoro_ticker, yahoo_ticker in BENCHMARKS.items():
        try:
            stock = yf.Ticker(yahoo_ticker)
            hist = stock.history(start=start_date)
            hist = _sanitize_history_close(hist, symbol=etoro_ticker)
            
            if not hist.empty:
                # Normalize index to be timezone-naive for alignment across markets
                hist.index = hist.index.tz_localize(None).normalize()
                
                # Calculate cumulative return
                start_price = hist['Close'].iloc[0]
                # (Price / Start_Price - 1) * 100
                cum_return = ((hist['Close'] / start_price) - 1) * 100
                
                # Handle potential duplicate indices if any (rare for daily data but good safety)
                if not cum_return.index.is_unique:
                    cum_return = cum_return.groupby(cum_return.index).last()
                
                bench_history[etoro_ticker] = cum_return
            else:
                print(f"   ⚠️ No history for {etoro_ticker}")
                
        except Exception as e:
            print(f"   ❌ Error fetching history for {etoro_ticker}: {e}")
            
    return bench_history


def fetch_benchmarks_performance(start_date='2020-01-01'):
    """
    Fetch historical performance for benchmarks starting from a specific date.
    Returns a dictionary of cumulative returns for each benchmark.
    """
    history = fetch_benchmarks_history(start_date)
    bench_data = {}
    
    if not history.empty:
        # Get the last valid value for each column
        for col in history.columns:
            clean_series = history[col].dropna()
            if not clean_series.empty:
                last_valid = clean_series.iloc[-1]
                bench_data[col] = last_valid
                print(f"   {col}: {last_valid:+.2f}%")
            else:
                print(f"   ⚠️ No valid data for {col}")
            
    return bench_data


def fetch_benchmarks_monthly_performance():
    """
    Fetch real Month-To-Date (MTD) or target-month performance for all configured benchmarks.
    Returns a dictionary of monthly percentage returns for each benchmark, e.g.:
    {'SPX500': 0.26, 'NSDQ100': 1.15, ...}
    """
    import schedule_guard
    t_year, t_month, month_start, month_end, _ = schedule_guard.get_monthly_recap_target_month()
    next_month_start = (
        f"{t_year + 1}-01-01" if t_month == 12 else f"{t_year}-{t_month + 1:02d}-01"
    )
    print(f"📈 Fetching benchmark monthly performance ({month_start} to {month_end})...")
    bench_data = {}
    
    for etoro_ticker, yahoo_ticker in BENCHMARKS.items():
        try:
            stock = yf.Ticker(yahoo_ticker)
            hist = stock.history(start=month_start, end=next_month_start)
            hist = _sanitize_history_close(hist, symbol=etoro_ticker)
            if not hist.empty and len(hist) >= 2:
                start_p = hist['Close'].iloc[0]
                end_p = hist['Close'].iloc[-1]
                mtd_return = ((end_p - start_p) / start_p) * 100 if start_p else 0.0
                if not math.isfinite(mtd_return):
                    mtd_return = 0.0
                bench_data[etoro_ticker] = round(float(mtd_return), 2)
                print(f"   {etoro_ticker} MTD: {bench_data[etoro_ticker]:+.2f}%")
            elif not hist.empty and len(hist) == 1:
                bench_data[etoro_ticker] = 0.0
            else:
                bench_data[etoro_ticker] = 0.0
        except Exception as e:
            print(f"   ❌ Error fetching monthly benchmark for {etoro_ticker}: {e}")
            bench_data[etoro_ticker] = 0.0
            
    return bench_data


_BENCHMARKS_DAILY_CACHE = {"timestamp": 0.0, "data": None}


def fetch_benchmarks_daily_performance(benchmarks_map=None):
    """
    Fetch real-time / today's daily percentage return for market benchmark indices.
    Returns a dictionary of daily percentage returns, e.g.:
    {'SPX500': -1.11, 'NSDQ100': -2.02, 'GER40': -0.45, ...}
    """
    use_default_map = benchmarks_map is None
    if use_default_map:
        now_ts = time.time()
        if _BENCHMARKS_DAILY_CACHE["data"] and (now_ts - _BENCHMARKS_DAILY_CACHE["timestamp"] < 120.0):
            return dict(_BENCHMARKS_DAILY_CACHE["data"])
        benchmarks_map = {
            'SPX500': '^GSPC',
            'NSDQ100': '^NDX',
            'DJ30': '^DJI',
            'GER40': '^GDAXI',
            'EUSTX50': '^STOXX50E',
            'CHINA50': 'FXI',
        }
    
    bench_data = {}
    print("📈 Fetching benchmark daily performance...")
    
    for symbol, yahoo_ticker in benchmarks_map.items():
        try:
            stock = yf.Ticker(yahoo_ticker)
            # Use period='5d' to ensure at least 2 closing bars are available
            hist = stock.history(period='5d')
            if not hist.empty and 'Close' in hist.columns and pd.isna(hist['Close'].iloc[-1]):
                info = None
                try:
                    info = stock.info
                except Exception:
                    info = None
                hist = _sanitize_history_close(hist, info=info, symbol=symbol)
            else:
                hist = _sanitize_history_close(hist, info=None, symbol=symbol)
            if not hist.empty and len(hist) >= 2:
                prev_p = hist['Close'].iloc[-2]
                curr_p = hist['Close'].iloc[-1]
                # Check if exchange is open today and 1d bar hasn't rolled over yet
                idx_tz = getattr(hist.index, 'tz', None)
                if idx_tz is not None:
                    now_idx_local = datetime.now(idx_tz)
                    last_idx_date = hist.index[-1].date()
                    if last_idx_date < now_idx_local.date() and now_idx_local.weekday() < 5:
                        try:
                            intraday = stock.history(period='1d', interval='5m')
                            if not intraday.empty and 'Close' in intraday.columns:
                                intraday = intraday.dropna(subset=['Close'])
                            if not intraday.empty:
                                intra_ts = intraday.index[-1]
                                intra_date = intra_ts.tz_convert(now_idx_local.tzinfo).date() if intra_ts.tzinfo is not None else intra_ts.date()
                                if intra_date == now_idx_local.date():
                                    prev_p = hist['Close'].iloc[-1]
                                    curr_p = float(intraday['Close'].iloc[-1])
                        except Exception:
                            pass
                chg = ((curr_p - prev_p) / prev_p) * 100 if prev_p else 0.0
                if not math.isfinite(chg):
                    chg = 0.0
                bench_data[symbol] = round(float(chg), 2)
                print(f"   {symbol} ({yahoo_ticker}) Daily: {bench_data[symbol]:+.2f}%")
            elif not hist.empty and len(hist) == 1:
                bench_data[symbol] = 0.0
            else:
                bench_data[symbol] = 0.0
        except Exception as e:
            print(f"   ⚠️ Error fetching daily benchmark for {symbol} ({yahoo_ticker}): {e}")
            bench_data[symbol] = 0.0

    if use_default_map and bench_data:
        _BENCHMARKS_DAILY_CACHE["timestamp"] = time.time()
        _BENCHMARKS_DAILY_CACHE["data"] = dict(bench_data)
            
    return bench_data