#!/usr/bin/env python3
"""
Evergreen Referral Promo Card Generator — Landscape 16:9 (1280x720)
==================================================================
Generates dark-mode visual cards for Pulsar Money and Nomadz referral threads
on X (Twitter) and Bluesky, matching the visual identity of copy_trading_card.py.

Uses pure Pillow (no extra dependencies) and strictly evergreen claims so cards
never contain volatile merchant lists, expiring promos, or changing caps.
"""

import os
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_PHOTO_PATH = os.path.join(BASE_DIR, "assets", "profile_photo.jpg")
FONTS_DIR = os.path.join(BASE_DIR, "assets", "fonts")
DEFAULT_OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")

CARD_W = 1280
CARD_H = 720
MARGIN_X = 80
INNER_W = CARD_W - 2 * MARGIN_X

# Shared dark-mode neutrals
C_WHITE = (255, 255, 255, 255)
C_TEXT = (218, 228, 244, 255)
C_MUTED = (160, 175, 200, 255)
C_DIM = (122, 138, 166, 255)
C_CARD_BG = (16, 23, 39, 232)
C_KPI_BG = (15, 21, 36, 225)
C_KPI_BORDER = (42, 58, 88, 230)
C_DIVIDER = (38, 52, 78, 190)

# Partner accent palettes
C_CYAN = (56, 189, 248, 255)
C_CYAN_BG = (14, 40, 62, 225)
C_EMERALD = (0, 230, 118, 255)
C_EMERALD_BG = (12, 46, 30, 225)
C_GOLD = (250, 204, 21, 255)
C_VIOLET = (168, 98, 255, 255)
C_VIOLET_BG = (38, 22, 64, 225)
C_SOL_MINT = (20, 241, 149, 255)
C_SOL_MINT_BG = (12, 48, 36, 225)


def _bold(size: int) -> ImageFont.FreeTypeFont:
    for p in (
        os.path.join(FONTS_DIR, "Inter-Bold.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
    ):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _reg(size: int) -> ImageFont.FreeTypeFont:
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        os.path.join(FONTS_DIR, "Inter-Bold.ttf"),
    ):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _text_w(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[2] - bb[0]


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> List[str]:
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if _text_w(draw, cand, font) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _circular_avatar(
    path: str,
    size: int,
    ring_color: Tuple[int, int, int, int],
) -> Optional[Image.Image]:
    if not os.path.exists(path):
        return None
    try:
        photo = Image.open(path).convert("RGBA")
        w, h = photo.size
        s = min(w, h)
        photo = photo.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2))
        photo = photo.resize((size, size), Image.LANCZOS)

        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.paste(photo, (0, 0), mask)

        frame_s = size + 6
        frame = Image.new("RGBA", (frame_s, frame_s), (0, 0, 0, 0))
        ImageDraw.Draw(frame).ellipse([0, 0, frame_s - 1, frame_s - 1], outline=ring_color, width=3)
        frame.paste(out, (3, 3), out)
        return frame
    except Exception:
        return None


def _create_base_canvas(
    glow_top_right: Tuple[int, int, int],
    glow_bot_left: Tuple[int, int, int],
    bar_left: Tuple[int, int, int],
    bar_right: Tuple[int, int, int],
) -> Image.Image:
    base = Image.new("RGBA", (CARD_W, CARD_H), (10, 14, 26, 255))
    draw = ImageDraw.Draw(base)

    bg_top = (11, 16, 28)
    bg_bot = (7, 10, 20)
    for y in range(CARD_H):
        t = y / CARD_H
        r = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
        g = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
        b = int(bg_top[2] * (1 - t) + bg_bot[2] * t)
        draw.line([(0, y), (CARD_W, y)], fill=(r, g, b, 255))

    glow_layer = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    for rad in range(380, 0, -14):
        a = int((380 - rad) / 380 * 24)
        gd.ellipse(
            [CARD_W - 190 - rad, 95 - rad, CARD_W - 190 + rad, 95 + rad],
            fill=(*glow_top_right, a),
        )
        gd.ellipse(
            [160 - rad, CARD_H - 130 - rad, 160 + rad, CARD_H - 130 + rad],
            fill=(*glow_bot_left, a),
        )
    base = Image.alpha_composite(base, glow_layer)

    grid_layer = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    grd = ImageDraw.Draw(grid_layer)
    for gx in range(80, CARD_W, 80):
        grd.line([(gx, 0), (gx, CARD_H)], fill=(255, 255, 255, 6), width=1)
    for gy in range(80, CARD_H, 80):
        grd.line([(0, gy), (CARD_W, gy)], fill=(255, 255, 255, 6), width=1)
    base = Image.alpha_composite(base, grid_layer)

    draw = ImageDraw.Draw(base)
    for x in range(CARD_W):
        ratio = x / CARD_W
        gr = int(bar_left[0] * (1 - ratio) + bar_right[0] * ratio)
        gg = int(bar_left[1] * (1 - ratio) + bar_right[1] * ratio)
        gb = int(bar_left[2] * (1 - ratio) + bar_right[2] * ratio)
        draw.line([(x, 0), (x, 4)], fill=(gr, gg, gb, 255))

    return base


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    center_x: Optional[int],
    x_left: Optional[int],
    y_top: int,
    text: str,
    bg_color: Tuple[int, int, int, int],
    border_color: Tuple[int, int, int, int],
    text_color: Tuple[int, int, int, int],
    font_size: int = 13,
    pad_x: int = 16,
    height: int = 30,
    dot_color: Optional[Tuple[int, int, int, int]] = None,
) -> int:
    font = _bold(font_size)
    tw = _text_w(draw, text, font)
    dot_space = 15 if dot_color else 0
    pill_w = tw + pad_x * 2 + dot_space
    x0 = (center_x - pill_w // 2) if center_x is not None else (x_left or 0)
    x1 = x0 + pill_w
    y1 = y_top + height

    draw.rounded_rectangle(
        [x0, y_top, x1, y1],
        radius=height // 2,
        fill=bg_color,
        outline=border_color,
        width=1,
    )
    tx = x0 + pad_x
    cy = y_top + height // 2
    if dot_color:
        r = 4
        draw.ellipse([tx, cy - r, tx + 2 * r, cy + r], fill=dot_color)
        tx += dot_space
    draw.text((tx, cy), text, font=font, fill=text_color, anchor="lm")
    return pill_w


def _draw_hero_card(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    border_color: Tuple[int, int, int, int],
    pill_text: str,
    pill_bg: Tuple[int, int, int, int],
    hero_value: str,
    hero_label: str,
    hero_label_color: Tuple[int, int, int, int],
    bullets: List[str],
    hero_font_size: int = 50,
    label_font_size: int = 23,
) -> None:
    soft_border = (border_color[0], border_color[1], border_color[2], 70)
    draw.rounded_rectangle([x0 - 1, y0 - 1, x1 + 1, y1 + 1], radius=19, outline=soft_border, width=2)
    draw.rounded_rectangle([x0, y0, x1, y1], radius=18, fill=C_CARD_BG, outline=border_color, width=2)

    pad_x = 28
    usable_w = (x1 - x0) - 2 * pad_x

    _draw_pill(
        draw,
        center_x=None,
        x_left=x0 + pad_x,
        y_top=y0 + 24,
        text=pill_text,
        bg_color=pill_bg,
        border_color=(border_color[0], border_color[1], border_color[2], 170),
        text_color=border_color,
        font_size=12,
        pad_x=14,
        height=27,
        dot_color=border_color,
    )

    hf_sz = hero_font_size
    lf_sz = label_font_size
    gap = 14
    f_hero = _bold(hf_sz)
    f_lbl = _bold(lf_sz)
    while hf_sz > 30:
        f_hero = _bold(hf_sz)
        f_lbl = _bold(lf_sz)
        total_w = _text_w(draw, hero_value, f_hero) + gap + _text_w(draw, hero_label, f_lbl)
        if total_w <= usable_w:
            break
        hf_sz -= 2
        lf_sz = max(16, lf_sz - 1)

    baseline_y = y0 + 120
    draw.text((x0 + pad_x, baseline_y), hero_value, font=f_hero, fill=C_WHITE, anchor="ls")
    hw = _text_w(draw, hero_value, f_hero)
    draw.text((x0 + pad_x + hw + gap, baseline_y - 2), hero_label, font=f_lbl, fill=hero_label_color, anchor="ls")

    div_y = y0 + 142
    draw.line([(x0 + pad_x, div_y), (x1 - pad_x, div_y)], fill=C_DIVIDER, width=1)

    f_b = _reg(16)
    by = div_y + 18
    for item in bullets:
        wrapped = _wrap_text(draw, item, f_b, usable_w - 18)
        for li, line in enumerate(wrapped):
            if li == 0:
                draw.ellipse(
                    [x0 + pad_x, by + 6, x0 + pad_x + 6, by + 12],
                    fill=border_color,
                )
            draw.text((x0 + pad_x + 16, by), line, font=f_b, fill=C_TEXT)
            by += 24
        by += 6


def _draw_kpi_box(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    label: str,
    value: str,
    value_color: Tuple[int, int, int, int],
    caption: str,
    value_font_size: int = 33,
) -> None:
    draw.rounded_rectangle([x0, y0, x1, y1], radius=14, fill=C_KPI_BG, outline=C_KPI_BORDER, width=1)
    pad_x = 24
    usable_w = (x1 - x0) - 2 * pad_x

    draw.line([(x0 + pad_x, y0 + 18), (x0 + pad_x + 26, y0 + 18)], fill=value_color, width=2)
    draw.text((x0 + pad_x, y0 + 28), label, font=_bold(12), fill=C_DIM)

    v_sz = value_font_size
    f_val = _bold(v_sz)
    while v_sz > 20:
        f_val = _bold(v_sz)
        if _text_w(draw, value, f_val) <= usable_w:
            break
        v_sz -= 2
    draw.text((x0 + pad_x, y0 + 50), value, font=f_val, fill=value_color)

    f_cap = _reg(13)
    cap_lines = _wrap_text(draw, caption, f_cap, usable_w)
    cy = y0 + 96
    for line in cap_lines[:2]:
        draw.text((x0 + pad_x, cy), line, font=f_cap, fill=C_MUTED)
        cy += 17


def _draw_footer(
    base: Image.Image,
    accent_color: Tuple[int, int, int, int],
    right_text: str,
) -> None:
    draw = ImageDraw.Draw(base)
    footer_y = 618
    draw.line([(MARGIN_X, footer_y), (CARD_W - MARGIN_X, footer_y)], fill=C_DIVIDER, width=1)

    avatar = _circular_avatar(PROFILE_PHOTO_PATH, size=52, ring_color=accent_color)
    text_x = MARGIN_X
    if avatar is not None:
        base.paste(avatar, (MARGIN_X, footer_y + 22), avatar)
        text_x = MARGIN_X + 72

    draw.text((text_x, footer_y + 29), "Andrea Ravalli · Curated Community Perks", font=_bold(17), fill=C_WHITE)
    draw.text(
        (text_x, footer_y + 53),
        "Verified eToro Popular Investor · Global Multi-Asset Portfolio",
        font=_reg(13),
        fill=C_MUTED,
    )

    f_right = _bold(16)
    rw = _text_w(draw, right_text, f_right)
    draw.text((CARD_W - MARGIN_X - rw, footer_y + 40), right_text, font=f_right, fill=accent_color)


def _get_partner_card_spec(
    partner: str,
    occasion_badge: str,
    headline: str,
    kpi_value: str,
    kpi_caption: str,
) -> Dict:
    p = (partner or "").strip().lower()
    badge = occasion_badge.strip().upper()
    head = headline.strip().upper()

    if p == "pulsar":
        return {
            "glow_top_right": (56, 189, 248),
            "glow_bot_left": (0, 230, 118),
            "bar_left": (56, 189, 248),
            "bar_right": (0, 230, 118),
            "top_pill_text": f"COMMUNITY PERK · PULSAR MONEY · {badge}",
            "top_pill_color": C_CYAN,
            "top_pill_bg": C_CYAN_BG,
            "headline": head,
            "subtitle": "WEB3 MULTI-CURRENCY CARD · CASHBACK PAID IN USDC",
            "left_card": {
                "border_color": C_CYAN,
                "pill_text": "CARD CASHBACK IN USDC",
                "pill_bg": C_CYAN_BG,
                "hero_value": "USDC",
                "hero_label": "REWARDS",
                "hero_label_color": C_CYAN,
                "bullets": [
                    "Earn Pulsar Points on everyday card spending in USDC",
                    "Tiered plans (Free, PRO, Ultra) · check app for rates",
                ],
            },
            "right_card": {
                "border_color": C_EMERALD,
                "pill_text": "BOOSTED & MULTI-CURRENCY",
                "pill_bg": C_EMERALD_BG,
                "hero_value": "0% FX",
                "hero_label": "EUR & USD",
                "hero_label_color": C_EMERALD,
                "bullets": [
                    "Boosted Cashback on select everyday & digital brands",
                    "Zero FX fee on same-currency EUR & USD payments",
                ],
            },
            "kpis": [
                {
                    "label": "INVITE CODE",
                    "value": "EDMSX",
                    "value_color": C_CYAN,
                    "caption": "Free signup via pulsar.money/i/EDMSX",
                    "value_font_size": 34,
                },
                {
                    "label": "ACCOUNTS",
                    "value": "EUR & USD",
                    "value_color": C_EMERALD,
                    "caption": "Multi-currency Web3 money app",
                    "value_font_size": 32,
                },
                {
                    "label": "IDEAL FOR",
                    "value": kpi_value,
                    "value_color": C_GOLD,
                    "caption": kpi_caption,
                    "value_font_size": 32,
                },
            ],
            "footer_right": "pulsar.money/i/EDMSX",
            "footer_accent": C_CYAN,
        }

    if p == "nomadz":
        return {
            "glow_top_right": (153, 69, 255),
            "glow_bot_left": (20, 241, 149),
            "bar_left": (153, 69, 255),
            "bar_right": (20, 241, 149),
            "top_pill_text": f"TRAVEL PARTNER · NOMADZ · {badge}",
            "top_pill_color": C_SOL_MINT,
            "top_pill_bg": C_SOL_MINT_BG,
            "headline": head,
            "subtitle": "CURATED HOTELS, VILLAS & COLIVING HUBS WORLDWIDE",
            "left_card": {
                "border_color": C_VIOLET,
                "pill_text": "CURATED GLOBAL STAYS",
                "pill_bg": C_VIOLET_BG,
                "hero_value": "WORLDWIDE",
                "hero_label": "STAYS",
                "hero_label_color": C_VIOLET,
                "hero_font_size": 46,
                "bullets": [
                    "Handpicked boutique hotels, villas & coliving hubs",
                    "Built for digital nomads, remote workers & travelers",
                ],
            },
            "right_card": {
                "border_color": C_SOL_MINT,
                "pill_text": "ON-CHAIN CHECKOUT BONUS",
                "pill_bg": C_SOL_MINT_BG,
                "hero_value": "EXTRA $SOL",
                "hero_label": "DISCOUNT",
                "hero_label_color": C_SOL_MINT,
                "hero_font_size": 46,
                "bullets": [
                    "Extra discount when checking out in Solana ($SOL)",
                    "Put crypto profits to work on real-world trips",
                ],
            },
            "kpis": [
                {
                    "label": "REFERRAL CODE",
                    "value": "y453MHFA",
                    "value_color": C_SOL_MINT,
                    "caption": "Free signup at nomadz.xyz",
                    "value_font_size": 32,
                },
                {
                    "label": "PAYMENT PERK",
                    "value": "$SOL Off",
                    "value_color": C_VIOLET,
                    "caption": "Extra on-chain checkout discount",
                    "value_font_size": 32,
                },
                {
                    "label": "IDEAL FOR",
                    "value": kpi_value,
                    "value_color": C_CYAN,
                    "caption": kpi_caption,
                    "value_font_size": 32,
                },
            ],
            "footer_right": "nomadz.xyz · Code: y453MHFA",
            "footer_accent": C_SOL_MINT,
        }

    raise ValueError(f"Unsupported referral partner: '{partner}' (expected 'pulsar' or 'nomadz')")


def generate_referral_card(
    partner: str,
    occasion_badge: str,
    headline: str,
    kpi_value: str,
    kpi_caption: str,
    output_path: Optional[str] = None,
) -> str:
    """Render an evergreen 1280x720 PNG card for the given referral partner and occasion."""
    spec = _get_partner_card_spec(
        partner=partner,
        occasion_badge=occasion_badge,
        headline=headline,
        kpi_value=kpi_value,
        kpi_caption=kpi_caption,
    )

    if not output_path:
        date_stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        output_path = os.path.join(DEFAULT_OUTPUT_DIR, f"referral_{partner.lower()}_{date_stamp}.png")
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    base = _create_base_canvas(
        spec["glow_top_right"],
        spec["glow_bot_left"],
        spec["bar_left"],
        spec["bar_right"],
    )
    draw = ImageDraw.Draw(base)

    _draw_pill(
        draw,
        center_x=CARD_W // 2,
        x_left=None,
        y_top=36,
        text=spec["top_pill_text"],
        bg_color=spec["top_pill_bg"],
        border_color=(spec["top_pill_color"][0], spec["top_pill_color"][1], spec["top_pill_color"][2], 190),
        text_color=spec["top_pill_color"],
        font_size=13,
        pad_x=18,
        height=31,
        dot_color=spec["top_pill_color"],
    )

    h_sz = 43
    f_head = _bold(h_sz)
    while h_sz > 28:
        f_head = _bold(h_sz)
        if _text_w(draw, spec["headline"], f_head) <= INNER_W:
            break
        h_sz -= 2
    draw.text((CARD_W // 2, 108), spec["headline"], font=f_head, fill=C_WHITE, anchor="mm")
    draw.text((CARD_W // 2, 146), spec["subtitle"], font=_bold(15), fill=C_MUTED, anchor="mm")

    card_gap = 28
    card_w = (INNER_W - card_gap) // 2
    card_y0, card_y1 = 184, 424
    _draw_hero_card(draw, MARGIN_X, card_y0, MARGIN_X + card_w, card_y1, **spec["left_card"])
    _draw_hero_card(draw, MARGIN_X + card_w + card_gap, card_y0, CARD_W - MARGIN_X, card_y1, **spec["right_card"])

    kpi_gap = 24
    kpi_w = (INNER_W - 2 * kpi_gap) // 3
    kpi_y0, kpi_y1 = 452, 586
    for idx, kpi in enumerate(spec["kpis"]):
        kx0 = MARGIN_X + idx * (kpi_w + kpi_gap)
        kx1 = (CARD_W - MARGIN_X) if idx == 2 else (kx0 + kpi_w)
        _draw_kpi_box(draw, kx0, kpi_y0, kx1, kpi_y1, **kpi)

    _draw_footer(base, spec["footer_accent"], spec["footer_right"])

    base.convert("RGB").save(output_path, "PNG", optimize=True)
    return output_path
