#!/usr/bin/env python3
"""
Daily Promo Guard
=================
Ensures promotional blocks (e.g. "WHY COPY THIS PORTFOLIO", Hub URL, partner
referral link, "Follow my portfolio on eToro" footer) appear at most ONCE per
UTC calendar day per platform across separate GitHub Actions workflow runs.

State is persisted in GitHub Gist (`daily_promo_state`) when configured, with
a local JSON file fallback (`data/daily_promo_state.json`).
Dry-run mode (`DRY_RUN=1` or `dry_run=True`) never mutates persisted state.
"""

import json
import os
from datetime import datetime, timezone
from typing import Dict, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL_STATE_PATH = os.path.join(BASE_DIR, "data", "daily_promo_state.json")


def _today_utc(date_str: Optional[str] = None) -> str:
    return date_str or datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _is_dry_run(dry_run: Optional[bool] = None) -> bool:
    if dry_run is not None:
        return bool(dry_run)
    env_val = str(os.environ.get("DRY_RUN", "")).strip().lower()
    return env_val in ("1", "true", "yes")


def _load_state() -> Dict[str, dict]:
    try:
        import gist_storage
        data = gist_storage.load_data()
        if isinstance(data, dict) and isinstance(data.get("daily_promo_state"), dict):
            return dict(data["daily_promo_state"])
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


def _save_state(state: Dict[str, dict]) -> None:
    try:
        os.makedirs(os.path.dirname(LOCAL_STATE_PATH), exist_ok=True)
        with open(LOCAL_STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass

    try:
        import gist_storage
        data = gist_storage.load_data()
        if isinstance(data, dict):
            data["daily_promo_state"] = state
            gist_storage.save_data(data)
    except Exception:
        pass


def has_promo_been_sent_today(
    platform: str = "etoro",
    date_str: Optional[str] = None,
) -> bool:
    """Return True if a promo block was already emitted today for `platform`."""
    today = _today_utc(date_str)
    entry = _load_state().get(platform.lower(), {})
    return isinstance(entry, dict) and entry.get("date") == today


def is_preferred_promo_session(session_name: str = "") -> bool:
    """
    On weekdays with multiple sessions (EU open, US open, US close), reserve the
    daily promo slot for flagship wrap-up sessions (U.S. market close, Weekly,
    Monthly) so morning/afternoon opens stay clean and concise.
    """
    s = (session_name or "").upper()
    if "EUROPEAN" in s and "OPEN" in s:
        return False
    if "U.S." in s and "OPEN" in s:
        return False
    return True


def claim_daily_promo_slot(
    platform: str = "etoro",
    source: str = "recap",
    session_name: str = "",
    date_str: Optional[str] = None,
    dry_run: Optional[bool] = None,
) -> bool:
    """
    Try to claim today's single promo slot for `platform`.
    Returns True if this post is allowed to include a promotional block (and
    records the claim unless running in dry-run mode). Returns False if a promo
    block was already emitted today or if `session_name` is a non-preferred
    intraday open.
    """
    if session_name and not is_preferred_promo_session(session_name):
        return False

    plat = platform.lower()
    today = _today_utc(date_str)
    state = _load_state()
    entry = state.get(plat, {})
    if isinstance(entry, dict) and entry.get("date") == today:
        return False

    if not _is_dry_run(dry_run):
        state[plat] = {
            "date": today,
            "source": source,
            "session": session_name or source,
            "claimed_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_state(state)
    return True
