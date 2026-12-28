#!/usr/bin/env python3
"""
2026 Year-in-Review Instagram Carousel Generator (1080x1350, 4:5 vertical).
All content is strictly kept inside the cross-format Instagram safe zone:
  - Horizontal: x = 64..1016 (safe inside 3:4 profile grid crop x = 34..1046)
  - Vertical:   y = 146..1200 (safe inside 1:1 center crop y = 135..1215 and
                above Instagram's bottom carousel dots/UI overlay)
Also generates a standalone referral QR code PNG (451x451 px, integer modules).
"""

import os
from typing import List, Tuple

import qrcode
from PIL import Image, ImageDraw, ImageFont

# ── Paths & constants ────────────────────────────────────────────────────────
OUTPUT_DIR = "output/carousel_2026_recap"
ASSETS_DIR = "assets"
LOGOS_DIR = os.path.join(ASSETS_DIR, "logos")
INTER_FONT_PATH = os.path.join(ASSETS_DIR, "fonts", "Inter-Bold.ttf")
AVATAR_PATH = os.path.join(ASSETS_DIR, "andrea_central_park.png")

IG_HANDLE = "@giga899"
ETORO_HANDLE = "@AndreaRavalli"
REFERRAL_URL = "https://med.etoro.com/B10215_A132099_TClick.aspx"

WIDTH = 1080
HEIGHT = 1350
TOTAL_SLIDES = 8

# Safe zone bounds (1:1 center crop inside 4:5 is y=135..1215)
SAFE_TOP = 146
SAFE_BOT = 1200
MARGIN_X = 64

# ── Obsidian fintech palette ─────────────────────────────────────────────────
BG_TOP = (10, 15, 28)
BG_BOTTOM = (5, 8, 15)
CARD_BG = (16, 23, 38)
CARD_BG_ALT = (20, 30, 48)
CARD_BORDER = (42, 58, 82)
GRID_COLOR = (255, 255, 255, 9)

ACCENT_GREEN = (0, 230, 118)
ACCENT_CYAN = (56, 189, 248)
ACCENT_GOLD = (245, 184, 46)
ACCENT_RED = (248, 113, 113)

TEXT_WHITE = (248, 250, 252)
TEXT_SUB = (203, 213, 225)
TEXT_MUTED = (148, 163, 184)
TEXT_DIM = (100, 116, 139)

Color = Tuple[int, int, int]


# ── Typography & drawing helpers ─────────────────────────────────────────────
def get_font(size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
    """Load Inter variable font with explicit weight and optical size."""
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


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> List[str]:
    """Wrap text into lines that fit within max_width pixels."""
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if text_size(draw, cand, font)[0] <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def rgba_tint(color: Color, alpha: int) -> Tuple[int, int, int, int]:
    return (color[0], color[1], color[2], alpha)


def blend_on_bg(color: Color, ratio: float, base: Color = CARD_BG) -> Color:
    """Blend accent color onto base RGB surface without alpha compositing."""
    return (
        int(base[0] + (color[0] - base[0]) * ratio),
        int(base[1] + (color[1] - base[1]) * ratio),
        int(base[2] + (color[2] - base[2]) * ratio),
    )


def create_canvas(accent: Color, glow_pos: Tuple[int, int] = (900, 260)) -> Image.Image:
    """Create 1080x1350 obsidian gradient canvas with subtle grid and ambient glow."""
    base = Image.new("RGB", (WIDTH, HEIGHT), BG_TOP)
    draw = ImageDraw.Draw(base)
    for y in range(HEIGHT):
        t = y / HEIGHT
        r = int(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t)
        g = int(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t)
        b = int(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t)
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b))

    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    for x in range(60, WIDTH, 90):
        od.line([(x, 0), (x, HEIGHT)], fill=GRID_COLOR, width=1)
    for y in range(60, HEIGHT, 90):
        od.line([(0, y), (WIDTH, y)], fill=GRID_COLOR, width=1)

    gx, gy = glow_pos
    for rad in range(420, 0, -18):
        alpha = int((420 - rad) / 420 * 24)
        od.ellipse([gx - rad, gy - rad, gx + rad, gy + rad], fill=rgba_tint(accent, alpha))

    bx, by = (140, 1140) if gx > 540 else (940, 1140)
    for rad in range(300, 0, -20):
        alpha = int((300 - rad) / 300 * 10)
        od.ellipse([bx - rad, by - rad, bx + rad, by + rad], fill=rgba_tint(ACCENT_CYAN, alpha))

    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def draw_card(
    draw: ImageDraw.ImageDraw,
    rect: Tuple[int, int, int, int],
    radius: int = 22,
    fill: Color = CARD_BG,
    border: Color = CARD_BORDER,
    border_width: int = 2,
):
    draw.rounded_rectangle(rect, radius=radius, fill=fill, outline=border, width=border_width)


def draw_pill(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[int, int],
    text: str,
    accent: Color,
    font_size: int = 16,
    pad_x: int = 16,
    pad_y: int = 7,
    align_right: bool = False,
) -> Tuple[int, int, int, int]:
    """Draw a tinted pill badge; returns its bounding box."""
    font = get_font(font_size, 700)
    tw, th = text_size(draw, text, font)
    pw = tw + pad_x * 2
    ph = th + pad_y * 2 + 2
    x0 = xy[0] - pw if align_right else xy[0]
    y0 = xy[1]
    x1, y1 = x0 + pw, y0 + ph
    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=ph // 2,
        fill=blend_on_bg(accent, 0.16, BG_TOP),
        outline=blend_on_bg(accent, 0.55, BG_TOP),
        width=2,
    )
    draw.text((x0 + pad_x, y0 + pad_y - 1), text, font=font, fill=accent)
    return (x0, y0, x1, y1)


def draw_centered_pill(draw: ImageDraw.ImageDraw, y: int, text: str, accent: Color, font_size: int = 16, pad_x: int = 20, pad_y: int = 7):
    font = get_font(font_size, 700)
    tw, _ = text_size(draw, text, font)
    pw = tw + pad_x * 2
    return draw_pill(draw, ((WIDTH - pw) // 2, y), text, accent, font_size=font_size, pad_x=pad_x, pad_y=pad_y)


def paste_circular_avatar(img: Image.Image, xy: Tuple[int, int], size: int, ring_color: Color):
    if not os.path.exists(AVATAR_PATH):
        return
    av = Image.open(AVATAR_PATH).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    img.paste(av, xy, mask)
    draw = ImageDraw.Draw(img)
    x, y = xy
    draw.ellipse((x - 2, y - 2, x + size + 2, y + size + 2), outline=ring_color, width=3)


def paste_logo_badge(img: Image.Image, ticker: str, xy: Tuple[int, int], size: int = 68, ring: Color = CARD_BORDER):
    """Render ticker PNG inside a clean white rounded-square badge for high visibility."""
    draw = ImageDraw.Draw(img)
    x, y = xy
    draw.rounded_rectangle((x, y, x + size, y + size), radius=16, fill=(255, 255, 255), outline=ring, width=2)
    path = os.path.join(LOGOS_DIR, f"{ticker}.png")
    if os.path.exists(path):
        logo = Image.open(path).convert("RGBA")
        inner = size - 12
        logo = logo.resize((inner, inner), Image.Resampling.LANCZOS)
        plate = Image.new("RGBA", (inner, inner), (255, 255, 255, 255))
        plate = Image.alpha_composite(plate, logo)
        img.paste(plate.convert("RGB"), (x + 6, y + 6))


def draw_header_footer(img: Image.Image, slide_num: int, accent: Color, footer_hint: str = "Scorri ->"):
    """Header at y=148..210 and footer at y=1154..1198, strictly inside safe zone."""
    draw = ImageDraw.Draw(img)

    # Header inside safe top (y >= 146)
    paste_circular_avatar(img, (MARGIN_X, 148), 48, accent)
    draw.text((MARGIN_X + 64, 148), IG_HANDLE, font=get_font(21, 700), fill=TEXT_WHITE)
    draw.text((MARGIN_X + 64, 175), f"eToro: {ETORO_HANDLE}", font=get_font(16, 500), fill=TEXT_MUTED)
    draw_pill(draw, (WIDTH - MARGIN_X, 155), f"{slide_num:02d} / {TOTAL_SLIDES:02d}", accent, font_size=16, pad_x=16, pad_y=7, align_right=True)
    draw.line([(MARGIN_X, 212), (WIDTH - MARGIN_X, 212)], fill=(30, 41, 59), width=1)

    # Footer inside safe bottom (y <= 1200)
    draw.line([(MARGIN_X, 1152), (WIDTH - MARGIN_X, 1152)], fill=(30, 41, 59), width=1)
    fx = MARGIN_X
    fy = 1176
    for i in range(1, TOTAL_SLIDES + 1):
        w = 38 if i == slide_num else 14
        col = accent if i == slide_num else (51, 65, 85)
        draw.rounded_rectangle((fx, fy, fx + w, fy + 8), radius=4, fill=col)
        fx += w + 10

    f_hint = get_font(19, 600)
    hw, _ = text_size(draw, footer_hint, f_hint)
    draw.text((WIDTH - MARGIN_X - hw, 1168), footer_hint, font=f_hint, fill=accent if slide_num in (1, 7, 8) else TEXT_MUTED)


def draw_bookmark_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, color: Color):
    half_w = int(size * 0.36)
    top = cy - int(size * 0.45)
    bot = cy + int(size * 0.45)
    notch = cy + int(size * 0.16)
    pts = [
        (cx - half_w, top),
        (cx + half_w, top),
        (cx + half_w, bot),
        (cx, notch),
        (cx - half_w, bot),
    ]
    draw.polygon(pts, fill=blend_on_bg(color, 0.25, CARD_BG), outline=color, width=3)


def draw_arrow_right(draw: ImageDraw.ImageDraw, x: int, y: int, length: int, color: Color, width: int = 3):
    draw.line([(x, y), (x + length, y)], fill=color, width=width)
    draw.line([(x + length - 8, y - 6), (x + length, y)], fill=color, width=width)
    draw.line([(x + length - 8, y + 6), (x + length, y)], fill=color, width=width)


# ── Slide 1: Cover ───────────────────────────────────────────────────────────
def build_slide_1() -> Image.Image:
    img = create_canvas(ACCENT_GREEN, glow_pos=(880, 280))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 1, ACCENT_GREEN, "Scorri ->")

    draw_pill(draw, (MARGIN_X, 236), "PORTFOLIO RECAP  |  22 DIC 2026", ACCENT_GREEN, font_size=16, pad_x=18, pad_y=8)

    f_title = get_font(82, 800)
    draw.text((MARGIN_X, 294), "RIASSUNTO", font=f_title, fill=TEXT_WHITE)
    draw.text((MARGIN_X, 378), "DEL 2026", font=f_title, fill=ACCENT_GREEN)

    draw.text((MARGIN_X, 488), "La vera lezione non è nello YTD.", font=get_font(28, 500), fill=TEXT_SUB)
    draw.text((MARGIN_X, 526), "È nel timing di ingresso.", font=get_font(28, 700), fill=TEXT_WHITE)

    # Dual KPI Hero Card
    card = (MARGIN_X, 594, WIDTH - MARGIN_X, 850)
    draw_card(draw, card, radius=26, fill=CARD_BG, border=blend_on_bg(ACCENT_GREEN, 0.35, CARD_BORDER), border_width=2)
    draw.rounded_rectangle((100, 594, 340, 600), radius=3, fill=ACCENT_GREEN)

    f_kpi_lbl = get_font(18, 700)
    f_kpi_val = get_font(76, 800)
    f_kpi_sub = get_font(18, 500)

    draw.text((108, 632), "RENDIMENTO 2026 (EUR)", font=f_kpi_lbl, fill=ACCENT_GREEN)
    draw.text((104, 666), "+10.04%", font=f_kpi_val, fill=ACCENT_GREEN)
    draw.text((108, 756), "Cambio EUR/USD -9.00% nel 2026", font=f_kpi_sub, fill=TEXT_MUTED)

    draw.line([(548, 634), (548, 778)], fill=(42, 58, 82), width=2)

    draw.text((592, 632), "RENDIMENTO 2026 (USD)", font=f_kpi_lbl, fill=TEXT_MUTED)
    draw.text((588, 666), "+0.14%", font=f_kpi_val, fill=TEXT_WHITE)
    draw.text((592, 756), "Valuta base track record eToro", font=f_kpi_sub, fill=TEXT_MUTED)

    draw.line([(100, 798), (WIDTH - 100, 798)], fill=(35, 49, 71), width=1)
    f_meta = get_font(19, 600)
    meta_txt = "Dal 2020: +170.9% USD / ~+183.9% EUR   •   Risk Score 4/10   •   Leva 1x"
    mw, _ = text_size(draw, meta_txt, f_meta)
    draw.text(((WIDTH - mw) // 2, 813), meta_txt, font=f_meta, fill=TEXT_SUB)

    # Preview strip of 6 instruments
    draw.text((MARGIN_X, 892), "6 STRUMENTI ETORO ANALIZZATI NEL CAROSELLO", font=get_font(18, 700), fill=TEXT_MUTED)

    tickers = ["HUM", "CCJ", "MRVL", "INDO.PA", "IB01.L", "AVGO"]
    ring_colors = [ACCENT_GREEN, ACCENT_GREEN, ACCENT_RED, ACCENT_RED, ACCENT_GOLD, ACCENT_CYAN]
    box_w = 148
    gap = 13
    sx = MARGIN_X
    sy = 930
    for idx, t in enumerate(tickers):
        rc = ring_colors[idx]
        draw_card(draw, (sx, sy, sx + box_w, sy + 136), radius=18, fill=CARD_BG, border=blend_on_bg(rc, 0.35, CARD_BORDER), border_width=2)
        paste_logo_badge(img, t, (sx + (box_w - 68) // 2, sy + 16), size=68, ring=(226, 232, 240))
        f_tk = get_font(18, 700)
        tw, _ = text_size(draw, t, f_tk)
        draw.text((sx + (box_w - tw) // 2, sy + 98), t, font=f_tk, fill=TEXT_WHITE)
        sx += box_w + gap

    # Category legend
    f_leg = get_font(18, 600)
    legend = [("2 buoni timing", ACCENT_GREEN, MARGIN_X), ("2 cattivi timing", ACCENT_RED, 286), ("2 scenari 2027", ACCENT_CYAN, 520)]
    for label, col, lx in legend:
        draw.ellipse((lx, 1099, lx + 12, 1111), fill=col)
        draw.text((lx + 22, 1094), label, font=f_leg, fill=TEXT_SUB)

    return img


# ── Slide 2: Track Record Since 2020 vs Benchmarks ───────────────────────────
def build_slide_2_track_record() -> Image.Image:
    img = create_canvas(ACCENT_GREEN, glow_pos=(880, 260))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 2, ACCENT_GREEN, "Scorri ->")

    draw_pill(draw, (MARGIN_X, 232), "TRACK RECORD  |  GEN 2020 - DIC 2026", ACCENT_GREEN, font_size=15, pad_x=16, pad_y=6)
    draw.text((MARGIN_X, 280), "Dal 2020: +170.9% USD", font=get_font(48, 800), fill=TEXT_WHITE)
    draw.text((MARGIN_X, 332), "6 anni su 7 in positivo", font=get_font(48, 800), fill=ACCENT_GREEN)

    # Cumulative comparison bars card (USD, with EuroStoxx 50 clearly labeled EUR native / USD conv)
    card = (MARGIN_X, 410, WIDTH - MARGIN_X, 742)
    draw_card(draw, card, radius=22, fill=CARD_BG, border=CARD_BORDER, border_width=2)

    f_col = get_font(15, 700)
    draw.text((96, 430), "PORTAFOGLIO / BENCHMARK", font=f_col, fill=TEXT_DIM)
    draw.text((400, 430), "CUMULATO 2020-2026 (USD)", font=f_col, fill=TEXT_DIM)
    rt_lbl = "RENDIMENTO"
    rtw, _ = text_size(draw, rt_lbl, f_col)
    draw.text((WIDTH - 96 - rtw, 430), rt_lbl, font=f_col, fill=TEXT_DIM)
    draw.line([(92, 456), (WIDTH - 92, 456)], fill=(35, 49, 71), width=1)

    rows = [
        ("Nasdaq 100", 219.45, "+219.5%", False),
        ("Mio Portafoglio", 170.90, "+170.9%", True),
        ("S&P 500 TR", 152.19, "+152.2%", False),
        ("MSCI World TR", 122.78, "+122.8%", False),
        ("EuroStoxx 50*", 56.84, "+56.8%", False),
        ("China (FXI)", -16.67, "-16.7%", False),
    ]

    zero_x = 432
    scale = 1.62  # max 219.45 * 1.62 = 355 px; -16.67 * 1.62 = -27 px
    draw.line([(zero_x, 466), (zero_x, 708)], fill=(71, 85, 105), width=2)

    y = 472
    row_h = 40
    for label, val, txt, is_port in rows:
        if is_port:
            draw.rounded_rectangle(
                (82, y - 3, WIDTH - 82, y + 32),
                radius=10,
                fill=blend_on_bg(ACCENT_GREEN, 0.14, CARD_BG),
                outline=blend_on_bg(ACCENT_GREEN, 0.55, CARD_BG),
                width=2,
            )
        draw.text((98, y + 3), label, font=get_font(19, 800 if is_port else 600), fill=ACCENT_GREEN if is_port else TEXT_WHITE)

        bar_len = int(round(val * scale))
        bar_col = ACCENT_GREEN if is_port else (ACCENT_RED if val < 0 else ACCENT_CYAN)
        if bar_len >= 0:
            draw.rounded_rectangle((zero_x + 2, y + 6, zero_x + 2 + max(8, bar_len), y + 23), radius=6, fill=bar_col)
        else:
            draw.rounded_rectangle((zero_x + bar_len - 2, y + 6, zero_x - 2, y + 23), radius=6, fill=bar_col)

        f_val = get_font(19, 800 if is_port else 600)
        vw, _ = text_size(draw, txt, f_val)
        draw.text((WIDTH - 96 - vw, y + 3), txt, font=f_val, fill=ACCENT_GREEN if is_port else (ACCENT_RED if val < 0 else TEXT_SUB))
        y += row_h

    foot_note = "*EuroStoxx 50: +64.3% in EUR (+56.8% conv. USD). Portafoglio in EUR: ~+183.9%."
    fnw, _ = text_size(draw, foot_note, get_font(15, 500))
    draw.text(((WIDTH - fnw) // 2, 715), foot_note, font=get_font(15, 500), fill=TEXT_DIM)

    # Annual portfolio returns mini bar chart (2020-2026)
    acard = (MARGIN_X, 762, WIDTH - MARGIN_X, 984)
    draw_card(draw, acard, radius=22, fill=CARD_BG, border=CARD_BORDER, border_width=2)
    draw.text((96, 782), "RENDIMENTO ANNUALE DEL PORTAFOGLIO (USD)", font=get_font(16, 700), fill=TEXT_MUTED)

    annual = [
        ("2020", 47.40),
        ("2021", 16.26),
        ("2022", -18.72),
        ("2023", 20.76),
        ("2024", 25.13),
        ("2025", 28.59),
        ("2026", 0.14),
    ]
    base_y = 894
    draw.line([(96, base_y), (WIDTH - 96, base_y)], fill=(71, 85, 105), width=2)
    col_w = (WIDTH - 192) // 7
    a_scale = 1.32  # +47.4 -> 63 px up (top=831, lbl=807); -18.7 -> 25 px down (bot=919, lbl=925)
    for idx, (yr, val) in enumerate(annual):
        cx = 96 + idx * col_w + col_w // 2
        bw = 66
        bh = max(5, int(round(abs(val) * a_scale)))
        bcol = ACCENT_RED if val < 0 else (ACCENT_GOLD if yr == "2026" else ACCENT_GREEN)
        if val >= 0:
            draw.rounded_rectangle((cx - bw // 2, base_y - bh, cx + bw // 2, base_y), radius=6, fill=bcol)
            lbl_y = base_y - bh - 24
        else:
            draw.rounded_rectangle((cx - bw // 2, base_y, cx + bw // 2, base_y + bh), radius=6, fill=bcol)
            lbl_y = base_y + bh + 5
        vt = f"{val:+.1f}%"
        vw, _ = text_size(draw, vt, get_font(16, 700))
        draw.text((cx - vw // 2, lbl_y), vt, font=get_font(16, 700), fill=bcol)
        yw, _ = text_size(draw, yr, get_font(16, 700 if yr == "2026" else 500))
        draw.text((cx - yw // 2, 954), yr, font=get_font(16, 700 if yr == "2026" else 500), fill=TEXT_WHITE if yr == "2026" else TEXT_MUTED)

    # 3 compact KPI pills row
    kpis = [
        ("CAGR (2020+)", "~15.3%", "raddoppio ~4.7 anni", ACCENT_GREEN),
        ("MESI POSITIVI", "59.5%", "50 su 84 mesi", ACCENT_CYAN),
        ("RISK / LEVA", "4 / 10", "100% long, leva 1x", ACCENT_GOLD),
    ]
    kw = 304
    kgap = 20
    for idx, (kl, kv, ks, kc) in enumerate(kpis):
        kx0 = MARGIN_X + idx * (kw + kgap)
        ky0 = 1004
        draw_card(draw, (kx0, ky0, kx0 + kw, ky0 + 124), radius=18, fill=CARD_BG_ALT, border=blend_on_bg(kc, 0.35, CARD_BORDER), border_width=2)
        draw.text((kx0 + 22, ky0 + 16), kl, font=get_font(15, 700), fill=TEXT_MUTED)
        draw.text((kx0 + 22, ky0 + 40), kv, font=get_font(38, 800), fill=kc)
        draw.text((kx0 + 22, ky0 + 90), ks, font=get_font(16, 500), fill=TEXT_SUB)

    return img


# ── Slide 3: 2026 Markets vs Portfolio ───────────────────────────────────────
def build_slide_3_markets() -> Image.Image:
    img = create_canvas(ACCENT_CYAN, glow_pos=(180, 260))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 3, ACCENT_CYAN, "Scorri ->")

    draw_pill(draw, (MARGIN_X, 232), "IL CONTESTO  |  AL 22 DIC 2026", ACCENT_CYAN, font_size=15, pad_x=16, pad_y=6)
    draw.text((MARGIN_X, 280), "Mercati globali vs", font=get_font(48, 800), fill=TEXT_WHITE)
    draw.text((MARGIN_X, 332), "portafoglio", font=get_font(48, 800), fill=ACCENT_CYAN)

    # Diverging bar chart card
    card = (MARGIN_X, 412, WIDTH - MARGIN_X, 820)
    draw_card(draw, card, radius=24, fill=CARD_BG, border=CARD_BORDER, border_width=2)

    f_col = get_font(16, 700)
    draw.text((96, 434), "INDICE / PORTAFOGLIO", font=f_col, fill=TEXT_DIM)
    draw.text((430, 434), "RENDIMENTO YTD IN EUR", font=f_col, fill=TEXT_DIM)
    uh_txt = "USD  /  EUR"
    uhw, _ = text_size(draw, uh_txt, f_col)
    draw.text((WIDTH - 96 - uhw, 434), uh_txt, font=f_col, fill=TEXT_DIM)
    draw.line([(92, 462), (WIDTH - 92, 462)], fill=(35, 49, 71), width=1)

    rows = [
        ("Nasdaq 100", 10.49, 21.41, False),
        ("S&P 500 TR", 8.59, 19.32, False),
        ("MSCI World TR", 7.47, 18.09, False),
        ("Mio Portafoglio", 0.14, 10.04, True),
        ("EuroStoxx 50", -3.28, 6.28, False),
        ("China (FXI)", -17.18, -8.99, False),
    ]

    zero_x = 505
    scale = 9.5
    draw.line([(zero_x, 474), (zero_x, 800)], fill=(71, 85, 105), width=2)

    y = 480
    row_h = 54
    for label, usd_v, eur_v, is_port in rows:
        if is_port:
            draw.rounded_rectangle(
                (82, y - 4, WIDTH - 82, y + 40),
                radius=12,
                fill=blend_on_bg(ACCENT_GREEN, 0.14, CARD_BG),
                outline=blend_on_bg(ACCENT_GREEN, 0.55, CARD_BG),
                width=2,
            )

        draw.text((100, y + 5), label, font=get_font(21, 800 if is_port else 600), fill=ACCENT_GREEN if is_port else TEXT_WHITE)

        bar_len = int(round(eur_v * scale))
        bar_color = ACCENT_GREEN if is_port else (ACCENT_RED if eur_v < 0 else ACCENT_CYAN)
        if bar_len >= 0:
            draw.rounded_rectangle((zero_x + 2, y + 8, zero_x + 2 + max(8, bar_len), y + 28), radius=6, fill=bar_color)
        else:
            draw.rounded_rectangle((zero_x + bar_len - 2, y + 8, zero_x - 2, y + 28), radius=6, fill=bar_color)

        f_val = get_font(19, 700 if is_port else 600)
        val_txt = f"{usd_v:+.2f}% / {eur_v:+.2f}%"
        vw, _ = text_size(draw, val_txt, f_val)
        draw.text((WIDTH - 96 - vw, y + 7), val_txt, font=f_val, fill=ACCENT_GREEN if is_port else (ACCENT_RED if eur_v < 0 else TEXT_SUB))
        y += row_h

    # Macro shock 2x2 grid
    draw.text((MARGIN_X, 846), "LO SHOCK MACRO CHE HA CAMBIATO IL 2026", font=get_font(16, 700), fill=TEXT_MUTED)
    macro = [
        ("Petrolio WTI", "+42.25%", "81.68 USD / barile", ACCENT_GOLD),
        ("Treasury 10Y USA", "5.01%", "TLT -8.24% YTD", ACCENT_RED),
        ("Bitcoin / Oro", "-48.75%", "Oro -16.73% YTD", ACCENT_RED),
        ("EUR / USD", "-9.00%", "1.1747 -> 1.0691", ACCENT_CYAN),
    ]
    cw = 466
    ch = 98
    for idx, (m_lbl, m_val, m_sub, m_col) in enumerate(macro):
        col = idx % 2
        row = idx // 2
        cx0 = MARGIN_X + col * (cw + 20)
        cy0 = 876 + row * (ch + 14)
        draw_card(draw, (cx0, cy0, cx0 + cw, cy0 + ch), radius=18, fill=CARD_BG_ALT, border=CARD_BORDER, border_width=2)
        draw.rounded_rectangle((cx0, cy0 + 18, cx0 + 6, cy0 + ch - 18), radius=3, fill=m_col)
        draw.text((cx0 + 24, cy0 + 14), m_lbl, font=get_font(18, 600), fill=TEXT_MUTED)
        draw.text((cx0 + 24, cy0 + 42), m_val, font=get_font(34, 800), fill=TEXT_WHITE)
        sw, _ = text_size(draw, m_sub, get_font(17, 500))
        draw.text((cx0 + cw - 20 - sw, cy0 + 52), m_sub, font=get_font(17, 500), fill=m_col)

    note = "37 posizioni • 28 a dividendo • 855.53 USD netti incassati fino al 14 set 2026"
    nw, _ = text_size(draw, note, get_font(18, 600))
    draw.text(((WIDTH - nw) // 2, 1110), note, font=get_font(18, 600), fill=TEXT_MUTED)

    return img


# ── Helper for timing comparison bar on Slides 3 & 4 ─────────────────────────
def draw_timing_card(
    img: Image.Image,
    y0: int,
    ticker: str,
    company: str,
    pill_text: str,
    accent: Color,
    hero_metric: str,
    hero_sub: str,
    ytd_label: str,
    ytd_val: float,
    my_label: str,
    my_val: float,
    price_left: str,
    price_right: str,
    takeaway: str,
    bar_max_abs: float,
):
    draw = ImageDraw.Draw(img)
    card_h = 348
    card = (MARGIN_X, y0, WIDTH - MARGIN_X, y0 + card_h)
    draw_card(draw, card, radius=22, fill=CARD_BG, border=blend_on_bg(accent, 0.42, CARD_BORDER), border_width=2)
    draw.rounded_rectangle((96, y0, 300, y0 + 5), radius=3, fill=accent)

    # Top row
    paste_logo_badge(img, ticker, (94, y0 + 24), size=66, ring=(226, 232, 240))
    draw.text((178, y0 + 24), ticker, font=get_font(34, 800), fill=TEXT_WHITE)
    draw.text((178, y0 + 64), company, font=get_font(19, 500), fill=TEXT_MUTED)
    draw_pill(draw, (WIDTH - 94, y0 + 32), pill_text, accent, font_size=15, pad_x=14, pad_y=6, align_right=True)

    # Hero metric row
    f_hero = get_font(64, 800)
    draw.text((94, y0 + 102), hero_metric, font=f_hero, fill=accent)
    if hero_sub:
        hw, _ = text_size(draw, hero_metric, f_hero)
        draw.text((112 + hw, y0 + 132), hero_sub, font=get_font(20, 600), fill=TEXT_SUB)

    # Comparison bars
    bar_x = 336
    bar_w_max = 524
    f_bv = get_font(19, 700)

    def _draw_row(ry: int, lbl: str, val: float, color: Color, highlight: bool):
        draw.text((94, ry), lbl, font=get_font(18, 700 if highlight else 500), fill=TEXT_WHITE if highlight else TEXT_MUTED)
        draw.rounded_rectangle((bar_x, ry + 3, bar_x + bar_w_max, ry + 19), radius=8, fill=(30, 41, 59))
        frac = min(1.0, abs(val) / bar_max_abs)
        fill_w = max(14, int(bar_w_max * frac))
        draw.rounded_rectangle((bar_x, ry + 3, bar_x + fill_w, ry + 19), radius=8, fill=color)
        vt = f"{val:+.2f}%"
        vw, _ = text_size(draw, vt, f_bv)
        draw.text((WIDTH - 94 - vw, ry - 1), vt, font=f_bv, fill=color if highlight else TEXT_SUB)

    ytd_col = ACCENT_GREEN if ytd_val >= 0 else ACCENT_RED
    _draw_row(y0 + 186, ytd_label, ytd_val, ytd_col, highlight=False)
    _draw_row(y0 + 220, my_label, my_val, accent, highlight=True)

    # Price strip
    draw.line([(94, y0 + 260), (WIDTH - 94, y0 + 260)], fill=(35, 49, 71), width=1)
    f_pr = get_font(18, 600)
    draw.text((94, y0 + 273), price_left, font=f_pr, fill=TEXT_SUB)
    lw, _ = text_size(draw, price_left, f_pr)
    draw_arrow_right(draw, 94 + lw + 14, y0 + 283, 26, accent, width=3)
    draw.text((94 + lw + 54, y0 + 273), price_right, font=get_font(18, 700), fill=TEXT_WHITE)

    draw.text((94, y0 + 306), takeaway, font=get_font(19, 500), fill=TEXT_MUTED)


# ── Slide 4: Good Timing ─────────────────────────────────────────────────────
def build_slide_4_good() -> Image.Image:
    img = create_canvas(ACCENT_GREEN, glow_pos=(880, 270))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 4, ACCENT_GREEN, "Scorri ->")

    draw_pill(draw, (MARGIN_X, 232), "COSA HA FUNZIONATO", ACCENT_GREEN, font_size=15, pad_x=16, pad_y=6)
    draw.text((MARGIN_X, 280), "Due buoni timing", font=get_font(48, 800), fill=TEXT_WHITE)
    draw.text((MARGIN_X, 332), "di ingresso", font=get_font(48, 800), fill=ACCENT_GREEN)

    draw_timing_card(
        img=img,
        y0=410,
        ticker="HUM",
        company="Humana Inc.  •  Healthcare USA",
        pill_text="TIMING 2026",
        accent=ACCENT_GREEN,
        hero_metric="+158.8%",
        hero_sub="lotto 11 feb 2026",
        ytd_label="YTD titolo (2026)",
        ytd_val=71.75,
        my_label="Il mio lotto feb 2026",
        my_val=158.80,
        price_left="Acquisto: 169.98 USD (min. 163.67)",
        price_right="Oggi: 439.91 USD",
        takeaway="Incremento sul panico che ha riportato in utile anche i lotti 2024.",
        bar_max_abs=210.0,
    )

    draw_timing_card(
        img=img,
        y0=780,
        ticker="CCJ",
        company="Cameco Corp.  •  Nucleare / Uranio",
        pill_text="TIMING 2021",
        accent=ACCENT_GREEN,
        hero_metric="+204.5%",
        hero_sub="lotti ago-set 2021",
        ytd_label="YTD titolo (2026)",
        ytd_val=-26.35,
        my_label="La mia posizione",
        my_val=204.50,
        price_left="Media carico: 22.12 USD",
        price_right="Oggi: 67.38 USD  (+2,149 USD)",
        takeaway="Il prezzo di carico e l'orizzonte lungo battono un anno negativo.",
        bar_max_abs=210.0,
    )

    return img


# ── Slide 5: Bad Timing ──────────────────────────────────────────────────────
def build_slide_5_bad() -> Image.Image:
    img = create_canvas(ACCENT_RED, glow_pos=(860, 270))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 5, ACCENT_RED, "Scorri ->")

    draw_pill(draw, (MARGIN_X, 232), "COSA È ANDATO STORTO", ACCENT_RED, font_size=15, pad_x=16, pad_y=6)
    draw.text((MARGIN_X, 280), "Due cattivi timing", font=get_font(48, 800), fill=TEXT_WHITE)
    draw.text((MARGIN_X, 332), "di ingresso", font=get_font(48, 800), fill=ACCENT_RED)

    draw_timing_card(
        img=img,
        y0=410,
        ticker="MRVL",
        company="Marvell Technology  •  Semiconduttori AI",
        pill_text="SUI MASSIMI",
        accent=ACCENT_RED,
        hero_metric="-41.8%",
        hero_sub="",
        ytd_label="YTD titolo (2026)",
        ytd_val=105.81,
        my_label="La mia posizione",
        my_val=-41.80,
        price_left="Media 5 lotti (giu-ago): 300.60 USD",
        price_right="Oggi: 174.90 USD",
        takeaway="Azienda giusta nell'anno giusto, ma comprata in piena FOMO.",
        bar_max_abs=115.0,
    )

    draw_timing_card(
        img=img,
        y0=780,
        ticker="INDO.PA",
        company="Amundi MSCI Indonesia UCITS ETF",
        pill_text="MASSIMI + CAMBIO",
        accent=ACCENT_RED,
        hero_metric="-40.7%",
        hero_sub="",
        ytd_label="YTD ETF (in EUR)",
        ytd_val=-41.42,
        my_label="La mia posizione USD",
        my_val=-40.70,
        price_left="Media carico: 115.57 USD (>3,100 USD a gen)",
        price_right="Oggi: 68.58 USD",
        takeaway="Prima perdita non realizzata: picco di gennaio ed euro forte.",
        bar_max_abs=115.0,
    )

    return img


# ── Slide 6: 2027 Scenarios ──────────────────────────────────────────────────
def build_slide_6_picks() -> Image.Image:
    img = create_canvas(ACCENT_CYAN, glow_pos=(860, 270))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 6, ACCENT_CYAN, "Scorri ->")

    draw_pill(draw, (MARGIN_X, 232), "GUARDANDO AVANTI", ACCENT_CYAN, font_size=15, pad_x=16, pad_y=6)
    draw.text((MARGIN_X, 280), "Due scenari", font=get_font(48, 800), fill=TEXT_WHITE)
    draw.text((MARGIN_X, 332), "per inizio 2027", font=get_font(48, 800), fill=ACCENT_CYAN)

    specs = [
        {
            "y": 412,
            "ticker": "IB01.L",
            "company": "iShares USD Treasury Bond 0-1yr ETF",
            "scenario": "SCENARIO A  •  TASSI ALTI",
            "accent": ACCENT_GOLD,
            "stat1": "+3.53%",
            "stat1_lbl": "YTD USD (vs TLT -8.24%)",
            "stat2": "6.32%",
            "stat2_lbl": "Peso in portafoglio (2°)",
            "bullets": [
                "Zero rischio duration con il 10Y USA al 5% e Fed hawkish.",
                "Incassa rendimento breve e resta liquidità per storni.",
            ],
        },
        {
            "y": 738,
            "ticker": "AVGO",
            "company": "Broadcom Inc.  •  Custom Silicon & Networking",
            "scenario": "SCENARIO B  •  AI \"ATTO 2\"",
            "accent": ACCENT_CYAN,
            "stat1": "+15.51%",
            "stat1_lbl": "YTD USD (+16.36% TR)",
            "stat2": "3.84%",
            "stat2_lbl": "Peso in portafoglio",
            "bullets": [
                "Leader ASIC custom per hyperscaler e switch 800G / 1.6T.",
                "Cassa ricorrente (VMware + dividendo) nella fase ROI.",
            ],
        },
    ]

    for sp in specs:
        y0 = sp["y"]
        ac = sp["accent"]
        draw_card(draw, (MARGIN_X, y0, WIDTH - MARGIN_X, y0 + 306), radius=22, fill=CARD_BG, border=blend_on_bg(ac, 0.42, CARD_BORDER), border_width=2)
        draw.rounded_rectangle((96, y0, 320, y0 + 5), radius=3, fill=ac)

        paste_logo_badge(img, sp["ticker"], (94, y0 + 24), size=66, ring=(226, 232, 240))
        draw.text((178, y0 + 24), sp["ticker"], font=get_font(34, 800), fill=TEXT_WHITE)
        draw.text((178, y0 + 64), sp["company"], font=get_font(19, 500), fill=TEXT_MUTED)
        draw_pill(draw, (WIDTH - 94, y0 + 30), sp["scenario"], ac, font_size=14, pad_x=14, pad_y=6, align_right=True)

        stat_y = y0 + 110
        draw_card(draw, (94, stat_y, 526, stat_y + 88), radius=16, fill=CARD_BG_ALT, border=CARD_BORDER, border_width=1)
        draw.text((120, stat_y + 10), sp["stat1"], font=get_font(36, 800), fill=ac)
        draw.text((120, stat_y + 54), sp["stat1_lbl"], font=get_font(16, 500), fill=TEXT_MUTED)

        draw_card(draw, (552, stat_y, WIDTH - 94, stat_y + 88), radius=16, fill=CARD_BG_ALT, border=CARD_BORDER, border_width=1)
        draw.text((578, stat_y + 10), sp["stat2"], font=get_font(36, 800), fill=TEXT_WHITE)
        draw.text((578, stat_y + 54), sp["stat2_lbl"], font=get_font(16, 500), fill=TEXT_MUTED)

        by = y0 + 216
        for btxt in sp["bullets"]:
            draw.ellipse((100, by + 8, 110, by + 18), fill=ac)
            draw.text((126, by), btxt, font=get_font(21, 500), fill=TEXT_SUB)
            by += 36

    draw_card(draw, (MARGIN_X, 1068, WIDTH - MARGIN_X, 1128), radius=16, fill=blend_on_bg(ACCENT_CYAN, 0.12, CARD_BG), border=blend_on_bg(ACCENT_CYAN, 0.35, CARD_BORDER), border_width=2)
    t_msg = "Bilancio 2027: difesa da tassi \"higher for longer\" + crescita AI selettiva."
    tw, _ = text_size(draw, t_msg, get_font(20, 600))
    draw.text(((WIDTH - tw) // 2, 1086), t_msg, font=get_font(20, 600), fill=TEXT_WHITE)

    return img


# ── Slide 7: 3 Lessons / Save Trigger ────────────────────────────────────────
def build_slide_7_lessons() -> Image.Image:
    img = create_canvas(ACCENT_GOLD, glow_pos=(180, 270))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 7, ACCENT_GOLD, "Salva il post")

    draw_pill(draw, (MARGIN_X, 232), "CHECKLIST 2027", ACCENT_GOLD, font_size=15, pad_x=16, pad_y=6)
    draw.text((MARGIN_X, 280), "3 regole che mi", font=get_font(48, 800), fill=TEXT_WHITE)
    draw.text((MARGIN_X, 332), "porto nel 2027", font=get_font(48, 800), fill=ACCENT_GOLD)

    lessons = [
        (
            "01",
            "Non inseguire i rally verticali",
            "Anche un titolo da +105.8% YTD può segnare -41.8% se compri dopo una corsa parabolica.",
            "Esempio reale: MRVL",
            ACCENT_RED,
        ),
        (
            "02",
            "Compra il panico con disciplina",
            "Mediare al ribasso funziona solo quando bilancio e tesi di lungo periodo restano intatti.",
            "Esempio reale: HUM",
            ACCENT_GREEN,
        ),
        (
            "03",
            "Tieni liquidità e zero leva",
            "Un cuscinetto USD a breve scadenza riduce lo stress e finanzia gli ingressi sulle correzioni.",
            "Esempio reale: IB01.L",
            ACCENT_CYAN,
        ),
    ]

    y = 414
    card_h = 172
    for num, title, body, ref, col in lessons:
        draw_card(draw, (MARGIN_X, y, WIDTH - MARGIN_X, y + card_h), radius=22, fill=CARD_BG, border=blend_on_bg(col, 0.35, CARD_BORDER), border_width=2)
        by0 = y + (card_h - 80) // 2
        draw.rounded_rectangle((94, by0, 174, by0 + 80), radius=20, fill=blend_on_bg(col, 0.16, CARD_BG), outline=col, width=2)
        nw, nh = text_size(draw, num, get_font(34, 800))
        draw.text((94 + (80 - nw) // 2, by0 + (80 - nh) // 2 - 3), num, font=get_font(34, 800), fill=col)

        draw.text((204, y + 24), title, font=get_font(27, 800), fill=TEXT_WHITE)
        lines = wrap_text(draw, body, get_font(20, 500), 758)
        ly = y + 66
        for ln in lines[:2]:
            draw.text((204, ly), ln, font=get_font(20, 500), fill=TEXT_SUB)
            ly += 27
        draw.text((204, y + 128), ref, font=get_font(17, 700), fill=col)
        y += card_h + 18

    scard = (MARGIN_X, 990, WIDTH - MARGIN_X, 1126)
    draw_card(draw, scard, radius=22, fill=blend_on_bg(ACCENT_GOLD, 0.12, CARD_BG), border=ACCENT_GOLD, border_width=2)
    draw_bookmark_icon(draw, 134, 1058, 50, ACCENT_GOLD)
    draw.text((196, 1018), "Salva questo post per il 2027", font=get_font(28, 800), fill=TEXT_WHITE)
    draw.text((196, 1060), "Torna a rileggerlo a dicembre prossimo per misurare", font=get_font(19, 500), fill=TEXT_SUB)
    draw.text((196, 1085), "se hai davvero rispettato il tuo processo.", font=get_font(19, 500), fill=TEXT_SUB)

    return img


# ── Slide 7: CTA + Referral QR Code ──────────────────────────────────────────
def generate_referral_qr(box_size: int = 11) -> Tuple[Image.Image, int]:
    """Generate razor-sharp integer-scaled pure black/white QR code."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=4,
    )
    qr.add_data(REFERRAL_URL)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    return qr_img, qr.version


def build_slide_8_cta() -> Tuple[Image.Image, Image.Image, int]:
    img = create_canvas(ACCENT_GREEN, glow_pos=(540, 320))
    draw = ImageDraw.Draw(img)
    draw_header_footer(img, 8, ACCENT_GREEN, "Link in bio")

    draw_centered_pill(draw, 232, "INIZIA SU ETORO", ACCENT_GREEN, font_size=15, pad_x=20, pad_y=6)

    t1 = "Segui o copia il portafoglio"
    t1w, _ = text_size(draw, t1, get_font(46, 800))
    draw.text(((WIDTH - t1w) // 2, 282), t1, font=get_font(46, 800), fill=TEXT_WHITE)

    sub = "100% titoli reali  •  Leva 1x  •  Risk Score 4/10  •  Dal 2020"
    sw, _ = text_size(draw, sub, get_font(20, 500))
    draw.text(((WIDTH - sw) // 2, 342), sub, font=get_font(20, 500), fill=TEXT_SUB)

    # Exact integer QR v4: 41 * 9 = 369 px (fits spaciously inside safe zone!)
    qr_slide, qr_ver = generate_referral_qr(box_size=9)
    qsize = qr_slide.width
    card_s = qsize + 28
    qx0 = (WIDTH - card_s) // 2
    qy0 = 386
    draw.rounded_rectangle((qx0 - 5, qy0 - 5, qx0 + card_s + 5, qy0 + card_s + 5), radius=30, fill=blend_on_bg(ACCENT_GREEN, 0.25, CARD_BG), outline=ACCENT_GREEN, width=3)
    draw.rounded_rectangle((qx0, qy0, qx0 + card_s, qy0 + card_s), radius=24, fill=(255, 255, 255))
    img.paste(qr_slide, (qx0 + (card_s - qsize) // 2, qy0 + (card_s - qsize) // 2))

    lbl = "INQUADRA IL QR CON LA FOTOCAMERA"
    lw, _ = text_size(draw, lbl, get_font(17, 800))
    draw.text(((WIDTH - lw) // 2, 804), lbl, font=get_font(17, 800), fill=ACCENT_GREEN)

    hint = "Da smartphone: fai screenshot e aprilo con Foto o Google Lens"
    hw, _ = text_size(draw, hint, get_font(19, 500))
    draw.text(((WIDTH - hw) // 2, 834), hint, font=get_font(19, 500), fill=TEXT_SUB)

    # Link summary card
    lcard = (84, 882, WIDTH - 84, 1026)
    draw_card(draw, lcard, radius=20, fill=CARD_BG, border=CARD_BORDER, border_width=2)
    rows = [
        ("Link referral:", "Link in bio su @giga899  (oppure QR qui sopra)", ACCENT_GREEN),
        ("Profilo eToro:", "etoro.com/people/AndreaRavalli", TEXT_WHITE),
        ("Hub & metriche:", "giga89.github.io/portfolio-daily-recap", ACCENT_CYAN),
    ]
    ry = 905
    for k, v, vc in rows:
        draw.text((120, ry), k, font=get_font(19, 600), fill=TEXT_MUTED)
        draw.text((302, ry), v, font=get_font(19, 700), fill=vc)
        ry += 36

    # Compliance disclaimer (ends cleanly around y=1122, well above safe bot 1200)
    d_lines = [
        "Avvertenza: il Copy Trading non costituisce consulenza finanziaria. Il valore degli investimenti",
        "può salire o scendere; il capitale è a rischio. I rendimenti passati non garantiscono risultati futuri.",
        "Dati di mercato al 22 dic 2026; prezzi medi di carico da estratto conto eToro fino al 14 set 2026.",
    ]
    dy = 1052
    f_d = get_font(15, 500)
    for dl in d_lines:
        dw, _ = text_size(draw, dl, f_d)
        draw.text(((WIDTH - dw) // 2, dy), dl, font=f_d, fill=TEXT_DIM)
        dy += 23

    # Standalone higher-res QR (41 * 11 = 451 px)
    qr_standalone, _ = generate_referral_qr(box_size=11)
    return img, qr_standalone, qr_ver


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    # Remove stale slide PNGs from previous 7-slide exports
    for f in os.listdir(OUTPUT_DIR):
        if f.startswith("slide_") and f.endswith(".png"):
            os.remove(os.path.join(OUTPUT_DIR, f))

    builders = [
        ("slide_01_cover.png", build_slide_1),
        ("slide_02_track_record.png", build_slide_2_track_record),
        ("slide_03_markets.png", build_slide_3_markets),
        ("slide_04_good_timing.png", build_slide_4_good),
        ("slide_05_bad_timing.png", build_slide_5_bad),
        ("slide_06_2027_picks.png", build_slide_6_picks),
        ("slide_07_lessons.png", build_slide_7_lessons),
    ]
    for filename, fn in builders:
        out_path = os.path.join(OUTPUT_DIR, filename)
        fn().save(out_path, "PNG", optimize=True)
        print(f"Saved: {out_path}")

    slide_8, qr_standalone, qr_ver = build_slide_8_cta()
    s8_path = os.path.join(OUTPUT_DIR, "slide_08_cta_qr.png")
    qr_path = os.path.join(OUTPUT_DIR, "qr_etoro_referral.png")
    slide_8.save(s8_path, "PNG", optimize=True)
    qr_standalone.save(qr_path, "PNG", optimize=True)
    print(f"Saved: {s8_path} (QR version {qr_ver}, URL={REFERRAL_URL})")
    print(f"Saved: {qr_path}")


if __name__ == "__main__":
    main()
