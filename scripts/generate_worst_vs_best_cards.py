#!/usr/bin/env python3
"""
Worst vs Best Positions Card Generator (1080x1080 square).

Reconstructs open eToro positions from the local account statement Excel file,
intersects them with live open weights in data/portfolio_weights.json, fetches
latest prices and FX rates via yfinance, and generates two dark-mode cards:
  1. output/worst_vs_best_usd.png  - USD P&L amounts + position % return
  2. output/worst_vs_best_pct.png  - Portfolio impact % + position % return
"""

import json
import os
import statistics
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import openpyxl
import yfinance as yf
from PIL import Image, ImageDraw, ImageFont

# ── Paths & constants ────────────────────────────────────────────────────────
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCEL_PATH = os.path.join(REPO_ROOT, "etoro-account-statement-1-1-2020-9-14-2026.xlsx")
WEIGHTS_PATH = os.path.join(REPO_ROOT, "data", "portfolio_weights.json")
CONFIG_PATH = os.path.join(REPO_ROOT, "portfolio_config.json")
LOGOS_DIR = os.path.join(REPO_ROOT, "assets", "logos")
INTER_FONT_PATH = os.path.join(REPO_ROOT, "assets", "fonts", "Inter-Bold.ttf")
OUTPUT_DIR = os.path.join(REPO_ROOT, "output")

OUT_USD = os.path.join(OUTPUT_DIR, "worst_vs_best_usd.png")
OUT_PCT = os.path.join(OUTPUT_DIR, "worst_vs_best_pct.png")

WIDTH = 1080
HEIGHT = 1080

# ── Color palette (dark obsidian matching reference card) ────────────────────
Color = Tuple[int, int, int]
BG_TOP: Color = (15, 19, 26)
BG_BOTTOM: Color = (10, 13, 18)
CARD_BG: Color = (20, 25, 34)
CARD_BORDER: Color = (36, 45, 59)

TEXT_WHITE: Color = (248, 250, 252)
TEXT_HIGHLIGHT: Color = (241, 245, 249)
TEXT_EYEBROW: Color = (148, 163, 184)
TEXT_SUB: Color = (139, 148, 158)
TEXT_FOOTNOTE: Color = (125, 136, 152)

ACCENT_RED: Color = (239, 83, 80)
ACCENT_GREEN: Color = (52, 199, 89)

# ── Symbol normalization & display labels ────────────────────────────────────
SYMBOL_NORM = {
    "AZN.l": "AZN.L",
    "ENEL": "ENEL.MI",
    "ENI": "ENI.MI",
    "GLEN.l": "GLEN.L",
    "PRY": "PRY.MI",
    "TRIG": "TRIG.L",
    "ULVR.l": "ULVR.L",
    "VOF": "VOF.L",
    "VOW3.de": "VOW3.DE",
}

DISPLAY_NAMES = {
    "VOW3.DE": "Volkswagen",
    "ETOR": "eToro",
    "MRVL": "Marvell",
    "01211.HK": "BYD",
    "INDO.PA": "MSCI Indonesia",
    "TRX": "TRON",
    "AVGO": "Broadcom",
    "PLTR": "Palantir",
    "CCJ": "Cameco",
    "TSM": "TSMC",
}

# Optional per-ticker badge background override if a logo requires a dark plate.
BADGE_BG_OVERRIDE: Dict[str, Color] = {}


# ── Helpers ──────────────────────────────────────────────────────────────────
def get_font(size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
    """Load Inter variable font with explicit optical size and weight."""
    if os.path.exists(INTER_FONT_PATH):
        font = ImageFont.truetype(INTER_FONT_PATH, size)
        try:
            opsz = max(14, min(32, size))
            font.set_variation_by_axes([opsz, weight])
        except Exception:
            pass
        return font
    fallback = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if weight >= 600
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    )
    return ImageFont.truetype(fallback, size)


def text_size(draw: ImageDraw.ImageDraw, text: str, font) -> Tuple[int, int]:
    """Return rendered (width, height) of single-line text."""
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def parse_float(value) -> float:
    if value in (None, "", "-"):
        return 0.0
    return float(str(value).replace(",", "").strip())


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    y: int,
    text: str,
    font,
    fill: Color,
    letter_spacing: float = 0.0,
) -> None:
    """Draw horizontally centered text with optional letter spacing."""
    if letter_spacing <= 0.0:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        draw.text((center_x - tw / 2 - bbox[0], y), text, font=font, fill=fill)
        return

    widths = [draw.textlength(ch, font=font) for ch in text]
    total_w = sum(widths) + letter_spacing * max(0, len(text) - 1)
    cursor_x = center_x - total_w / 2
    for ch, cw in zip(text, widths):
        draw.text((cursor_x, y), ch, font=font, fill=fill)
        cursor_x += cw + letter_spacing


def make_rounded_mask(size: int, radius: int, scale: int = 4) -> Image.Image:
    """Create a smooth supersampled anti-aliased rounded-square alpha mask."""
    big_size = size * scale
    big_radius = radius * scale
    mask = Image.new("L", (big_size, big_size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle((0, 0, big_size - 1, big_size - 1), radius=big_radius, fill=255)
    return mask.resize((size, size), Image.Resampling.LANCZOS)


def build_logo_badge(ticker: str, size: int = 84, radius: int = 18) -> Image.Image:
    """Render ticker logo into a crisp anti-aliased rounded-square badge."""
    bg_color = BADGE_BG_OVERRIDE.get(ticker, (255, 255, 255))
    logo_path = os.path.join(LOGOS_DIR, f"{ticker}.png")

    plate = Image.new("RGBA", (size, size), (*bg_color, 255))
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        inner = size - 16
        # Trim empty transparent padding so marks fill the badge evenly.
        alpha = logo.split()[3]
        bbox = alpha.getbbox()
        if bbox:
            logo = logo.crop(bbox)

        # Preserve aspect ratio within inner square.
        lw, lh = logo.size
        ratio = min(inner / max(1, lw), inner / max(1, lh))
        nw = max(1, int(round(lw * ratio)))
        nh = max(1, int(round(lh * ratio)))
        logo = logo.resize((nw, nh), Image.Resampling.LANCZOS)

        ox = (size - nw) // 2
        oy = (size - nh) // 2
        plate.alpha_composite(logo, (ox, oy))
    else:
        draw = ImageDraw.Draw(plate)
        initials = ticker.split(".")[0][:4]
        font = get_font(22, 700)
        tw, th = text_size(draw, initials, font)
        draw.text(((size - tw) / 2, (size - th) / 2 - 2), initials, font=font, fill=(30, 41, 59))

    mask = make_rounded_mask(size, radius, scale=4)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(plate, (0, 0), mask)
    return out


# ── Portfolio reconstruction & pricing ───────────────────────────────────────
def load_positions_from_excel(excel_path: str) -> Dict[str, dict]:
    """Reconstruct open positions as of the end of the Excel statement."""
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Statement file not found: {excel_path}")

    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws_h = wb["Holdings"]
    open_pos: Dict[str, dict] = {}
    for row in list(ws_h.iter_rows(values_only=True))[1:]:
        if row and row[0] and str(row[0])[:10] == "2026-01-01":
            pid = str(row[2])
            open_pos[pid] = {
                "asset": str(row[1]),
                "open_date": str(row[4]),
                "units": parse_float(row[7]),
                "type": str(row[11]),
                "amount_usd": None,
                "symbol": None,
            }

    ws_a = wb["Account Activity"]
    open_amounts: Dict[str, float] = {}
    open_symbols: Dict[str, str] = {}
    for row in list(ws_a.iter_rows(values_only=True))[1:]:
        if not row:
            continue
        dt_str, typ, details, amt, units, _rel_chg, _rel_eq, _bal, pid, atype, _nwa = row
        pid_str = str(pid) if pid is not None else ""
        dt_s = str(dt_str) if dt_str is not None else ""
        year = dt_s[6:10] if len(dt_s) >= 10 else ""

        if typ == "Open Position":
            a_val = parse_float(amt)
            open_amounts[pid_str] = a_val
            open_symbols[pid_str] = str(details)
            if year == "2026":
                open_pos[pid_str] = {
                    "asset": str(details),
                    "open_date": dt_s,
                    "units": parse_float(units),
                    "type": str(atype),
                    "amount_usd": a_val,
                    "symbol": str(details),
                }
        elif typ == "Staking" and year == "2026":
            open_pos[pid_str] = {
                "asset": str(details),
                "open_date": dt_s,
                "units": parse_float(units),
                "type": str(atype),
                "amount_usd": parse_float(amt),
                "symbol": str(details),
            }
        elif typ == "Position closed" and year == "2026":
            open_pos.pop(pid_str, None)

    wb.close()

    by_tk: Dict[str, dict] = defaultdict(lambda: {"units": 0.0, "cost_usd": 0.0, "type": "", "asset": ""})
    for pid, pos in open_pos.items():
        if pos["amount_usd"] is None:
            pos["amount_usd"] = open_amounts.get(pid, 0.0)
            pos["symbol"] = open_symbols.get(pid, pos["asset"])
        raw_sym = (pos["symbol"] or pos["asset"]).split("/")[0]
        tk = SYMBOL_NORM.get(raw_sym, raw_sym)
        entry = by_tk[tk]
        entry["units"] += pos["units"]
        entry["cost_usd"] += pos["amount_usd"]
        entry["type"] = pos["type"]
        if not entry["asset"]:
            entry["asset"] = pos["asset"]

    return dict(by_tk)


def last_close(close_df, symbol: str) -> Optional[float]:
    if symbol not in close_df.columns:
        return None
    series = close_df[symbol].dropna()
    if series.empty:
        return None
    return float(series.iloc[-1])


def compute_portfolio_metrics() -> Tuple[List[dict], List[dict], float, float]:
    """Compute live P&L metrics and return (worst_5, best_5, total_portfolio_usd, ratio)."""
    positions = load_positions_from_excel(EXCEL_PATH)

    with open(WEIGHTS_PATH, "r", encoding="utf-8") as f:
        live_weights: Dict[str, float] = json.load(f)
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg_tickers: Dict[str, List[str]] = json.load(f)["tickers"]

    matched = sorted(set(live_weights.keys()) & set(positions.keys()) & set(cfg_tickers.keys()))
    if not matched:
        raise RuntimeError("No matching open positions found between Excel statement and live weights.")

    fx_symbols = ["EURUSD=X", "GBPUSD=X", "HKDUSD=X"]
    yf_symbols = sorted(set([cfg_tickers[tk][0] for tk in matched] + fx_symbols))

    raw = yf.download(yf_symbols, period="10d", progress=False, auto_adjust=False)
    close_df = raw["Close"] if "Close" in raw else raw

    eur_usd = last_close(close_df, "EURUSD=X")
    gbp_usd = last_close(close_df, "GBPUSD=X")
    hkd_usd = last_close(close_df, "HKDUSD=X")
    if not all([eur_usd, gbp_usd, hkd_usd]):
        raise RuntimeError(f"Failed to fetch FX rates: EURUSD={eur_usd}, GBPUSD={gbp_usd}, HKDUSD={hkd_usd}")

    fx_map = {
        "USD": 1.0,
        "EUR": eur_usd,
        "GBP": gbp_usd,
        "GBp": gbp_usd / 100.0,
        "GBX": gbp_usd / 100.0,
        "HKD": hkd_usd,
    }

    items: List[dict] = []
    implied_totals: List[float] = []
    missing_prices: List[str] = []

    for tk in matched:
        yf_sym, full_name = cfg_tickers[tk]
        px = last_close(close_df, yf_sym)
        if px is None:
            missing_prices.append(f"{tk} ({yf_sym})")
            continue

        ccy = yf.Ticker(yf_sym).fast_info.get("currency", "USD") or "USD"
        fx_rate = fx_map.get(ccy, 1.0)
        usd_px = px * fx_rate

        units = positions[tk]["units"]
        cost_usd = positions[tk]["cost_usd"]
        if cost_usd <= 0.0:
            continue

        val_usd = units * usd_px
        pnl_usd = val_usd - cost_usd
        return_pct = (pnl_usd / cost_usd) * 100.0
        live_w = live_weights[tk]
        implied_total = val_usd / (live_w / 100.0)
        implied_totals.append(implied_total)

        items.append({
            "ticker": tk,
            "name": DISPLAY_NAMES.get(tk, full_name.split(" ")[0]),
            "full_name": full_name,
            "type": positions[tk]["type"],
            "cost_usd": cost_usd,
            "val_usd": val_usd,
            "pnl_usd": pnl_usd,
            "return_pct": return_pct,
            "live_weight": live_w,
            "implied_total": implied_total,
            "ccy": ccy,
            "last_px": px,
        })

    if missing_prices:
        raise RuntimeError(f"Missing live prices for: {', '.join(missing_prices)}")

    total_portfolio_usd = float(statistics.median(implied_totals))
    for item in items:
        item["impact_pct"] = (item["pnl_usd"] / total_portfolio_usd) * 100.0

    worst_5 = sorted(items, key=lambda x: x["return_pct"])[:5]
    best_5 = sorted(items, key=lambda x: -x["return_pct"])[:5]

    worst_total_usd = sum(x["pnl_usd"] for x in worst_5)
    best_total_usd = sum(x["pnl_usd"] for x in best_5)
    ratio = best_total_usd / abs(worst_total_usd) if worst_total_usd != 0 else 0.0

    return worst_5, best_5, total_portfolio_usd, ratio


# ── Card renderer ────────────────────────────────────────────────────────────
def create_background() -> Image.Image:
    """Create 1080x1080 dark vertical gradient background."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_TOP)
    draw = ImageDraw.Draw(img)
    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        r = int(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t)
        g = int(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t)
        b = int(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t)
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b))
    return img


def draw_position_card(
    canvas: Image.Image,
    rect: Tuple[int, int, int, int],
    header_text: str,
    accent: Color,
    rows: List[dict],
    mode: str,
    is_best: bool,
) -> None:
    """Draw one column card (MY 5 WORST or MY 5 BEST)."""
    draw = ImageDraw.Draw(canvas)
    x0, y0, x1, y1 = rect
    card_w = x1 - x0
    center_x = x0 + card_w / 2

    draw.rounded_rectangle(rect, radius=26, fill=CARD_BG, outline=CARD_BORDER, width=2)

    f_hdr = get_font(26, 700)
    draw_centered_text(draw, center_x, y0 + 26, header_text, f_hdr, accent, letter_spacing=0.8)

    y_start = 264
    row_step = 114
    logo_size = 84
    text_x = x0 + 122
    right_x = x0 + 460
    min_gap = 16

    f_sub = get_font(20, 500)
    f_ret = get_font(35, 700)

    for idx, item in enumerate(rows):
        row_y = y_start + idx * row_step

        badge = build_logo_badge(item["ticker"], size=logo_size, radius=18)
        canvas.paste(badge, (x0 + 22, row_y), badge)

        ret_val = item["return_pct"]
        ret_str = f"+{ret_val:.0f}%" if is_best else f"{ret_val:.0f}%"
        ret_bbox = draw.textbbox((0, 0), ret_str, font=f_ret)
        ret_w = ret_bbox[2] - ret_bbox[0]
        ret_draw_x = right_x - ret_w - ret_bbox[0]
        draw.text((ret_draw_x, row_y + 22), ret_str, font=f_ret, fill=accent)

        # Ensure display name keeps at least min_gap px before the right percentage.
        max_name_w = (right_x - ret_w) - min_gap - text_x
        name_text = item["name"]
        name_size = 24
        f_name = get_font(name_size, 700)
        while name_size > 18 and text_size(draw, name_text, f_name)[0] > max_name_w:
            name_size -= 1
            f_name = get_font(name_size, 700)
        draw.text((text_x, row_y + 13), name_text, font=f_name, fill=TEXT_WHITE)

        if mode == "usd":
            pnl = item["pnl_usd"]
            sub_str = f"+${pnl:,.0f}" if pnl >= 0 else f"-${abs(pnl):,.0f}"
        else:
            impact = item["impact_pct"]
            sub_str = f"{impact:+.1f}% impact"

        sub_size = 20
        f_sub_fit = f_sub
        while sub_size > 16 and text_size(draw, sub_str, f_sub_fit)[0] > max_name_w:
            sub_size -= 1
            f_sub_fit = get_font(sub_size, 500)
        draw.text((text_x, row_y + 47), sub_str, font=f_sub_fit, fill=TEXT_SUB)

    f_total = get_font(32, 700)
    if mode == "usd":
        total_val = sum(x["pnl_usd"] for x in rows)
        total_str = f"Total +${total_val:,.0f}" if total_val >= 0 else f"Total -${abs(total_val):,.0f}"
    else:
        total_val = sum(x["impact_pct"] for x in rows)
        total_str = f"Total +{total_val:.1f}%" if total_val >= 0 else f"Total {total_val:.1f}%"

    draw_centered_text(draw, center_x, 852, total_str, f_total, accent)


def render_card(
    worst_5: List[dict],
    best_5: List[dict],
    ratio: float,
    mode: str,
    out_path: str,
    date_str: str,
) -> None:
    """Render and save a single 1080x1080 comparison card."""
    canvas = create_background()
    draw = ImageDraw.Draw(canvas)

    f_eyebrow = get_font(21, 500)
    draw_centered_text(
        draw,
        WIDTH / 2,
        44,
        "A FEW WINNERS PAY FOR ALL THE LOSERS",
        f_eyebrow,
        TEXT_EYEBROW,
        letter_spacing=1.0,
    )

    f_title = get_font(54, 800)
    draw_centered_text(draw, WIDTH / 2, 84, "My worst vs my best positions", f_title, TEXT_WHITE)

    draw_position_card(
        canvas=canvas,
        rect=(40, 182, 522, 922),
        header_text="MY 5 WORST",
        accent=ACCENT_RED,
        rows=worst_5,
        mode=mode,
        is_best=False,
    )

    draw_position_card(
        canvas=canvas,
        rect=(558, 182, 1040, 922),
        header_text="MY 5 BEST",
        accent=ACCENT_GREEN,
        rows=best_5,
        mode=mode,
        is_best=True,
    )

    f_highlight = get_font(27, 600)
    draw_centered_text(
        draw,
        WIDTH / 2,
        960,
        f"5 winners made {ratio:.1f}x what 5 losers cost me",
        f_highlight,
        TEXT_HIGHLIGHT,
    )

    f_footnote = get_font(17, 400)
    if mode == "usd":
        footnote = f"eToro @AndreaRavalli: open positions (stocks, ETFs & crypto). {date_str}."
    else:
        footnote = f"eToro @AndreaRavalli: open positions (stocks, ETFs & crypto). Impact = P&L / portfolio value. {date_str}."
    draw_centered_text(draw, WIDTH / 2, 1018, footnote, f_footnote, TEXT_FOOTNOTE)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    canvas.save(out_path, "PNG", optimize=True)


def print_summary(worst_5: List[dict], best_5: List[dict], total_portfolio_usd: float, ratio: float) -> None:
    print(f"Estimated total invested portfolio (median implied): ${total_portfolio_usd:,.2f}")
    print("\nMY 5 WORST:")
    for item in worst_5:
        print(
            f"  {item['ticker']:10s} ({item['name']:14s}) | "
            f"cost=${item['cost_usd']:8,.2f} | val=${item['val_usd']:8,.2f} | "
            f"pnl=${item['pnl_usd']:+9,.2f} | ret={item['return_pct']:+6.1f}% | "
            f"impact={item['impact_pct']:+5.2f}%"
        )
    worst_tot = sum(x["pnl_usd"] for x in worst_5)
    worst_imp = sum(x["impact_pct"] for x in worst_5)
    print(f"  TOTAL WORST: ${worst_tot:+,.2f} | impact={worst_imp:+.2f}%")

    print("\nMY 5 BEST:")
    for item in best_5:
        print(
            f"  {item['ticker']:10s} ({item['name']:14s}) | "
            f"cost=${item['cost_usd']:8,.2f} | val=${item['val_usd']:8,.2f} | "
            f"pnl=${item['pnl_usd']:+9,.2f} | ret={item['return_pct']:+6.1f}% | "
            f"impact={item['impact_pct']:+5.2f}%"
        )
    best_tot = sum(x["pnl_usd"] for x in best_5)
    best_imp = sum(x["impact_pct"] for x in best_5)
    print(f"  TOTAL BEST:  ${best_tot:+,.2f} | impact={best_imp:+.2f}%")
    print(f"\nRatio (5 winners / 5 losers): {ratio:.2f}x")


def main() -> None:
    worst_5, best_5, total_portfolio_usd, ratio = compute_portfolio_metrics()
    date_str = datetime.now().strftime("%b %-d, %Y")

    print_summary(worst_5, best_5, total_portfolio_usd, ratio)

    render_card(worst_5, best_5, ratio, mode="usd", out_path=OUT_USD, date_str=date_str)
    render_card(worst_5, best_5, ratio, mode="pct", out_path=OUT_PCT, date_str=date_str)

    print(f"\nGenerated: {OUT_USD}")
    print(f"Generated: {OUT_PCT}")


if __name__ == "__main__":
    main()
