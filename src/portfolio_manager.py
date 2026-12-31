
import json
import os
try:
    import yfinance as yf
except ImportError:
    yf = None

# DEFAULT DATA MOVED HERE TO AVOID CIRCULAR IMPORT WITH CONFIG.PY
# REAL ACTIVE ASSETS IN ANDREA RAVALLI'S ETORO PORTFOLIO
DEFAULT_TICKERS = {
    # Cash, Fixed Income & Macro ETFs
    'IB01.L': ('IB01.L', 'iShares $ Treasury Bond 0-1yr UCITS ETF'),
    'INDO.PA': ('INDO.PA', 'Amundi MSCI Indonesia UCITS ETF Acc'),
    'PPFB.DE': ('PPFB.DE', 'iShares Physical Gold ETC'),
    'SX7PEX.DE': ('EXV1.DE', 'iShares STOXX Europe 600 Banks UCITS ETF'),
    'TRIG.L': ('TRIG.L', 'The Renewables Infrastructure Group Ltd'),
    'IEUR': ('IEUR', 'iShares Core MSCI Europe ETF'),
    'IQQL.DE': ('IQQL.DE', 'iShares Listed Private Equity UCITS ETF'),
    'VOF.L': ('VOF.L', 'VinaCapital Vietnam Opportunity Fund'),
    
    # Healthcare & Pharma
    'ABT.US': ('ABT', 'Abbott Laboratories'),
    'HUM': ('HUM', 'Humana Inc'),
    'ABBV': ('ABBV', 'AbbVie Inc'),
    'AZN.L': ('AZN.L', 'AstraZeneca PLC'),
    'LLY': ('LLY', 'Eli Lilly and Co'),
    
    # Tech, AI & Semiconductors
    'AMD': ('AMD', 'Advanced Micro Devices Inc'),
    'AMZN': ('AMZN', 'Amazon.com Inc'),
    'MRVL': ('MRVL', 'Marvell Technology Inc'),
    'MSFT': ('MSFT', 'Microsoft Corporation'),
    'GOOG': ('GOOGL', 'Alphabet Inc'),
    'TSM': ('TSM', 'Taiwan Semiconductor Manufacturing Co'),
    'NVDA': ('NVDA', 'NVIDIA Corporation'),
    'AVGO': ('AVGO', 'Broadcom Inc'),
    'PLTR': ('PLTR', 'Palantir Technologies Inc'),
    'BESI.NV': ('BESI.AS', 'BE Semiconductor Industries N.V.'),
    
    # Energy, Nuclear, Utilities & Commodities
    'ENI.MI': ('ENI.MI', 'Eni S.p.A.'),
    'ENEL.MI': ('ENEL.MI', 'Enel S.p.A.'),
    'CCJ': ('CCJ', 'Cameco Corp.'),
    'GLEN.L': ('GLEN.L', 'Glencore PLC'),
    
    # Automotive, Luxury & Industrials
    'PRY.MI': ('PRY.MI', 'Prysmian S.p.A.'),
    '1919.HK': ('1919.HK', 'COSCO SHIPPING Holdings Co Ltd'),
    'VOW3.DE': ('VOW3.DE', 'Volkswagen AG'),
    '01211.HK': ('1211.HK', 'BYD Co Ltd'),
    'ULVR.L': ('ULVR.L', 'Unilever PLC'),
    
    # E-Commerce, Fintech, Pre-IPO, Retail & Crypto
    'ETOR': ('ETOR', 'eToro Group Ltd'),
    '2318.HK': ('2318.HK', 'Ping An Insurance Group'),
    'WMT': ('WMT', 'Walmart Inc.'),
    'TRX': ('TRX-USD', 'TRON'),
}

DEFAULT_EMOJIS = {
    # Cash, Fixed Income & Macro ETFs
    'IB01.L': '💵',    # US Treasury short-term bonds
    'INDO.PA': '🌴',   # Indonesia
    'PPFB.DE': '🥇',   # Physical Gold
    'SX7PEX.DE': '🏛️', # Banking
    'TRIG.L': '🌬️',    # Renewables (Wind/Solar)
    'IEUR': '🌍',     # Europe
    'IQQL.DE': '🔥',   # Listed Private Equity
    'VOF.L': '🌏',     # Vietnam Opportunity Fund
    
    # Healthcare & Pharmaceuticals
    'AZN.L': '🧬',
    'ABT': '🏥',
    'ABT.US': '🏥',
    'ABBV': '💉',
    'LLY': '💊',
    'HUM': '🏥',
    
    # Technology & Semiconductors
    'AVGO': '🔌',
    'AMD': '💻',
    'NVDA': '🤖',
    'TSM': '🏭',
    'MSFT': '💻',
    'AMZN': '📦',
    'GOOG': '🔍',
    'PLTR': '🛡️',
    'NET': '☁️',
    'MRVL': '📊',
    'BESI.NV': '🔬',
    'BESI': '🔬',
    
    # Energy, Utilities & Commodities
    'CCJ': '⚡',
    'ENEL.MI': '🔋',
    'ENI.MI': '⛽',
    'ENI': '⛽',
    'GLEN.L': '⛏️',
    'PRY.MI': '🔌',
    
    # Automotive, Luxury & Industrials
    'VOW3.DE': '🚗',
    '1919.HK': '🚢',
    '01211.HK': '🔋',  # BYD (canonical eToro ticker)
    '1211.HK': '🔋',   # BYD (Yahoo Finance alias)
    'ULVR.L': '🧼',    # Unilever
    
    # E-Commerce, Fintech, Pre-IPO, Retail & Crypto
    'WMT': '🛒',
    'ETOR': '🏛️',
    '2318.HK': '🏦',
    'TRX': '🪙',
    'DB1.DE': '📊',
    'PYPL': '💳',
}

CONFIG_FILE = os.path.join(os.path.dirname(__file__), '../portfolio_config.json')

from gist_storage import get_portfolio_config, save_portfolio_config as save_gist_config

def load_config():
    """
    Load portfolio configuration, prioritizing Gist storage.
    Migration path:
    1. Try Gist: If valid config found, use it.
    2. Try Local File: If Gist empty/fail, load local JSON.
    3. Fallback: Use Defaults.
    
    If loaded from local/defaults but Gist was empty, we SAVE to Gist to initialize it.
    """
    # 1. Try Gist
    try:
        gist_tickers, gist_emojis = get_portfolio_config()
        if gist_tickers:
            print("✅ Loaded portfolio config from Gist")
            config = {
                "tickers": gist_tickers,
                "emojis": gist_emojis
            }
            # Auto-migration for bad tickers
            needs_save = False
            # Purge any Russian / untradeable assets
            for russian_t in ["MNODL.L", "NVTKL.L"]:
                if russian_t in config["tickers"]:
                    config["tickers"].pop(russian_t, None)
                    needs_save = True
                if russian_t in config.get("emojis", {}):
                    config["emojis"].pop(russian_t, None)
                    needs_save = True
            if "ABT.US" not in config["tickers"]:
                config["tickers"]["ABT.US"] = ["ABT", "Abbott Laboratories"]
                config["emojis"]["ABT.US"] = config["emojis"].get("ABT", "🏥")
                needs_save = True
            # Fix ABT.US yahoo ticker if it was stored as "ABT.US" instead of "ABT"
            if config["tickers"].get("ABT.US", [""])[0] == "ABT.US":
                config["tickers"]["ABT.US"] = ["ABT", "Abbott Laboratories"]
                needs_save = True

            # Fix BYD HK: on eToro the canonical ticker is 01211.HK, while Yahoo Finance uses 1211.HK
            if "1211.HK" in config["tickers"]:
                config["tickers"].pop("1211.HK", None)
                config["tickers"]["01211.HK"] = ["1211.HK", "BYD Co Ltd"]
                if "1211.HK" in config.get("emojis", {}):
                    config["emojis"]["01211.HK"] = config["emojis"].pop("1211.HK")
                else:
                    config.setdefault("emojis", {})["01211.HK"] = "🔋"
                if "1211.HK" in config.get("added_dates", {}):
                    config["added_dates"]["01211.HK"] = config["added_dates"].pop("1211.HK")
                needs_save = True
            if "01211.HK" in config["tickers"] and config["tickers"]["01211.HK"][0] != "1211.HK":
                config["tickers"]["01211.HK"] = ["1211.HK", "BYD Co Ltd"]
                config.setdefault("emojis", {}).setdefault("01211.HK", "🔋")
                needs_save = True

            # Fix BESI.NV (BE Semiconductor): eToro key is BESI.NV, Yahoo ticker is BESI.AS
            if "BESI" in config["tickers"]:
                config["tickers"].pop("BESI", None)
                config["tickers"]["BESI.NV"] = ["BESI.AS", "BE Semiconductor Industries N.V."]
                config.get("emojis", {}).pop("BESI", None)
                config.setdefault("emojis", {})["BESI.NV"] = "🔬"
                needs_save = True
            if "BESI.NV" not in config["tickers"] or config["tickers"].get("BESI.NV", [""])[0] != "BESI.AS":
                config["tickers"]["BESI.NV"] = ["BESI.AS", "BE Semiconductor Industries N.V."]
                config.setdefault("emojis", {})["BESI.NV"] = "🔬"
                needs_save = True

            # Fix GOOG vs GOOGL: eToro key is GOOG, Yahoo ticker is GOOGL
            if "GOOGL" in config["tickers"]:
                config["tickers"].pop("GOOGL", None)
                config["tickers"]["GOOG"] = ["GOOGL", "Alphabet Inc"]
                config.get("emojis", {}).pop("GOOGL", None)
                config.setdefault("emojis", {})["GOOG"] = "🔍"
                needs_save = True
            
            # Fix ENI emoji
            for eni_key in ["ENI", "ENI.MI"]:
                if eni_key in config["tickers"]:
                    if config["emojis"].get(eni_key) in ["🆕", None]:
                        config["emojis"][eni_key] = "⛽"
                        needs_save = True

            # Add new positions: IB01.L
            if "IB01.L" not in config["tickers"]:
                config["tickers"]["IB01.L"] = ["IB01.L", "iShares Treasury Bond 0-1yr UCITS ETF"]
            # Ensure purged positions are removed: XEON.DE, MAU.PA, SPCX.RTH, SPCX, ANT.24-7, MELI, WCLD, WCLD.L, NOVO-B.CO, WDEF.L, WDEF, and legacy unheld assets
            for purged in ["XEON.DE", "VWCE.L", "IEMG", "ABT", "NET", "ENI", "DB1.DE", "PYPL", "MAU.PA", "WCLD", "WCLD.L", "SPCX.RTH", "SPCX", "ANT.24-7", "ANT", "MELI", "NOVO-B.CO", "NOVO-B", "NVO", "WDEF.L", "WDEF"]:
                if purged in config.get("tickers", {}):
                    del config["tickers"][purged]
                    needs_save = True
                if purged in config.get("emojis", {}):
                    del config["emojis"][purged]
                    needs_save = True

            if "IB01.L" not in config.get("tickers", {}):
                config["tickers"]["IB01.L"] = ["IB01.L", "iShares $ Treasury Bond 0-1yr UCITS ETF"]
                config["emojis"]["IB01.L"] = "💵"
                needs_save = True

            if needs_save:
                print("🔄 Applying auto-migration to fix ticker mappings in Gist...")
                save_config(config)

            # Always check for expired '\ud83c\udd95' badges — independent of BullAware sync
            if expire_new_emojis(config):
                save_config(config)

            return config
    except Exception as e:
        print(f"⚠️ Failed to load config from Gist: {e}")

    # 2. Try Local File
    if os.path.exists(CONFIG_FILE):
        print("ℹ️ Verify local config fallback...")
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                local_data = json.load(f)
                if expire_new_emojis(local_data):
                    save_config(local_data)
                # If we are here, it means Gist was empty or failed. 
                # We should try to push this local data to Gist to initialize it.
                print("📤 Initializing Gist config from local file...")
                save_gist_config(local_data.get('tickers', {}), local_data.get('emojis', {}))
                return local_data
        except Exception as e:
            print(f"Error loading config file: {e}")

    # 3. Defaults
    cfg = migrate_from_defaults()
    if expire_new_emojis(cfg):
        save_config(cfg)
    return cfg

def get_added_dates():
    """Get the dictionary of when tickers were added."""
    return load_config().get('added_dates', {})


def expire_new_emojis(config: dict) -> bool:
    """
    Check every ticker whose emoji is still '🆕' (\U0001F195) (NEW) and
    replace it with a permanent emoji once it has been in the portfolio
    for more than 7 days.

    This function is safe to call at any time — it modifies `config` in-place
    and returns True if any emoji was updated (so the caller knows to persist).

    The replacement priority:
      1. DEFAULT_EMOJIS (hardcoded per ticker)
      2. '📊' generic chart fallback
    """
    from datetime import date as _date, datetime as _datetime

    added_dates = config.get('added_dates', {})
    emojis      = config.get('emojis', {})
    changed     = False

    today = _date.today()
    for ticker, emoji in list(emojis.items()):
        if emoji not in ['\U0001F195', '🆕']:
            continue   # nothing to do for non-new tickers

        added_str = added_dates.get(ticker)
        if not added_str:
            # Ticker marked as new but no date recorded — treat as old
            days = 999
        else:
            try:
                days = (today - _datetime.fromisoformat(added_str).date()).days
            except Exception:
                days = 0  # can't parse — leave as-is

        if days > 7:
            replacement = DEFAULT_EMOJIS.get(ticker, '📊')
            print(f"🕒 {ticker}: 🆕 expired ({days}d) → {replacement}")
            emojis[ticker] = replacement
            changed = True

    return changed

def migrate_from_defaults():
    """Create JSON config from the defaults."""
    print("⚠️ Using hardcoded defaults")
    config_data = {
        "tickers": DEFAULT_TICKERS,
        "emojis": DEFAULT_EMOJIS
    }
    # Try to save to both Gist and Local
    save_config(config_data) 
    return config_data

def save_config(data):
    """Save configuration to BOTH Gist and local JSON."""
    # 1. Local Save
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4, sort_keys=True, ensure_ascii=False)
        print(f"✅ Portfolio configuration saved to {CONFIG_FILE}")
    except Exception as e:
        print(f"❌ Error saving local config: {e}")

    # 2. Gist Save
    try:
        save_gist_config(data.get('tickers', {}), data.get('emojis', {}))
        print("✅ Portfolio configuration sync to Gist")
    except Exception as e:
        print(f"❌ Error syncing config to Gist: {e}")

def get_tickers():
    """Get the active tickers dictionary."""
    return load_config().get('tickers', {})

def get_emojis():
    """Get the emoji mapping."""
    return load_config().get('emojis', {})

def lookup_ticker_info(symbol):
    """
    Attempt to find valid Yahoo Finance ticker and name for a given symbol.
    Returns (yahoo_ticker, name) or None if validation fails.
    """
    # Guard: If symbol is purely numeric without an exchange suffix (e.g. "1035"),
    # it's an unresolved eToro instrument ID, NOT a valid ticker! Never resolve to random HK tickers.
    if str(symbol).isdigit():
        print(f"⚠️ Rejecting pure numeric symbol '{symbol}' — looks like an unresolved eToro instrument ID, not a ticker.")
        return symbol, symbol

    candidates = [symbol]
    
    # Heuristics for common variations
    if not '.' in symbol:
        candidates.append(f"{symbol}-USD")  # Crypto
        candidates.append(f"{symbol}.L")    # London
        candidates.append(f"{symbol}.DE")   # Germany
        candidates.append(f"{symbol}.MI")   # Milan

    # For HK tickers with 5-digit codes (BullAware pads some with leading zero),
    # also try the 4-digit canonical Yahoo Finance form (e.g., 01211.HK -> 1211.HK)
    if symbol.endswith('.HK'):
        numeric_part = symbol[:-3]
        if len(numeric_part) == 5 and numeric_part[0] == '0':
            candidates.insert(1, numeric_part[1:] + '.HK')

    # For Euronext Amsterdam (.NV on eToro -> .AS on Yahoo Finance)
    if symbol.endswith('.NV'):
        candidates.insert(1, symbol[:-3] + '.AS')
    if symbol.endswith('.US'):
        candidates.insert(1, symbol[:-3])
    
    print(f"🔎 Attempting to resolve details for new asset: {symbol}")
    
    for cand in candidates:
        try:
            ticker = yf.Ticker(cand)
            # Fetch minimal data to verify
            info = ticker.info
            # Check if it has a valid price or name
            if info and ('regularMarketPrice' in info or 'currentPrice' in info):
                name = info.get('longName', info.get('shortName', symbol))
                print(f"   ✓ Found match: {cand} ({name})")
                return cand, name
        except Exception:
            continue
            
    print(f"   ⚠️ Could not automatically resolve Yahoo ticker for {symbol}. Using symbol as is.")
    return symbol, symbol  # Fallback

def sync_portfolio(bullaware_weights):
    """
    Synchronize the local configuration with the weights fetched from BullAware/eToro.
    - Adds new tickers found in BullAware/eToro
    - Removes tickers no longer in BullAware/eToro
    """
    if not bullaware_weights:
        return {}

    ALIAS_NORMALIZATION = {
        "1211.HK": "01211.HK",
        "BESI": "BESI.NV",
        "GOOGL": "GOOG",
        "ABT": "ABT.US",
    }
    PURGED_ASSETS = {"XEON.DE", "VWCE.L", "IEMG", "NET", "ENI", "DB1.DE", "PYPL", "MAU.PA", "WCLD", "WCLD.L", "SPCX.RTH", "SPCX", "ANT.24-7", "ANT", "MELI", "MNODL.L", "NVTKL.L", "WDEF.L", "WDEF"}
    normalized_weights = {}
    for k, v in bullaware_weights.items():
        if k in PURGED_ASSETS:
            continue
        if isinstance(v, (int, float)) and v <= 0.0:
            continue
        canon_k = ALIAS_NORMALIZATION.get(k, k)
        if canon_k not in PURGED_ASSETS:
            normalized_weights[canon_k] = v
    bullaware_weights = normalized_weights

    current_config = load_config()
    current_tickers = current_config.get('tickers', {})
    current_emojis = current_config.get('emojis', {})
    
    bullaware_keys = set(bullaware_weights.keys())
    config_keys = set(current_tickers.keys())
    
    # 1. REMOVE: Tickers in local config but NOT in BullAware
    to_remove = config_keys - bullaware_keys
    if to_remove:
        print(f"♻️  Removing {len(to_remove)} assets no longer in portfolio: {', '.join(to_remove)}")
        for k in to_remove:
            current_tickers.pop(k, None)
            current_emojis.pop(k, None) # Optional cleanup
            
    # 2. ADD: Tickers in BullAware but NOT in local config
    to_add = bullaware_keys - config_keys
    if to_add:
        print(f"🆕 Discovered {len(to_add)} new assets. Attempting to auto-configure...")
        from datetime import date
        today_iso = date.today().isoformat()
        
        # Initialize added_dates if not present
        if 'added_dates' not in current_config:
            current_config['added_dates'] = {}
            
        for k in to_add:
            if k in DEFAULT_TICKERS:
                yahoo_ticker, name = DEFAULT_TICKERS[k]
            else:
                yahoo_ticker, name = lookup_ticker_info(k)
            current_tickers[k] = [yahoo_ticker, name] # Use list for JSON compatibility
            # Try to assign a default emoji
            current_emojis[k] = DEFAULT_EMOJIS.get(k, "🆕")
            current_config['added_dates'][k] = today_iso
            
    # 3. MAINTENANCE: expire '🆕' badges older than 7 days
    if expire_new_emojis(current_config):
        # expire_new_emojis already printed per-ticker messages
        pass

    # Save if changes were made or maintenance happened
    # We always save to ensure added_dates are persisted locally and in Gist (if we update Gist schema support)
    current_config['tickers'] = current_tickers
    current_config['emojis'] = current_emojis
    # Note: added_dates is currently stored in local JSON structure. 
    # Gist storage might filter it out if not updated to support it, 
    # but currently saving the whole dict to local file preserves it.
    save_config(current_config)

    return current_tickers


# ── Dual / Multi-Exchange Ticker Tags & Related Competitors Mapping ───────────

MULTI_TAG_MAP = {
    'ENI.MI': ['$ENI.MI', '$E'],
    'ENI': ['$ENI.MI', '$E'],
    'AZN.L': ['$AZN.L', '$AZN'],
    '01211.HK': ['$01211.HK'],
    '1211.HK': ['$01211.HK'],
    '1919.HK': ['$1919.HK'],
    '2318.HK': ['$2318.HK'],
    'ULVR.L': ['$ULVR.L', '$UL'],
    'VOW3.DE': ['$VOW3.DE'],
    'ABT.US': ['$ABT.US', '$ABT'],
    'ABT': ['$ABT.US', '$ABT'],
    'PRY.MI': ['$PRY.MI'],
    'ENEL.MI': ['$ENEL.MI'],
    'WMT': ['$WMT'],
    'MRVL': ['$MRVL'],
    'AMD': ['$AMD'],
    'BESI.NV': ['$BESI.NV', '$BESI', '$BESI.AS'],
    'BESI': ['$BESI.NV', '$BESI', '$BESI.AS'],
}

RELATED_TICKERS_MAP = {
    'NVDA': ['$AMD', '$AVGO', '$TSM'],
    'AMD': ['$NVDA', '$TSM', '$AVGO'],
    'MSFT': ['$GOOG', '$AMZN', '$AAPL'],
    'AMZN': ['$WMT', '$MSFT', '$GOOG'],
    'WMT': ['$AMZN', '$COST', '$TGT'],
    'GOOG': ['$MSFT', '$AMZN', '$META'],
    'LLY': ['$ABBV', '$AZN.L', '$PFE'],
    'PLTR': ['$SNOW', '$AI', '$MSFT'],
    'AVGO': ['$NVDA', '$QCOM', '$TXN'],
    'TSM': ['$NVDA', '$AVGO', '$INTC', '$BESI.NV'],
    'MRVL': ['$NVDA', '$AVGO', '$AMD'],
    'BESI.NV': ['$ASML.AS', '$AMAT', '$LRCX', '$TSM', '$NVDA'],
    'BESI': ['$ASML.AS', '$AMAT', '$LRCX', '$TSM', '$NVDA'],
    'ABBV': ['$LLY', '$AZN.L', '$JNJ'],
    'ABT.US': ['$MDT', '$BSX', '$SYK'],
    'HUM': ['$UNH', '$CVS', '$CI'],
    'CCJ': ['$URA', '$LEU', '$NXE'],
    'ENEL.MI': ['$IBE.MC', '$EDP.LS', '$RWE.DE'],
    'ENI.MI': ['$SHEL', '$TTE', '$BP'],
    'ETOR': ['$HOOD', '$COIN', '$IBKR'],
    'GLEN.L': ['$RIO.L', '$BHP.L', '$AAL.L'],
    'PRY.MI': ['$NEX.PA', '$NKT.CO', '$ENEL.MI'],
    'VOW3.DE': ['$MBG.DE', '$BMW.DE', '$P911.DE'],
    'ULVR.L': ['$PG', '$NESN.SW', '$KO'],
    '01211.HK': ['$TSLA', '$NIO', '$XPEV'],
    '1211.HK': ['$TSLA', '$NIO', '$XPEV'],
    '1919.HK': ['$ZIM', '$MATX', '$1138.HK'],
    '2318.HK': ['$2628.HK', '$3968.HK', '$939.HK'],
    'SX7PEX.DE': ['$BAC', '$JPM', '$HSBA.L'],
    'IEUR': ['$VGK', '$EZU', '$FEZ'],
    'IQQL.DE': ['$BX', '$KKR', '$PSP'],
    'IEMG': ['$EEM', '$VWO'],
    'INDO.PA': ['$EIDO', '$IEMG'],
    'PPFB.DE': ['$GLD', '$IAU', '$SLV'],
    'IB01.L': ['$SHY', '$BIL', '$TLT'],
    'TRIG.L': ['$UKW.L', '$FSFL.L', '$ENEL.MI'],
    'VOF.L': ['$VNM', '$VEIL.L'],
    'TRX': ['$BTC', '$ETH', '$SOL'],
    'AZN.L': ['$LLY', '$ABBV', '$PFE'],
}

# ══════════════════════════════════════════════════════════════════════════════
# MASTER PORTFOLIO ASSETS METADATA CATALOG (SINGLE SOURCE OF TRUTH)
# ══════════════════════════════════════════════════════════════════════════════
PORTFOLIO_ASSETS_METADATA = {
    # ── US Tech & AI Megatrend ───────────────────────────────────────────────
    "NVDA": {
        "ticker": "NVDA", "yahoo_ticker": "NVDA", "name": "NVIDIA Corporation", "emoji": "🤖",
        "asset_class": "Stock", "sector": "AI & Semiconductors", "geo": "USA", "tier": "Core Growth",
        "is_dividend_paying": True, "dividend_policy": "Growing quarterly dividend (~0.6% yield), paired with heavy reinvestment in R&D and AI infrastructure", "annual_yield_pct": 0.6, "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "domain": "nvidia.com", "color": (118, 185, 0),
        "desc": "Undisputed global leader in accelerated computing GPUs and full-stack AI enterprise infrastructure.",
        "thesis": "De facto monopoly in hardware acceleration for generative AI, anchored by the irreplaceable CUDA software ecosystem and leading Blackwell and Vera Rubin architectures.",
        "upside_catalysts": [
            "Insatiable GPU cluster demand from all major cloud hyperscalers (Microsoft, Amazon, Google, Meta)",
            "Full-scale ramp and record shipments of the new Blackwell platforms",
            "Growing monetization of NVIDIA AI Enterprise software and InfiniBand/Spectrum-X networking"
        ],
        "downside_risks": [
            "Cyclicality of capital expenditure budgets among major tech customers",
            "Geopolitical restrictions and export controls on advanced chips to China",
            "Emerging competition from custom ASIC chips for inference-only workloads"
        ],
        "related_tickers": ["$AMD", "$AVGO", "$TSM"], "primary_tags": ["$NVDA"]
    },
    "AMD": {
        "ticker": "AMD", "yahoo_ticker": "AMD", "name": "Advanced Micro Devices Inc", "emoji": "💻",
        "asset_class": "Stock", "sector": "AI & Semiconductors", "geo": "USA", "tier": "Core Growth",
        "is_dividend_paying": False, "dividend_policy": "No dividend paid; full reinvestment in R&D across Instinct AI accelerators and Zen/CDNA architectures", "annual_yield_pct": 0.0, "frequency": "None",
        "domain": "amd.com", "color": (237, 28, 36),
        "desc": "Leading innovator in high-performance CPUs, data center GPUs (Instinct MI300/MI325 series), and adaptive computing (Xilinx).",
        "thesis": "Primary credible challenger to NVIDIA in accelerated data center computing (Instinct MI300X/MI325X/MI350X), steady share gains in x86 server CPUs (EPYC) at Intel's expense, and strategic diversification through adaptive silicon (Xilinx).",
        "upside_catalysts": [
            "Accelerating adoption of Instinct MI300X/MI325X/MI350X AI accelerators across top cloud hyperscalers (Microsoft Azure, Meta, Oracle Cloud)",
            "Continued market share gains in data center server processors (EPYC) versus Intel",
            "Rapid maturation of the open-source ROCm software stack lowering barriers for AI workloads",
            "Leading position in NPU-integrated client processors (Ryzen AI for next-generation PCs)"
        ],
        "downside_risks": [
            "Software moat and switching inertia of NVIDIA's proprietary CUDA ecosystem",
            "Allocation constraints and bottlenecks in CoWoS advanced packaging capacity at TSMC",
            "Cyclical demand in consumer gaming and console segments"
        ],
        "related_tickers": ["$NVDA", "$TSM", "$AVGO"], "primary_tags": ["$AMD"]
    },
    "MSFT": {
        "ticker": "MSFT", "yahoo_ticker": "MSFT", "name": "Microsoft Corporation", "emoji": "💻",
        "asset_class": "Stock", "sector": "Enterprise Software & Cloud AI", "geo": "USA", "tier": "Core Holding",
        "is_dividend_paying": True, "dividend_policy": "Consistent, steadily growing quarterly dividend (~0.8% yield)", "annual_yield_pct": 0.8, "frequency": "Quarterly (Feb/May/Aug/Nov)",
        "domain": "microsoft.com", "color": (0, 164, 239),
        "desc": "Enterprise software titan, Azure hyperscale cloud, and exclusive foundational partnership with OpenAI.",
        "thesis": "AAA-rated financial fortress combining dominant hyperscale cloud leadership (Azure), enterprise productivity monopoly (Office 365), and pervasive Copilot and OpenAI integration.",
        "upside_catalysts": [
            "Accelerating Azure revenue growth driven by AI services and OpenAI models",
            "Large-scale monetization of Microsoft 365 Copilot seats across hundreds of millions of enterprise users",
            "Exceptional operating margins supporting ongoing dividend increases and share buybacks"
        ],
        "downside_risks": [
            "Elevated infrastructure capex (data center build-out) temporarily compressing free cash flow",
            "Intense cloud competition from AWS and Google Cloud",
            "Global antitrust scrutiny around strategic partnerships and acquisitions"
        ],
        "related_tickers": ["$GOOG", "$AMZN", "$AAPL"], "primary_tags": ["$MSFT"]
    },
    "AMZN": {
        "ticker": "AMZN", "yahoo_ticker": "AMZN", "name": "Amazon.com Inc", "emoji": "📦",
        "asset_class": "Stock", "sector": "Global E-Commerce & AWS Cloud", "geo": "USA", "tier": "Core Holding",
        "is_dividend_paying": False, "dividend_policy": "No dividend paid; fully self-funded with massive reinvestment in logistics, AWS, and AI", "annual_yield_pct": 0.0, "frequency": "None",
        "domain": "amazon.com", "color": (255, 153, 0),
        "desc": "Global e-commerce monopoly, cloud computing infrastructure leader (AWS), and high-margin digital advertising.",
        "thesis": "Three-pillar ecosystem with formidable moats: the world's #1 cloud infrastructure platform (AWS), an unmatched e-commerce logistics network, and a high-margin digital advertising business.",
        "upside_catalysts": [
            "Re-accelerating AWS growth supported by custom Trainium/Inferentia silicon and Bedrock AI",
            "Steady operating margin expansion driven by robotic automation across the fulfillment network",
            "Double-digit advertising growth and Prime Video monetization"
        ],
        "downside_risks": [
            "Consumer sensitivity to inflation and softer discretionary retail spending",
            "Aggressive competition from low-cost cross-border retailers (Temu, Shein)",
            "FTC and antitrust regulatory pressure on the marketplace ecosystem"
        ],
        "related_tickers": ["$WMT", "$MSFT", "$GOOG"], "primary_tags": ["$AMZN"]
    },
    "GOOG": {
        "ticker": "GOOG", "yahoo_ticker": "GOOGL", "name": "Alphabet Inc", "emoji": "🔍",
        "asset_class": "Stock", "sector": "Search, Cloud & Artificial Intelligence", "geo": "USA", "tier": "Core Holding",
        "is_dividend_paying": True, "dividend_policy": "Quarterly dividend (~0.5% yield) paired with massive share repurchase programs", "annual_yield_pct": 0.5, "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "domain": "google.com", "color": (66, 133, 244),
        "desc": "Unrivaled global search monopoly, YouTube streaming ecosystem, Android OS, and Gemini multimodal AI.",
        "thesis": "Unrivaled global web search franchise, video streaming leadership via YouTube, rapidly expanding Google Cloud profitability, and proprietary Gemini multimodal models backed by custom TPU silicon.",
        "upside_catalysts": [
            "Margin expansion and accelerating enterprise contract wins on Google Cloud",
            "Effective integration of AI Overviews into search results without cannibalizing ad revenue",
            "Subscription growth across YouTube Premium, YouTube TV, and Google One"
        ],
        "downside_risks": [
            "Antitrust litigation in the US and Europe targeting search dominance and ad-tech",
            "Shifts in user search habits toward conversational AI engines",
            "Cyclical volatility in global digital advertising spend"
        ],
        "related_tickers": ["$MSFT", "$AMZN", "$META"], "primary_tags": ["$GOOG", "$GOOGL"]
    },
    "PLTR": {
        "ticker": "PLTR", "yahoo_ticker": "PLTR", "name": "Palantir Technologies Inc", "emoji": "🛡️",
        "asset_class": "Stock", "sector": "Enterprise AI & Government Defense", "geo": "USA", "tier": "High Growth",
        "is_dividend_paying": False, "dividend_policy": "No dividend paid; full free cash flow reinvestment into commercial expansion and platform R&D", "annual_yield_pct": 0.0, "frequency": "None",
        "domain": "palantir.com", "color": (0, 220, 255),
        "desc": "Mission-critical AIP data intelligence platforms deployed across US defense, intelligence, and major global enterprises.",
        "thesis": "Near-monopoly in operational software platforms for US defense and national security (Gotham), paired with surging commercial adoption of the Artificial Intelligence Platform (AIP).",
        "upside_catalysts": [
            "Record commercial AIP adoption via intensive bootcamps driving compressed sales cycles",
            "Expanding US and NATO defense budgets for autonomous decision systems and data fusion",
            "Rule of 40+ operating margins and expanding free cash flow generation"
        ],
        "downside_risks": [
            "Historically elevated valuation multiples exposing the stock to sharp post-earnings volatility",
            "Complex federal government contract approval cycles vulnerable to bureaucratic delays",
            "Slowing enterprise software budgets during uncertain macro conditions"
        ],
        "related_tickers": ["$SNOW", "$AI", "$MSFT"], "primary_tags": ["$PLTR"]
    },
    "AVGO": {
        "ticker": "AVGO", "yahoo_ticker": "AVGO", "name": "Broadcom Inc", "emoji": "🔌",
        "asset_class": "Stock", "sector": "Custom Semiconductors & AI Networking", "geo": "USA", "tier": "Core Growth",
        "is_dividend_paying": True, "dividend_policy": "Dividend growth leader targeting 50% of prior-year Free Cash Flow (~1.4% yield)", "annual_yield_pct": 1.4, "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "domain": "broadcom.com", "color": (204, 0, 0),
        "desc": "Custom ASIC AI accelerator chips, high-speed data center networking silicon, and VMware enterprise software.",
        "thesis": "Global leader in AI data center networking (Tomahawk/Jericho switches, PCIe) and custom AI silicon (XPU/ASIC) for hyperscalers like Google and Meta, backed by recurring VMware software cash flows.",
        "upside_catalysts": [
            "Surging demand for 800G and 1.6T Ethernet switches powering massive AI compute clusters",
            "Expanding custom AI chip programs co-designed with leading cloud providers",
            "Rapid monetization of VMware Cloud Foundation subscription licensing"
        ],
        "downside_risks": [
            "Revenue concentration among a handful of large hyperscaler customers",
            "Integration and restructuring costs following the VMware acquisition",
            "Cyclicality in legacy semiconductor segments (wireless, broadband, storage)"
        ],
        "related_tickers": ["$NVDA", "$QCOM", "$TXN"], "primary_tags": ["$AVGO"]
    },
    "TSM": {
        "ticker": "TSM", "yahoo_ticker": "TSM", "name": "Taiwan Semiconductor Manufacturing Co", "emoji": "🏭",
        "asset_class": "Stock", "sector": "Advanced Semiconductor Foundry", "geo": "Asia", "tier": "Core Holding",
        "is_dividend_paying": True, "dividend_policy": "Quarterly dividend with ~1.3% yield and conservative, sustainable payout", "annual_yield_pct": 1.3, "frequency": "Quarterly (Jan/Apr/Jul/Oct)",
        "domain": "tsmc.com", "color": (220, 50, 50),
        "desc": "The world's most advanced semiconductor foundry, sole manufacturing partner for Apple, NVIDIA, and AMD.",
        "thesis": "Global monopoly in leading-edge chip fabrication (>90% share of 3nm and 2nm capacity), serving as the indispensable manufacturing partner for Apple, NVIDIA, AMD, and Qualcomm.",
        "upside_catalysts": [
            "Near-100% capacity utilization across N3/N2 leading-edge nodes fueled by AI demand",
            "Strong pricing power supporting gross margin expansion above 53%",
            "Geographic diversification via new fabs in Arizona, Japan (Kumamoto), and Germany"
        ],
        "downside_risks": [
            "Geopolitical risk tied to cross-strait tensions around Taiwan",
            "Very high capital expenditure required to sustain EUV lithography leadership",
            "Potential bottlenecks in advanced CoWoS packaging capacity"
        ],
        "related_tickers": ["$NVDA", "$AVGO", "$INTC"], "primary_tags": ["$TSM"]
    },
    "MRVL": {
        "ticker": "MRVL", "yahoo_ticker": "MRVL", "name": "Marvell Technology Inc", "emoji": "📊",
        "asset_class": "Stock", "sector": "Custom Semiconductors & Data Center Optics", "geo": "USA", "tier": "Growth",
        "is_dividend_paying": True, "dividend_policy": "Steady quarterly dividend (~0.3% yield)", "annual_yield_pct": 0.3, "frequency": "Quarterly (Jan/Apr/Jul/Oct)",
        "domain": "marvell.com", "color": (0, 90, 180),
        "desc": "Custom AI processors for cloud hyperscalers and electro-optics interconnects enabling high-bandwidth clusters.",
        "thesis": "Key enabler in ultra-high-speed electro-optical interconnects (PAM4 DSPs, optical TIAs) and custom silicon accelerating rack-to-rack data movement inside AI data centers.",
        "upside_catalysts": [
            "Data center migration toward 800G and 1.6T optical interconnects",
            "Production ramp of custom ASIC chips for major cloud hyperscalers",
            "Cyclical recovery across enterprise networking and 5G carrier infrastructure"
        ],
        "downside_risks": [
            "Quarterly demand volatility among concentrated hyperscaler customers",
            "Technological competition from Broadcom and in-house customer silicon",
            "Long qualification and testing cycles for next-generation optical DSPs"
        ],
        "related_tickers": ["$NVDA", "$AVGO", "$AMD"], "primary_tags": ["$MRVL"]
    },
    "BESI.NV": {
        "ticker": "BESI.NV", "yahoo_ticker": "BESI.AS", "name": "BE Semiconductor Industries N.V.", "emoji": "🔬",
        "asset_class": "Stock", "sector": "Advanced Semiconductor Packaging & Hybrid Bonding", "geo": "Europe", "tier": "AI Hardware Leader",
        "is_dividend_paying": True, "dividend_policy": "Annual dividend distribution (May) with a high target payout ratio (60-100% of net income)", "annual_yield_pct": 0.9, "frequency": "Annual (May)",
        "domain": "besi.com", "color": (0, 114, 206),
        "desc": "Leading Dutch semiconductor assembly equipment manufacturer, dominating sub-micron hybrid bonding critical for next-gen HBM4 and advanced AI chip packaging.",
        "thesis": "Undisputed global pioneer in hybrid bonding equipment (direct copper-to-copper bonding without microbumps), an indispensable technology for overcoming the AI memory wall via HBM4 and 3D chip packaging.",
        "upside_catalysts": [
            "Broad hybrid bonding adoption across TSMC, Intel, and HBM4 memory makers (SK hynix, Micron, Samsung)",
            "Exponential growth in HBM memory content per AI GPU and inference accelerator",
            "Multi-year orders and capacity commitments from global semiconductor supply chain leaders"
        ],
        "downside_risks": [
            "Cyclicality of semiconductor capital equipment spending",
            "Potential delays in mass commercial adoption of hybrid bonding versus traditional microbumps",
            "Historically volatile valuation multiples tied to equipment delivery cycles"
        ],
        "related_tickers": ["$ASML.AS", "$AMAT", "$LRCX", "$TSM", "$NVDA"], "primary_tags": ["$BESI.NV"]
    },

    # ── Healthcare & GLP-1 Megatrend ──────────────────────────────────────────
    "LLY": {
        "ticker": "LLY", "yahoo_ticker": "LLY", "name": "Eli Lilly and Co", "emoji": "💊",
        "asset_class": "Stock", "sector": "Pharmaceuticals & GLP-1 Therapies", "geo": "USA", "tier": "Core Growth",
        "is_dividend_paying": True, "dividend_policy": "Quarterly dividend backed by decades of continuous growth (~0.6% yield)", "annual_yield_pct": 0.6, "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "domain": "lilly.com", "color": (230, 40, 40),
        "desc": "Global pioneer in revolutionary GLP-1/GIP treatments (Mounjaro, Zepbound) for diabetes, obesity, and oncology.",
        "thesis": "Global leader in the secular megatrend of diabetes, obesity, and cardiovascular therapies (Mounjaro, Zepbound, tirzepatide) backed by an expanding blockbuster clinical pipeline.",
        "upside_catalysts": [
            "Massive global manufacturing expansion to meet unprecedented GLP-1 demand",
            "Indication expansion across sleep apnea, heart failure, and MASH",
            "Development of next-generation oral obesity therapies (orforglipron)"
        ],
        "downside_risks": [
            "Insurance reimbursement pressure and government drug pricing negotiations",
            "Near-term manufacturing capacity constraints across production sites",
            "Direct competition and new entrants in the metabolic therapeutics market"
        ],
        "related_tickers": ["$ABBV", "$AZN.L", "$PFE"], "primary_tags": ["$LLY"]
    },
    "ABBV": {
        "ticker": "ABBV", "yahoo_ticker": "ABBV", "name": "AbbVie Inc", "emoji": "💉",
        "asset_class": "Stock", "sector": "Biopharma & Immunology", "geo": "USA", "tier": "Dividend Aristocrat",
        "is_dividend_paying": True, "dividend_policy": "Dividend King with 50+ consecutive years of annual increases (~3.7% yield)", "annual_yield_pct": 3.7, "frequency": "Quarterly (Feb/May/Aug/Nov)",
        "domain": "abbvie.com", "color": (0, 100, 200),
        "desc": "High-yield dividend champion with next-gen blockbuster immunology drugs (Skyrizi, Rinvoq) and robust oncology pipeline.",
        "thesis": "Successful post-Humira transition powered by next-generation immunology blockbusters Skyrizi and Rinvoq, complemented by aesthetics (Botox) and a rock-solid Dividend King payout.",
        "upside_catalysts": [
            "Combined Skyrizi and Rinvoq sales surpassing peak historical Humira revenue",
            "Expansion of oncology and neuroscience pipelines (ImmunoGen and Cerevel acquisitions)",
            "Uninterrupted dividend growth backed by robust operating cash flow"
        ],
        "downside_risks": [
            "Continued Humira market share erosion from biosimilar competitors",
            "Integration execution risk across acquired biotech pipelines",
            "Future patent expirations on legacy oncology treatments (Imbruvica)"
        ],
        "related_tickers": ["$LLY", "$AZN.L", "$JNJ"], "primary_tags": ["$ABBV"]
    },
    "ABT.US": {
        "ticker": "ABT.US", "yahoo_ticker": "ABT", "name": "Abbott Laboratories", "emoji": "🏥",
        "asset_class": "Stock", "sector": "Medical Devices & Diagnostics", "geo": "USA", "tier": "Core Defensive",
        "is_dividend_paying": True, "dividend_policy": "Dividend King with 52+ consecutive years of dividend growth (~2.1% yield)", "annual_yield_pct": 2.1, "frequency": "Quarterly (Feb/May/Aug/Nov)",
        "domain": "abbott.com", "color": (0, 150, 220),
        "desc": "Essential medical technologies leader (FreeStyle Libre continuous glucose monitoring) and adult clinical nutrition.",
        "thesis": "Ultra-diversified, defensive healthcare model spanning cardiovascular devices, diagnostics, clinical nutrition, and branded generics, anchored by the FreeStyle Libre continuous glucose monitor.",
        "upside_catalysts": [
            "Global adoption of FreeStyle Libre among both diabetic and metabolic wellness users",
            "Double-digit growth in structural heart devices (TriClip, MitraClip)",
            "Strong balance sheet supporting steady increases in shareholder returns"
        ],
        "downside_risks": [
            "Ongoing litigation tied to specialized infant nutrition formulas",
            "Normalization of diagnostic testing volumes post-pandemic",
            "Reimbursement rate reforms for medical devices across international markets"
        ],
        "related_tickers": ["$MDT", "$BSX", "$SYK"], "primary_tags": ["$ABT.US"]
    },
    "HUM": {
        "ticker": "HUM", "yahoo_ticker": "HUM", "name": "Humana Inc", "emoji": "🏥",
        "asset_class": "Stock", "sector": "Senior Health Insurance & Medicare", "geo": "USA", "tier": "Value / Healthcare",
        "is_dividend_paying": True, "dividend_policy": "Quarterly dividend (~0.9% yield) with primary focus on margin recovery", "annual_yield_pct": 0.9, "frequency": "Quarterly (Jan/Apr/Jul/Oct)",
        "domain": "humana.com", "color": (120, 190, 32),
        "desc": "Leading US healthcare provider specialized in Medicare Advantage programs for the aging baby-boomer demographic.",
        "thesis": "Leading US Medicare Advantage insurer positioned for secular demographic tailwinds (10,000+ retirees per day) and integrated care delivery through CenterWell primary clinics.",
        "upside_catalysts": [
            "Premium repricing and gradual improvement in the Medical Loss Ratio (MLR)",
            "Recovery in federal CMS Star Ratings across core plans",
            "Expansion of higher-margin CenterWell senior primary care clinics"
        ],
        "downside_risks": [
            "Higher inpatient utilization and surgical procedure frequency among senior members",
            "Regulatory changes or cuts to federal Medicare reimbursement rates",
            "Inflationary pressures on healthcare service delivery costs"
        ],
        "related_tickers": ["$UNH", "$CVS", "$CI"], "primary_tags": ["$HUM"]
    },
    "AZN.L": {
        "ticker": "AZN.L", "yahoo_ticker": "AZN.L", "name": "AstraZeneca PLC", "emoji": "🧬",
        "asset_class": "Stock", "sector": "Oncology & Biotechnology", "geo": "Europe", "tier": "Core Growth",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend distribution with solid yield (~2.8%)", "annual_yield_pct": 2.8, "frequency": "Semi-Annual (February / August)",
        "domain": "astrazeneca.com", "color": (150, 0, 150),
        "desc": "Anglo-Swedish global pharma powerhouse with industry-leading targeted oncology and cardiovascular therapies.",
        "thesis": "Second-largest European pharma major with one of the most transformative oncology pipelines globally (Tagrisso, Imfinzi, Enhertu), rare-disease leadership (Alexion), and an $80B 2030 revenue target.",
        "upside_catalysts": [
            "Planned launch of 20 new medicines by 2030 across oncology and cardiometabolic care",
            "Revenue leadership among Western pharma majors in China and emerging markets",
            "Strong patent exclusivity protecting high-margin rare disease franchises"
        ],
        "downside_risks": [
            "Inherent clinical failure risk in late-stage Phase 3 registrational trials",
            "US drug pricing negotiation pressures under the Inflation Reduction Act",
            "Regulatory and investigative uncertainty in the Chinese pharma market"
        ],
        "related_tickers": ["$LLY", "$ABBV", "$PFE"], "primary_tags": ["$AZN.L", "$AZN"]
    },

    # ── Energy, Utilities, Commodities & Nuclear ──────────────────────────────
    "CCJ": {
        "ticker": "CCJ", "yahoo_ticker": "CCJ", "name": "Cameco Corp.", "emoji": "⚡",
        "asset_class": "Stock", "sector": "Uranium & Clean Nuclear Energy", "geo": "USA / Canada", "tier": "Nuclear Megatrend",
        "is_dividend_paying": True, "dividend_policy": "Modest annual dividend (~0.2% yield); focused on multi-year utility contracting and the nuclear renaissance", "annual_yield_pct": 0.2, "frequency": "Annual",
        "domain": "cameco.com", "color": (255, 180, 0),
        "desc": "The Western world's largest uranium miner, strategically powering zero-carbon nuclear renaissance and AI data centers.",
        "thesis": "Largest Western uranium producer (Tier-1 low-cost mines in Canada) and Westinghouse co-owner: a core pillar supplying 24/7 carbon-free baseload power for AI data centers and net-zero grids.",
        "upside_catalysts": [
            "Structural global uranium supply deficit driving higher spot and long-term contract prices",
            "Direct nuclear power agreements with tech hyperscalers (Microsoft, Amazon, Google) for AI clusters",
            "Expanding cash flows from the Westinghouse nuclear services and engineering division"
        ],
        "downside_risks": [
            "Spot price volatility across global energy and commodity markets",
            "Operational risks or ramp delays at underground mines (McArthur River, Cigar Lake)",
            "Shifting political sentiment or regulatory hurdles toward nuclear energy"
        ],
        "related_tickers": ["$URA", "$LEU", "$NXE"], "primary_tags": ["$CCJ"]
    },
    "ENEL.MI": {
        "ticker": "ENEL.MI", "yahoo_ticker": "ENEL.MI", "name": "Enel S.p.A.", "emoji": "🔋",
        "asset_class": "Stock", "sector": "Utilities & Smart Power Grids", "geo": "Europe", "tier": "High Dividend",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend distribution with generous yield (~6.2%) and steadily growing payout policy", "annual_yield_pct": 6.2, "frequency": "Semi-Annual (January / July)",
        "domain": "enel.com", "color": (0, 200, 80),
        "desc": "European smart grid and clean energy distribution leader with a dependable and generous dividend yield.",
        "thesis": "Natural monopoly across power grids in Europe and Latin America with inflation-protected regulated revenues, 60+ GW of renewable capacity, and a high dividend backed by balance sheet deleveraging.",
        "upside_catalysts": [
            "Stable, regulated tariff revenues from electrification and smart grid modernization",
            "Execution of asset disposals lowering net debt and freeing cash for shareholders",
            "Operational efficiency driving higher return on invested capital in renewables"
        ],
        "downside_risks": [
            "Debt refinancing sensitivity under persistently elevated interest rates",
            "Extraordinary government interventions or energy price caps in core markets",
            "Weather-driven volatility impacting hydro and wind generation output"
        ],
        "related_tickers": ["$IBE.MC", "$EDP.LS", "$RWE.DE"], "primary_tags": ["$ENEL.MI", "$ENLAY"]
    },
    "ENI.MI": {
        "ticker": "ENI.MI", "yahoo_ticker": "ENI.MI", "name": "Eni S.p.A.", "emoji": "⛽",
        "asset_class": "Stock", "sector": "Integrated Energy, Gas & Bio-Refining", "geo": "Europe", "tier": "High Dividend",
        "is_dividend_paying": True, "dividend_policy": "Quarterly dividend (4 tranches/year) among Europe's highest yields (~6.8%), complemented by share buybacks", "annual_yield_pct": 6.8, "frequency": "Quarterly (Mar/May/Sep/Nov)",
        "domain": "eni.com", "color": (255, 200, 0),
        "desc": "Integrated energy major generating resilient free cash flow, scaling bio-refining (Enilive) and renewables (Plenitude).",
        "thesis": "Integrated energy major generating resilient cash flow through fast-time-to-market exploration, a satellite model unlocking strategic assets (Plenitude, Enilive), and generous shareholder returns.",
        "upside_catalysts": [
            "Value unlocking and strategic partnerships across satellite units Enilive (bio-refining) and Plenitude",
            "New low-cost upstream discoveries coming online (Ivory Coast, Mozambique, Indonesia)",
            "Strong capital return program combining a growing dividend with sizable buybacks"
        ],
        "downside_risks": [
            "Prolonged decline in global Brent crude oil and natural gas benchmarks",
            "Geopolitical risk and operational complexity in emerging and African markets",
            "Tightening European regulatory standards on carbon emissions"
        ],
        "related_tickers": ["$SHEL", "$TTE", "$BP"], "primary_tags": ["$ENI.MI", "$E"]
    },
    "PRY.MI": {
        "ticker": "PRY.MI", "yahoo_ticker": "PRY.MI", "name": "Prysmian S.p.A.", "emoji": "🔌",
        "asset_class": "Stock", "sector": "Cables & Power Grid Infrastructure", "geo": "Europe", "tier": "Industrial Leader",
        "is_dividend_paying": True, "dividend_policy": "Annual dividend with modest yield (~1.5%) and primary focus on industrial reinvestment", "annual_yield_pct": 1.5, "frequency": "Annual (May)",
        "domain": "prysmiangroup.com", "color": (0, 70, 160),
        "desc": "Worldwide number one in subsea and underground power cables critical for global electrification and offshore wind.",
        "thesis": "Global #1 in energy cable systems, subsea HVDC interconnectors for offshore wind, and fiber cabling for AI data centers, backed by a record backlog exceeding €18 billion.",
        "upside_catalysts": [
            "Protected, multi-year backlog in high-voltage direct current (HVDC) subsea links",
            "Strategic Encore Wire integration strengthening North American market leadership",
            "Expansion of its proprietary high-tech cable-laying vessel fleet"
        ],
        "downside_risks": [
            "Price volatility in industrial raw materials (copper and aluminum)",
            "Execution complexity and weather risk on deep-sea cable installations",
            "Permitting delays affecting large-scale grid infrastructure projects"
        ],
        "related_tickers": ["$NEX.PA", "$NKT.CO", "$ENEL.MI"], "primary_tags": ["$PRY.MI", "$PRY"]
    },
    "GLEN.L": {
        "ticker": "GLEN.L", "yahoo_ticker": "GLEN.L", "name": "Glencore PLC", "emoji": "⛏️",
        "asset_class": "Stock", "sector": "Transition Metals (Copper) & Commodity Trading", "geo": "Europe", "tier": "Commodities",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend distribution with high yield (~4.8%) plus cyclical capital returns", "annual_yield_pct": 4.8, "frequency": "Semi-Annual (May / September)",
        "domain": "glencore.com", "color": (100, 100, 100),
        "desc": "Global mining and marketing leader in copper, cobalt, and nickel essential for electric vehicles and power grids.",
        "thesis": "Strategic exposure to critical electrification and AI metals (copper, cobalt, nickel), reinforced by a global marketing and trading franchise generating billions across volatile cycles.",
        "upside_catalysts": [
            "Secular global physical copper deficit supporting structurally higher metal prices",
            "Resilient counter-cyclical earnings from global commodity trading and arbitrage",
            "Integration of Teck Resources steelmaking coal assets delivering strong cash flow"
        ],
        "downside_risks": [
            "Prolonged slowdown in Chinese manufacturing and construction activity",
            "Geopolitical and mining risks across African and South American jurisdictions",
            "Volatility in extraction and energy input costs"
        ],
        "related_tickers": ["$RIO.L", "$BHP.L", "$AAL.L"], "primary_tags": ["$GLEN.L"]
    },
    "TRIG.L": {
        "ticker": "TRIG.L", "yahoo_ticker": "TRIG.L", "name": "The Renewables Infrastructure Group Ltd", "emoji": "🌬️",
        "asset_class": "Stock", "sector": "UK/EU Wind & Solar Infrastructure", "geo": "Europe", "tier": "High Yield Green",
        "is_dividend_paying": True, "dividend_policy": "Quarterly dividend with very high yield (~7.4%) supported by inflation-linked PPA contracts", "annual_yield_pct": 7.4, "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "domain": "trig-ltd.com", "color": (0, 180, 160),
        "desc": "UK clean energy infrastructure investment trust holding an operational portfolio of European wind and solar assets.",
        "thesis": "London-listed infrastructure trust owning 85+ operational clean energy assets (onshore/offshore wind, solar parks, batteries) across the UK and Europe with inflation-linked revenues and a dependable quarterly dividend.",
        "upside_catalysts": [
            "Real dividend yield protected against inflation via subsidies and fixed-price CfD/PPA contracts",
            "Battery storage expansion monetizing intraday power price spikes",
            "Potential NAV re-rating as sovereign interest rate curves normalize"
        ],
        "downside_risks": [
            "NAV sensitivity to moves in sovereign bond yields (Gilts/Bunds)",
            "Lower wholesale electricity prices affecting merchant (uncontracted) exposure",
            "Seasonal weather variability and wind speeds below historical averages"
        ],
        "related_tickers": ["$UKW.L", "$FSFL.L", "$ENEL.MI"], "primary_tags": ["$TRIG.L"]
    },

    # ── Consumer, Retail & Luxury ─────────────────────────────────────────────
    "WMT": {
        "ticker": "WMT", "yahoo_ticker": "WMT", "name": "Walmart Inc.", "emoji": "🛒",
        "asset_class": "Stock", "sector": "Global Retail & Omnichannel Logistics", "geo": "USA", "tier": "Core Defensive",
        "is_dividend_paying": True, "dividend_policy": "Dividend Aristocrat with 50+ consecutive years of dividend increases (~1.3% yield)", "annual_yield_pct": 1.3, "frequency": "Quarterly (Mar/May/Aug/Dec)",
        "domain": "walmart.com", "color": (0, 113, 206),
        "desc": "World's largest retailer by revenue, accelerating automated fulfillment, e-commerce scale, and retail media network.",
        "thesis": "World's largest retailer by revenue, transformed into a tech-driven omnichannel giant with automated fulfillment, rapidly scaling e-commerce, and high-margin retail media (Walmart Connect).",
        "upside_catalysts": [
            "Market share gains among higher-income households drawn to value and digital convenience",
            "High-margin expansion of retail media advertising and third-party marketplace services",
            "Supply chain automation structurally lowering unit fulfillment costs"
        ],
        "downside_risks": [
            "Margin pressure from wage inflation or elevated freight costs",
            "Intense competition from Amazon in e-commerce and rapid delivery",
            "Sensitivity to trade tariffs on imported merchandise"
        ],
        "related_tickers": ["$AMZN", "$COST", "$TGT"], "primary_tags": ["$WMT"]
    },
    "VOW3.DE": {
        "ticker": "VOW3.DE", "yahoo_ticker": "VOW3.DE", "name": "Volkswagen AG", "emoji": "🚗",
        "asset_class": "Stock", "sector": "Automotive Conglomerate & EV Platforms", "geo": "Europe", "tier": "Deep Value",
        "is_dividend_paying": True, "dividend_policy": "Annual dividend distribution with very high yield (~7.5%)", "annual_yield_pct": 7.5, "frequency": "Annual (May/June)",
        "domain": "volkswagen.com", "color": (0, 70, 150),
        "desc": "Global automotive conglomerate (Porsche, Audi, VW) with massive industrial manufacturing scale in transition.",
        "thesis": "Global industrial powerhouse (Porsche, Audi, Lamborghini, Volkswagen brands) trading at deep-value multiples, supported by substantial net industrial cash and a generous dividend yield.",
        "upside_catalysts": [
            "Restructuring and fixed-cost reduction plan boosting European competitiveness",
            "EV platform synergies and strategic software partnerships (Rivian, Xpeng)",
            "Generous annual cash dividend payout to ordinary and preferred shareholders"
        ],
        "downside_risks": [
            "Fierce EV price competition from Chinese automakers in China and Europe",
            "High transition costs, software development expenses, and German labor constraints",
            "Strict European Union fleet emissions regulations"
        ],
        "related_tickers": ["$MBG.DE", "$BMW.DE", "$P911.DE"], "primary_tags": ["$VOW3.DE"]
    },
    "ULVR.L": {
        "ticker": "ULVR.L", "yahoo_ticker": "ULVR.L", "name": "Unilever PLC", "emoji": "🧼",
        "asset_class": "Stock", "sector": "Consumer Staples", "geo": "Europe", "tier": "Core Defensive",
        "is_dividend_paying": True, "dividend_policy": "Steady quarterly dividend with defensive yield (~3.6%)", "annual_yield_pct": 3.6, "frequency": "Quarterly (Mar/Jun/Sep/Dec)",
        "domain": "unilever.com", "color": (0, 90, 180),
        "desc": "Portfolio of 400+ household consumer staple brands used daily by over 3.4 billion people worldwide.",
        "thesis": "Defensive consumer staples powerhouse with 400+ iconic brands (Dove, Knorr, Rexona, Hellmann's), durable pricing power, ~60% emerging market revenue exposure, and decades of uninterrupted dividends.",
        "upside_catalysts": [
            "Growth Action Plan focusing capital on the top 30 high-margin Power Brands",
            "Gross margin expansion supported by easing input commodity costs",
            "Demographic and middle-class consumption growth across Asia and Latin America"
        ],
        "downside_risks": [
            "Competitive pressure from private-label discount brands during inflationary cycles",
            "Foreign exchange volatility between emerging market currencies and GBP/EUR",
            "Restructuring and separation costs for the Ice Cream division"
        ],
        "related_tickers": ["$PG", "$NESN.SW", "$KO"], "primary_tags": ["$ULVR.L", "$UL"]
    },

    # ── Asia & Emerging Markets ───────────────────────────────────────────────
    "01211.HK": {
        "ticker": "01211.HK", "yahoo_ticker": "1211.HK", "name": "BYD Co Ltd", "emoji": "🔋",
        "asset_class": "Stock", "sector": "Electric Vehicles & Blade Batteries", "geo": "Asia", "tier": "Global EV Leader",
        "is_dividend_paying": True, "dividend_policy": "Annual dividend with moderate yield (~1.1%), prioritizing global expansion", "annual_yield_pct": 1.1, "frequency": "Annual (June)",
        "domain": "byd.com", "color": (30, 144, 255),
        "desc": "Worldwide leader in EV production and vertical integration, proprietary Blade Battery safety architecture.",
        "thesis": "Global #1 in electric and plug-in hybrid vehicle (NEV) volumes, supported by full vertical integration (proprietary Blade batteries, semiconductors, motors) and rapid international expansion.",
        "upside_catalysts": [
            "Growing exports and local manufacturing plants across Europe (Hungary), Southeast Asia, and Brazil",
            "Launch of higher-margin premium brands (Yangwang, Denza, Fangchengbao)",
            "Technological leadership in high-safety, high-density LFP battery chemistry"
        ],
        "downside_risks": [
            "Tariffs and trade barriers imposed by the EU and US on Chinese-built vehicles",
            "Intense price competition in the domestic Chinese auto market",
            "Fluctuations in battery raw material prices (lithium, cobalt)"
        ],
        "related_tickers": ["$TSLA", "$NIO", "$XPEV"], "primary_tags": ["$01211.HK", "$BYDDF"]
    },
    "1211.HK": {
        "ticker": "01211.HK", "yahoo_ticker": "1211.HK", "name": "BYD Co Ltd", "emoji": "🔋",
        "asset_class": "Stock", "sector": "Electric Vehicles & Blade Batteries", "geo": "Asia", "tier": "Global EV Leader",
        "is_dividend_paying": True, "dividend_policy": "Annual dividend with moderate yield (~1.1%), prioritizing global expansion", "annual_yield_pct": 1.1, "frequency": "Annual (June)",
        "domain": "byd.com", "color": (30, 144, 255),
        "desc": "Worldwide leader in EV production and vertical integration, proprietary Blade Battery safety architecture.",
        "thesis": "Global #1 in electric and plug-in hybrid vehicle (NEV) volumes, supported by full vertical integration (proprietary Blade batteries, semiconductors, motors) and rapid international expansion.",
        "upside_catalysts": [
            "Growing exports and local manufacturing plants across Europe (Hungary), Southeast Asia, and Brazil",
            "Launch of higher-margin premium brands (Yangwang, Denza, Fangchengbao)",
            "Technological leadership in high-safety, high-density LFP battery chemistry"
        ],
        "downside_risks": [
            "Tariffs and trade barriers imposed by the EU and US on Chinese-built vehicles",
            "Intense price competition in the domestic Chinese auto market",
            "Fluctuations in battery raw material prices (lithium, cobalt)"
        ],
        "related_tickers": ["$TSLA", "$NIO", "$XPEV"], "primary_tags": ["$01211.HK", "$BYDDF"]
    },
    "1919.HK": {
        "ticker": "1919.HK", "yahoo_ticker": "1919.HK", "name": "COSCO SHIPPING Holdings Co Ltd", "emoji": "🚢",
        "asset_class": "Stock", "sector": "Global Maritime Logistics & Port Terminals", "geo": "Asia", "tier": "Cyclical / High Yield",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual distribution (interim + final) with very high yield (~6.2%) and buybacks", "annual_yield_pct": 6.2, "frequency": "Semi-Annual (June / October)",
        "domain": "lines.coscoshipping.com", "color": (0, 80, 160),
        "desc": "Global maritime shipping conglomerate operating premier container vessel fleets and critical terminal ports.",
        "thesis": "Backbone of global maritime trade (#3 container carrier worldwide with 3.1M+ TEU capacity), proprietary port terminal network, massive net cash reserves, and generous dividend payouts.",
        "upside_catalysts": [
            "Resilient freight rates supported by longer rerouted voyages and steady global demand",
            "Cash-rich balance sheet funding generous dividends and ongoing share buybacks",
            "Fleet modernization with dual-fuel green methanol and LNG vessels"
        ],
        "downside_risks": [
            "Cyclical volatility in global container spot freight rates",
            "Rising global fleet supply as newbuild vessels exit shipyards",
            "Geopolitical tensions along maritime trade routes and tariff disputes"
        ],
        "related_tickers": ["$ZIM", "$MATX", "$1138.HK"], "primary_tags": ["$1919.HK", "$CICOY"]
    },
    "2318.HK": {
        "ticker": "2318.HK", "yahoo_ticker": "2318.HK", "name": "Ping An Insurance Group", "emoji": "🏦",
        "asset_class": "Stock", "sector": "Insurance, Digital Finance & Insurtech", "geo": "Asia", "tier": "Asia Value",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend with generous yield (~6.5%) and solid payout coverage", "annual_yield_pct": 6.5, "frequency": "Semi-Annual (June / October)",
        "domain": "pingan.com", "color": (230, 80, 0),
        "desc": "China's leading tech-driven financial services and insurance conglomerate with deep value fundamentals.",
        "thesis": "Leading Asian insurance and financial powerhouse serving 235M+ retail customers, pioneering an integrated Finance + Healthcare ecosystem while trading at deeply discounted historical multiples.",
        "upside_catalysts": [
            "New Business Value (NBV) growth driven by agent productivity and quality upgrades",
            "Integration of proprietary healthcare and telemedicine services (Ping An Good Doctor)",
            "Potential re-rating of Chinese equities alongside an attractive dividend yield"
        ],
        "downside_risks": [
            "Investment portfolio exposure to China's residential real estate cycle",
            "Domestic Chinese equity volatility impacting investment income",
            "Regulatory changes affecting life insurance and retirement products"
        ],
        "related_tickers": ["$2628.HK", "$3968.HK", "$939.HK"], "primary_tags": ["$2318.HK", "$PNGAY"]
    },
    "VOF.L": {
        "ticker": "VOF.L", "yahoo_ticker": "VOF.L", "name": "VinaCapital Vietnam Opportunity Fund", "emoji": "🌏",
        "asset_class": "Fund / Closed-End", "sector": "Vietnam Frontier Market Equities", "geo": "Asia / Frontier", "tier": "High Growth Explorer",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend (~1.5% yield) paired with share buybacks to narrow the NAV discount", "annual_yield_pct": 1.5, "frequency": "Semi-Annual (March / October)",
        "domain": "vinacapital.com", "color": (218, 37, 29),
        "desc": "Specialist fund capturing the secular industrialization and consumption boom in Vietnam's high-growth economy.",
        "thesis": "London-listed closed-end fund capturing Vietnam's secular rise as a premier China+1 global manufacturing hub and expanding middle-class consumer economy.",
        "upside_catalysts": [
            "Strong foreign direct investment (FDI) inflows from global tech manufacturers into Vietnam",
            "Sustained 6%–7% annual real GDP growth backed by a young workforce",
            "Potential market reclassification from Frontier to Emerging Market status"
        ],
        "downside_risks": [
            "Frontier market volatility and lower liquidity across local exchanges",
            "Vietnamese Dong exchange rate fluctuations versus Western currencies",
            "Domestic regulatory shifts affecting banking or real estate sectors"
        ],
        "related_tickers": ["$VNM", "$VEIL.L", "$VOF.L"], "primary_tags": ["$VOF.L"]
    },
    "INDO.PA": {
        "ticker": "INDO.PA", "yahoo_ticker": "INDO.PA", "name": "Amundi MSCI Indonesia UCITS ETF Acc", "emoji": "🌴",
        "asset_class": "ETF", "sector": "Emerging Markets Indonesia Equities ETF", "geo": "Asia / Emerging", "tier": "Emerging Market",
        "is_dividend_paying": False, "dividend_policy": "Accumulating (Acc) — no dividend paid; all income is automatically reinvested into NAV", "annual_yield_pct": 0.0, "frequency": "None (Accumulating)",
        "domain": "amundi.com", "color": (255, 0, 0),
        "desc": "Targeted exposure to Indonesia's booming economy, backed by vast nickel reserves and demographic expansion.",
        "thesis": "Targeted exposure to Southeast Asia's demographic engine and Indonesia's critical role as the world's largest holder of nickel reserves powering the EV battery supply chain.",
        "upside_catalysts": [
            "Dominant position in processed nickel supply attracting foreign industrial investment",
            "Sustained real GDP expansion and macroeconomic stability",
            "Rising financial inclusion and domestic consumption across 275M+ citizens"
        ],
        "downside_risks": [
            "Volatility in global industrial metals and nickel benchmark prices",
            "Indonesian Rupiah exchange rate risk relative to the euro",
            "Policy shifts affecting raw mineral export rules by the Indonesian government"
        ],
        "related_tickers": ["$EIDO", "$INDO.PA", "$IEMG"], "primary_tags": ["$INDO.PA"]
    },

    # ── Strategic ETFs, Metals & Cash Reserves ────────────────────────────────
    "PPFB.DE": {
        "ticker": "PPFB.DE", "yahoo_ticker": "PPFB.DE", "name": "iShares Physical Gold ETC", "emoji": "🥇",
        "asset_class": "Commodities", "sector": "Physical Gold Safe Haven ETC", "geo": "Global", "tier": "Safe Haven Hedge",
        "is_dividend_paying": False, "dividend_policy": "No dividend (physical metal ETC); 100% backed by allocated gold bars held in London vaults", "annual_yield_pct": 0.0, "frequency": "None",
        "domain": "ishares.com", "color": (255, 215, 0),
        "desc": "Direct structural hedge against currency debasement and geopolitical turmoil, 100% physically backed in London vaults.",
        "thesis": "Structural defensive hedge against currency debasement, persistent inflation, and geopolitical shocks, 100% backed by allocated physical gold bars stored in London vaults.",
        "upside_catalysts": [
            "Record physical gold purchases by global central banks diversifying reserves",
            "Falling real global interest rates reducing the opportunity cost of holding bullion",
            "Safe-haven capital inflows during geopolitical or banking stress"
        ],
        "downside_risks": [
            "Sharp spikes in risk-free real government bond yields",
            "Sustained strengthening of the US dollar",
            "Profit-taking pullbacks following historic gold rallies"
        ],
        "related_tickers": ["$GLD", "$IAU", "$SLV"], "primary_tags": ["$PPFB.DE"]
    },
    "SX7PEX.DE": {
        "ticker": "SX7PEX.DE", "yahoo_ticker": "EXV1.DE", "name": "iShares STOXX Europe 600 Banks UCITS ETF", "emoji": "🏛️",
        "asset_class": "ETF", "sector": "High-Yield European Banks ETF", "geo": "Europe", "tier": "Value & High Yield",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend distribution (~7.2% yield) passed through from leading European banks", "annual_yield_pct": 7.2, "frequency": "Semi-Annual (June / December)",
        "domain": "ishares.com", "color": (70, 130, 240),
        "desc": "Basket of top European financial institutions benefiting from sustained net interest margins and share buybacks.",
        "thesis": "Basket of Europe's largest banks (BNP Paribas, Santander, Intesa Sanpaolo, BBVA, ING) featuring fortress balance sheets, record CET1 capital ratios (>15.5%), supportive rates, and rich dividends.",
        "upside_catalysts": [
            "Resilient net interest margins (NIM) under a normalized interest rate regime",
            "Strong shareholder returns combining generous semi-annual dividends with buybacks",
            "Low non-performing loan (NPL) ratios under strict ECB capital oversight"
        ],
        "downside_risks": [
            "Eurozone recessionary shocks driving higher credit loss provisions",
            "Faster-than-expected ECB interest rate cuts compressing margins",
            "Extraordinary windfall bank taxes introduced by European governments"
        ],
        "related_tickers": ["$BAC", "$JPM", "$HSBA.L"], "primary_tags": ["$SX7PEX.DE", "$EXV1.DE"]
    },
    "IEUR": {
        "ticker": "IEUR", "yahoo_ticker": "IEUR", "name": "iShares Core MSCI Europe ETF", "emoji": "🌍",
        "asset_class": "ETF", "sector": "Broad European Equities ETF", "geo": "Europe", "tier": "Core Diversifier",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend distribution with diversified yield (~2.5%)", "annual_yield_pct": 2.5, "frequency": "Semi-Annual (June / December)",
        "domain": "ishares.com", "color": (0, 51, 153),
        "desc": "Low-cost broad market exposure to 400+ leading multinational corporations across developed Europe.",
        "thesis": "Low-cost, broadly diversified exposure to leading European multinationals across every sector, trading at historically discounted multiples relative to Wall Street.",
        "upside_catalysts": [
            "Discounted European equity valuations versus the S&P 500 encouraging value rotations",
            "Steady dividends and widespread share repurchase programs among European blue chips",
            "Global revenue expansion generated by internationally diversified European multinationals"
        ],
        "downside_risks": [
            "Sluggish Eurozone economic growth and productivity headwinds",
            "Energy cost and regulatory pressures on European industry",
            "Potential US trade tariffs weighing on European exporters"
        ],
        "related_tickers": ["$VGK", "$EZU", "$FEZ"], "primary_tags": ["$IEUR"]
    },
    "IQQL.DE": {
        "ticker": "IQQL.DE", "yahoo_ticker": "IQQL.DE", "name": "iShares Listed Private Equity UCITS ETF", "emoji": "🔥",
        "asset_class": "ETF", "sector": "Listed Private Equity & Alternative Managers ETF", "geo": "Global", "tier": "Alternative Asset",
        "is_dividend_paying": True, "dividend_policy": "Semi-annual dividend distribution with attractive yield (~3.5%)", "annual_yield_pct": 3.5, "frequency": "Semi-Annual (May / November)",
        "domain": "ishares.com", "color": (255, 69, 0),
        "desc": "Liquid access to the world's premier alternative asset managers and buyout leaders (Blackstone, KKR, Carlyle).",
        "thesis": "Liquid, transparent access to the world's premier private equity and alternative asset managers (Blackstone, KKR, Carlyle, EQT), built to compound management and performance fees over the long term.",
        "upside_catalysts": [
            "Reopening of IPO and M&A exit windows unlocking carried interest and performance fees",
            "Record growth in alternative assets under management (AUM) and global private credit",
            "Steady cash distributions funded by recurring management fee streams"
        ],
        "downside_risks": [
            "Valuation sensitivity of portfolio companies to elevated long-term interest rates",
            "Slower institutional fundraising during periods of macro uncertainty",
            "Equity market volatility affecting listed asset manager valuations"
        ],
        "related_tickers": ["$BX", "$KKR", "$PSP"], "primary_tags": ["$IQQL.DE"]
    },
    "IB01.L": {
        "ticker": "IB01.L", "yahoo_ticker": "IB01.L", "name": "iShares $ Treasury Bond 0-1yr UCITS ETF", "emoji": "💵",
        "asset_class": "Fixed Income", "sector": "Ultra-Short US Treasury Bonds ETF (Cash Yield)", "geo": "USA", "tier": "Cash Yield & Dry Powder",
        "is_dividend_paying": False, "dividend_policy": "Accumulating (Acc) — no dividend paid; interest from 0-1yr US Treasuries is automatically reinvested into NAV", "annual_yield_pct": 0.0, "frequency": "None (Accumulating)",
        "domain": "ishares.com", "color": (34, 139, 34),
        "desc": "Ultra-short US government paper yielding risk-free USD interest while preserving dry powder for market corrections.",
        "thesis": "Strategic USD cash reserve (ultra-short T-Bills) generating risk-free yield with near-zero duration, keeping dry powder ready to deploy during equity pullbacks.",
        "upside_catalysts": [
            "Short-term US Treasury yields rewarding liquid reserves with minimal volatility",
            "Immediate capital availability to buy high-conviction growth stocks on pullbacks",
            "Defensive ballast with low correlation to equity market drawdowns"
        ],
        "downside_risks": [
            "Declining money-market yields during Federal Reserve rate-cutting cycles",
            "USD exchange rate risk for investors whose base currency is non-USD"
        ],
        "related_tickers": ["$SHY", "$BIL", "$TLT"], "primary_tags": ["$IB01.L"]
    },

    # ── Fintech & Crypto Assets ───────────────────────────────────────────────
    "ETOR": {
        "ticker": "ETOR", "yahoo_ticker": "ETOR", "name": "eToro Group Ltd", "emoji": "🏛️",
        "asset_class": "Stock", "sector": "Social Investing Platform & Digital Finance", "geo": "Global", "tier": "Fintech Ecosystem",
        "is_dividend_paying": False, "dividend_policy": "No dividend paid; focused on platform growth and global scalability", "annual_yield_pct": 0.0, "frequency": "None",
        "domain": "etoro.com", "color": (19, 198, 54),
        "desc": "Pioneering global social investing and multi-asset trading platform with millions of active global users.",
        "thesis": "Pioneering global leader in social trading and copy investing with millions of active users, multi-asset diversification (equities, ETFs, crypto, commodities), and scalable revenue streams.",
        "upside_catalysts": [
            "Rising trading volumes and global adoption of Popular Investor and Copy Trading programs",
            "Expansion of digital financial services and diversified revenue (cash interest, debit cards)",
            "Nasdaq listing ($ETOR) boosting institutional visibility, strategic M&A, and global reach"
        ],
        "downside_risks": [
            "Cyclicality of retail trading volumes tied to overall market volatility",
            "Evolving global regulatory frameworks and financial compliance requirements",
            "Competition from zero-commission brokerages and retail trading platforms"
        ],
        "related_tickers": ["$HOOD", "$COIN", "$IBKR"], "primary_tags": ["$ETOR"]
    },
    "TRX": {
        "ticker": "TRX", "yahoo_ticker": "TRX-USD", "name": "TRON Network", "emoji": "🪙",
        "asset_class": "Crypto", "sector": "Blockchain Network & USDT Stablecoin Settlement", "geo": "Global", "tier": "Digital Assets",
        "is_dividend_paying": False, "dividend_policy": "No dividend; yield generated via on-chain staking and deflationary token burn", "annual_yield_pct": 0.0, "frequency": "None",
        "domain": "tron.network", "color": (255, 0, 0),
        "desc": "World's leading high-throughput blockchain network processing the highest volume of USDT stablecoin transfers.",
        "thesis": "World's primary blockchain settlement rail by volume and transaction count for USDT (Tether) stablecoins, offering ultra-low fees, high throughput, and a deflationary burn mechanism.",
        "upside_catalysts": [
            "Dominant share of everyday USDT transfers across emerging markets and e-commerce",
            "Net deflation of circulating TRX supply driven by high network activity and energy burn",
            "Growing integration with digital payment rails and DeFi applications"
        ],
        "downside_risks": [
            "Inherent volatility of cryptocurrency markets and digital asset sentiment",
            "Global regulatory scrutiny targeting stablecoin issuers and settlement networks",
            "Competition from rival Layer-1 and Layer-2 blockchains (Solana, Base, Arbitrum)"
        ],
        "related_tickers": ["$BTC", "$ETH", "$SOL"], "primary_tags": ["$TRX"]
    },
}


def get_asset_metadata(ticker: str) -> dict:
    """
    Return the verified, authoritative metadata for a given ticker from the master catalog.
    Falls back to basic structure if ticker is not explicitly cataloged.
    """
    clean = ticker.replace("$", "").strip().upper()
    if clean in PORTFOLIO_ASSETS_METADATA:
        return PORTFOLIO_ASSETS_METADATA[clean]
    
    # Check config for basic fallback
    config = load_config()
    tickers = config.get("tickers", {})
    if clean in tickers:
        yahoo_sym, name = tickers[clean]
        return {
            "ticker": clean,
            "yahoo_ticker": yahoo_sym,
            "name": name,
            "emoji": config.get("emojis", {}).get(clean, "📊"),
            "asset_class": "Stock",
            "sector": "Portfolio Holding",
            "geo": "Global",
            "tier": "Core Holding",
            "is_dividend_paying": False,
            "dividend_policy": "Information not available",
            "annual_yield_pct": 0.0,
            "frequency": "None",
            "domain": f"{clean.lower()}.com",
            "color": (0, 200, 255),
            "desc": f"{name} in Andrea Ravalli's diversified eToro portfolio.",
            "thesis": "Strategic position selected for solid fundamentals and capital discipline.",
            "upside_catalysts": ["Fundamental operating growth", "Market share expansion"],
            "downside_risks": ["Sector-specific volatility", "Broader macroeconomic risks"],
            "related_tickers": get_related_tickers(clean),
            "primary_tags": get_ticker_all_tags(clean),
        }

    return {
        "ticker": clean,
        "yahoo_ticker": clean,
        "name": clean,
        "emoji": "📊",
        "asset_class": "Asset",
        "sector": "Market",
        "geo": "Global",
        "tier": "Holding",
        "is_dividend_paying": False,
        "dividend_policy": "N/A",
        "annual_yield_pct": 0.0,
        "frequency": "N/A",
        "domain": f"{clean.lower()}.com",
        "color": (0, 200, 255),
        "desc": clean,
        "thesis": clean,
        "upside_catalysts": [],
        "downside_risks": [],
        "related_tickers": ["$S&P500"],
        "primary_tags": [f"${clean}"],
    }


def get_ticker_all_tags(ticker: str) -> list[str]:
    """
    Return all ticker tags associated with a stock across different exchanges (e.g. ENI.MI -> ['$ENI.MI', '$E']).
    """
    clean = ticker.upper()
    if clean in MULTI_TAG_MAP:
        return MULTI_TAG_MAP[clean]
    # Default fallback
    base_tag = f"${clean}"
    return [base_tag]


def get_related_tickers(ticker: str) -> list[str]:
    """
    Return 2-3 related/competitor ticker tags for a given ticker.
    """
    clean = ticker.upper()
    if clean in RELATED_TICKERS_MAP:
        return RELATED_TICKERS_MAP[clean]
    return ["$S&P500", "$NSDQ100"]


