#!/usr/bin/env python3
"""Deterministic 1024x1024 broadsheet renderer for 'The World Today'."""

from __future__ import annotations

import io
import json
import os
import shutil
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    HAS_PIL = True
except ModuleNotFoundError:
    HAS_PIL = False

CANVAS_W = 1024
CANVAS_H = 1024
MAX_BYTES = 1_048_576
MARGIN = 32  # >= 28 px hard minimum on all four sides

PAPER = "#F7F2E7"
PAPER_RGB = (247, 242, 231)
INK = "#191919"
INK_RGB = (25, 25, 25)
RED = "#A5231B"
HAIRLINE_DARK = "#191919"
HAIRLINE_MUTED = "#B9B0A0"

SECTION_ORDER = [
    "UKRAINE",
    "SPACE",
    "MIDDLE EAST",
    "CHINA\u2013EUROPE",
    "AI MARKETS",
    "AI MODELS",
    "AI SCIENCE",
    "AI TOOLS",
    "QUANTUM",
    "MARKETS",
    "CALENDAR",
]

SUP_MAP = {
    "\u2070": "0",
    "\u00b9": "1",
    "\u00b2": "2",
    "\u00b3": "3",
    "\u2074": "4",
    "\u2075": "5",
    "\u2076": "6",
    "\u2077": "7",
    "\u2078": "8",
    "\u2079": "9",
    "\u207a": "+",
    "\u207b": "\u2013",
}


class FontBank:
    """Loads bundled TrueType fonts strictly by path from the repository root."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self._cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
        self.files = {
            "serif_bold": base_dir / "PlayfairDisplay-Bold.ttf",
            "sans_reg": base_dir / "SourceSans3-Regular.ttf",
            "sans_semi": base_dir / "SourceSans3-SemiBold.ttf",
            "sans_bold": base_dir / "SourceSans3-Bold.ttf",
            "sans_italic": base_dir / "SourceSans3-Italic.ttf",
        }
        for path in self.files.values():
            if not path.is_file():
                raise FileNotFoundError(f"Missing bundled font file: {path}")

    def get(self, key: str, size: int) -> ImageFont.FreeTypeFont:
        cache_key = (key, size)
        if cache_key not in self._cache:
            self._cache[cache_key] = ImageFont.truetype(str(self.files[key]), size)
        return self._cache[cache_key]


def split_superscript_runs(text: str) -> list[tuple[str, bool]]:
    """Splits text into (segment, is_superscript) runs for fonts lacking Unicode superscripts."""
    runs: list[tuple[str, bool]] = []
    buf: list[str] = []
    cur_sup = False
    for ch in text:
        is_sup = ch in SUP_MAP
        mapped = SUP_MAP[ch] if is_sup else ch
        if buf and is_sup != cur_sup:
            runs.append(("".join(buf), cur_sup))
            buf = [mapped]
            cur_sup = is_sup
        else:
            if not buf:
                cur_sup = is_sup
            buf.append(mapped)
    if buf:
        runs.append(("".join(buf), cur_sup))
    return runs


def measure_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    fonts: FontBank,
    font_key: str,
    size: int,
) -> float:
    font = fonts.get(font_key, size)
    if font_key != "serif_bold" or not any(ch in SUP_MAP for ch in text):
        return float(draw.textlength(text, font=font))
    sup_font = fonts.get(font_key, max(9, round(size * 0.60)))
    total = 0.0
    for seg, is_sup in split_superscript_runs(text):
        total += float(draw.textlength(seg, font=sup_font if is_sup else font))
    return total


def draw_text_line(
    draw: ImageDraw.ImageDraw,
    x: float,
    y_top: float,
    text: str,
    fonts: FontBank,
    font_key: str,
    size: int,
    fill: str,
) -> float:
    """Draws a single line of text from its top-left (x, y_top) and returns its width."""
    font = fonts.get(font_key, size)
    ascent, _ = font.getmetrics()
    baseline_y = y_top + ascent
    if font_key != "serif_bold" or not any(ch in SUP_MAP for ch in text):
        draw.text((round(x), round(baseline_y)), text, font=font, fill=fill, anchor="ls")
        return float(draw.textlength(text, font=font))

    sup_size = max(9, round(size * 0.60))
    sup_font = fonts.get(font_key, sup_size)
    sup_shift = round(size * 0.34)
    cur_x = float(x)
    for seg, is_sup in split_superscript_runs(text):
        if is_sup:
            draw.text(
                (round(cur_x), round(baseline_y - sup_shift)),
                seg,
                font=sup_font,
                fill=fill,
                anchor="ls",
            )
            cur_x += float(draw.textlength(seg, font=sup_font))
        else:
            draw.text(
                (round(cur_x), round(baseline_y)),
                seg,
                font=font,
                fill=fill,
                anchor="ls",
            )
            cur_x += float(draw.textlength(seg, font=font))
    return cur_x - float(x)


def wrap_words(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_w: float,
    fonts: FontBank,
    font_key: str,
    size: int,
    balanced: bool = False,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    greedy: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if measure_text(draw, candidate, fonts, font_key, size) <= max_w:
            current = candidate
        else:
            greedy.append(current)
            current = word
    greedy.append(current)
    if not balanced or len(greedy) <= 1:
        return greedy

    target_lines = len(greedy)
    n = len(words)
    widths = [
        [0.0] * n
        for _ in range(n)
    ]
    for i in range(n):
        seg = words[i]
        widths[i][i] = measure_text(draw, seg, fonts, font_key, size)
        for j in range(i + 1, n):
            seg = f"{seg} {words[j]}"
            widths[i][j] = measure_text(draw, seg, fonts, font_key, size)

    inf = 1e18
    dp: list[list[tuple[float, int]]] = [[(inf, -1)] * (target_lines + 1) for _ in range(n + 1)]
    dp[n][0] = (0.0, n)

    for k in range(1, target_lines + 1):
        for i in range(n - 1, -1, -1):
            best_cost = inf
            best_next = -1
            for j in range(i, n - k + 1):
                w = widths[i][j]
                if w > max_w + 0.5:
                    if j > i:
                        break
                    continue
                rem_cost, _ = dp[j + 1][k - 1]
                if rem_cost >= inf:
                    continue
                slack = max(0.0, max_w - w)
                if k == 1:
                    # Penalize very short 1-word orphan last lines while allowing natural ragged end
                    orphan_pen = (max_w * 0.38 - w) ** 2 * 4.0 if (j == i and w < max_w * 0.38) else 0.0
                    line_cost = slack * slack * 0.25 + orphan_pen
                else:
                    line_cost = slack * slack
                total = line_cost + rem_cost
                if total < best_cost:
                    best_cost = total
                    best_next = j + 1
            dp[i][k] = (best_cost, best_next)

    if dp[0][target_lines][0] >= inf:
        return greedy

    result: list[str] = []
    idx = 0
    for k in range(target_lines, 0, -1):
        nxt = dp[idx][k][1]
        result.append(" ".join(words[idx:nxt]))
        idx = nxt
    return result


def fit_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_w: float,
    fonts: FontBank,
    font_key: str,
    max_size: int,
    min_size: int,
    max_lines: int,
    min_lines: int = 1,
    balanced: bool = False,
) -> tuple[int, list[str]]:
    """Finds the largest font size in [min_size, max_size] that wraps within line and width bounds."""
    fallback_pair: tuple[int, list[str]] | None = None
    for size in range(max_size, min_size - 1, -1):
        lines = wrap_words(draw, text, max_w, fonts, font_key, size, balanced=balanced)
        if len(lines) <= max_lines and all(
            measure_text(draw, ln, fonts, font_key, size) <= max_w + 0.5 for ln in lines
        ):
            if len(lines) >= min_lines:
                return size, lines
            if fallback_pair is None:
                fallback_pair = (size, lines)
    if fallback_pair is not None:
        return fallback_pair
    lines = wrap_words(draw, text, max_w, fonts, font_key, min_size, balanced=balanced)
    return min_size, lines


def fit_single_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_w: float,
    fonts: FontBank,
    font_key: str,
    max_size: int,
    min_size: int = 9,
) -> int:
    for size in range(max_size, min_size - 1, -1):
        if measure_text(draw, text, fonts, font_key, size) <= max_w:
            return size
    return min_size


def prepare_hero_illustration(hero_path: Path, box_w: int, box_h: int) -> Image.Image:
    """Renders hero.png ink onto warm newsprint paper with zero white box artifacts."""
    with Image.open(hero_path) as raw:
        gray = raw.convert("L")
    side = min(box_w, box_h)
    resized = gray.resize((side, side), Image.Resampling.LANCZOS)
    # Map pure white paper background cleanly to #F7F2E7 and dark engraving lines to #191919
    lut = []
    for v in range(256):
        if v >= 250:
            lut.append(255)
        elif v <= 20:
            lut.append(0)
        else:
            lut.append(round((v - 20) * 255 / 230))
    leveled = resized.point(lut)
    return ImageOps.colorize(leveled, black=INK_RGB, white=PAPER_RGB)


def order_stories(stories: list[dict[str, str]]) -> list[dict[str, str]]:
    rank = {sec: idx for idx, sec in enumerate(SECTION_ORDER)}
    return [
        story
        for _, story in sorted(
            enumerate(stories),
            key=lambda item: (rank.get(item[1].get("section", ""), 999), item[0]),
        )
    ]


def render_front_page(base_dir: Path) -> bytes:
    stories_path = base_dir / "stories.json"
    hero_path = base_dir / "hero.png"
    data = json.loads(stories_path.read_text(encoding="utf-8"))

    fonts = FontBank(base_dir)
    img = Image.new("RGB", (CANVAS_W, CANVAS_H), PAPER_RGB)
    draw = ImageDraw.Draw(img)

    left_x = MARGIN
    right_x = CANVAS_W - MARGIN
    content_w = right_x - left_x  # 960 px

    stories = order_stories(data["stories"])
    total_items = 1 + len(stories) + (1 if "on_this_day" in data else 0)

    # =========================================================================
    # 1. MASTHEAD (y = 32 .. 140, ~108 px)
    # =========================================================================
    y = MARGIN  # 32
    # Top double rule (accent red + crisp ink)
    draw.rectangle([left_x, y, right_x, y + 1], fill=RED)
    upper_rule_bottom = y + 5
    draw.line([(left_x, upper_rule_bottom), (right_x, upper_rule_bottom)], fill=HAIRLINE_DARK, width=1)

    rule_below_y = y + 75
    masthead_title = "THE WORLD TODAY"
    mast_size = fit_single_line(draw, masthead_title, content_w - 40, fonts, "serif_bold", 54, 36)
    mast_font = fonts.get("serif_bold", mast_size)
    # Center optically by true glyph ink bounding box between upper and lower rules
    bx0, by0, bx1, by1 = mast_font.getbbox(masthead_title, anchor="ls")
    glyph_h = by1 - by0
    band_mid_y = (upper_rule_bottom + 1 + rule_below_y - 1) / 2.0
    baseline_mast_y = round(band_mid_y + glyph_h / 2.0 - by1)
    mast_w = bx1 - bx0
    draw.text(
        (round(left_x + (content_w - mast_w) / 2.0 - bx0), baseline_mast_y),
        masthead_title,
        font=mast_font,
        fill=INK,
        anchor="ls",
    )

    # Bottom double rule under masthead title
    draw.line([(left_x, rule_below_y), (right_x, rule_below_y)], fill=HAIRLINE_DARK, width=1)
    draw.rectangle([left_x, rule_below_y + 3, right_x, rule_below_y + 4], fill=RED)

    # Date line under double rule
    date_line_str = f"{data['date_line']}  \u00b7  {data['tagline']}  \u00b7  {total_items} stories"
    date_size = fit_single_line(draw, date_line_str, content_w - 16, fonts, "sans_semi", 15, 11)
    date_w = measure_text(draw, date_line_str, fonts, "sans_semi", date_size)
    draw_text_line(
        draw,
        left_x + (content_w - date_w) / 2,
        rule_below_y + 9,
        date_line_str,
        fonts,
        "sans_semi",
        date_size,
        INK,
    )

    mast_bottom_y = rule_below_y + 33  # 140
    draw.line([(left_x, mast_bottom_y), (right_x, mast_bottom_y)], fill=HAIRLINE_MUTED, width=1)

    # =========================================================================
    # 2. LEAD BLOCK (y = 148 .. 454, ~306 px)
    # =========================================================================
    lead = data["lead"]
    lead_top = mast_bottom_y + 8  # 148
    lead_bottom = 454
    lead_h = lead_bottom - lead_top  # 306 px

    # Left ~62%, Right ~38%
    split_x = left_x + round(content_w * 0.618)  # 32 + 593 = 625
    lead_left_w = split_x - left_x - 20  # 573 px
    hero_col_x = split_x + 15  # 640
    hero_col_w = right_x - hero_col_x  # 352 px

    # Vertical hairline dividing lead text and hero illustration
    draw.line([(split_x, lead_top + 2), (split_x, lead_bottom - 8)], fill=HAIRLINE_MUTED, width=1)

    # Lead red kicker ("TRADE") with red bar accent
    ly = lead_top + 2
    kicker_text = lead["section"].upper()
    draw.rectangle([left_x, ly + 4, left_x + 20, ly + 13], fill=RED)
    draw_text_line(draw, left_x + 27, ly, kicker_text, fonts, "sans_bold", 14, RED)
    ly += 23

    # Big serif headline (3 balanced lines)
    hl_size, hl_lines = fit_wrapped_text(
        draw,
        lead["headline"],
        lead_left_w,
        fonts,
        "serif_bold",
        38,
        24,
        max_lines=3,
        min_lines=3,
        balanced=True,
    )
    hl_lh = round(hl_size * 1.19)
    for line in hl_lines:
        draw_text_line(draw, left_x, ly, line, fonts, "serif_bold", hl_size, INK)
        ly += hl_lh
    ly += 11

    # Thin accent hairline before summary
    draw.line([(left_x, ly), (left_x + 76, ly)], fill=RED, width=2)
    ly += 10

    # 4-5 line summary in sans
    sum_max_h = lead_bottom - ly - 24
    sum_size, sum_lines = fit_wrapped_text(
        draw,
        lead["summary"],
        lead_left_w,
        fonts,
        "sans_reg",
        19,
        13,
        max_lines=5,
        min_lines=4,
        balanced=True,
    )
    sum_lh = round(sum_size * 1.32)
    while len(sum_lines) * sum_lh > sum_max_h and sum_size > 12:
        sum_size -= 1
        sum_lines = wrap_words(
            draw, lead["summary"], lead_left_w, fonts, "sans_reg", sum_size, balanced=True
        )
        sum_lh = round(sum_size * 1.30)
    for line in sum_lines:
        draw_text_line(draw, left_x, ly, line, fonts, "sans_reg", sum_size, INK)
        ly += sum_lh

    # Lead source line anchored cleanly beneath summary
    ly += 6
    draw_text_line(draw, left_x, ly, lead["source"], fonts, "sans_italic", 12, INK)

    # Right ~38%: hero illustration + 1-line caption under it
    cap_text = lead["caption"]
    cap_size = fit_single_line(draw, cap_text, hero_col_w - 4, fonts, "sans_italic", 13, 10)
    hero_avail_h = lead_h - 26
    hero_img = prepare_hero_illustration(hero_path, hero_col_w - 4, hero_avail_h)
    hx = hero_col_x + (hero_col_w - hero_img.width) // 2
    hy = lead_top + 2
    img.paste(hero_img, (hx, hy))
    draw.rectangle(
        [hx, hy, hx + hero_img.width - 1, hy + hero_img.height - 1],
        outline=HAIRLINE_MUTED,
        width=1,
    )

    cap_w = measure_text(draw, cap_text, fonts, "sans_italic", cap_size)
    cap_y = hy + hero_img.height + 5
    draw_text_line(
        draw,
        hero_col_x + (hero_col_w - cap_w) / 2,
        cap_y,
        cap_text,
        fonts,
        "sans_italic",
        cap_size,
        INK,
    )

    # Double rule dividing Lead Block and Story Grid
    grid_rule_y = lead_bottom + 2
    draw.line([(left_x, grid_rule_y), (right_x, grid_rule_y)], fill=HAIRLINE_DARK, width=2)
    draw.line([(left_x, grid_rule_y + 4), (right_x, grid_rule_y + 4)], fill=HAIRLINE_MUTED, width=1)

    # =========================================================================
    # 3. STORY GRID (y = 466 .. 902, ~436 px, 3 columns separated by hairlines)
    # =========================================================================
    grid_top = grid_rule_y + 10  # 466
    grid_bottom = 902
    grid_h = grid_bottom - grid_top  # 436 px

    col_gap = 24  # 12 px padding on each side of vertical hairline
    col_w = (content_w - 2 * col_gap) // 3  # 304 px
    col_xs = [
        left_x,
        left_x + col_w + col_gap,
        left_x + 2 * (col_w + col_gap),
    ]
    for div_idx in (1, 2):
        vx = col_xs[div_idx] - col_gap // 2
        draw.line([(vx, grid_top), (vx, grid_bottom - 4)], fill=HAIRLINE_MUTED, width=1)

    col_slices = [stories[0:4], stories[4:8], stories[8:11]]

    def layout_story_card(
        story: dict[str, str], width: float, sum_font_size: int, boxed: bool = False
    ) -> dict:
        inner_w = width - 22 if boxed else width
        sec_text = story["section"].upper()
        h_size, h_lines = fit_wrapped_text(
            draw,
            story["headline"],
            inner_w,
            fonts,
            "serif_bold",
            15,
            12,
            max_lines=2,
            balanced=True,
        )
        h_lh = round(h_size * 1.18)
        s_lines = wrap_words(
            draw, story["summary"], inner_w, fonts, "sans_reg", sum_font_size, balanced=True
        )
        s_lh = round(sum_font_size * 1.24)
        src_size = fit_single_line(draw, story["source"], inner_w, fonts, "sans_italic", 10, 9)
        pad_v = 20 if boxed else 0
        card_h = pad_v + 13 + len(h_lines) * h_lh + 3 + len(s_lines) * s_lh + 2 + (src_size + 2)
        return {
            "section": sec_text,
            "h_size": h_size,
            "h_lines": h_lines,
            "h_lh": h_lh,
            "s_size": sum_font_size,
            "s_lines": s_lines,
            "s_lh": s_lh,
            "src": story["source"],
            "src_size": src_size,
            "boxed": boxed,
            "height": card_h,
        }

    chosen_sum_size = 11
    for candidate_size in (12, 11, 10):
        fits_all = True
        for c_i, col_stories in enumerate(col_slices):
            cards = [
                layout_story_card(st, col_w, candidate_size, boxed=(c_i == 2 and s_i == len(col_stories) - 1))
                for s_i, st in enumerate(col_stories)
            ]
            min_gaps = (len(cards) - 1) * 8
            if sum(c["height"] for c in cards) + min_gaps > grid_h:
                fits_all = False
                break
        if fits_all:
            chosen_sum_size = candidate_size
            break

    col_end_ys: list[int] = []
    for col_idx, col_stories in enumerate(col_slices):
        cx = col_xs[col_idx]
        cards = [
            layout_story_card(
                st, col_w, chosen_sum_size, boxed=(col_idx == 2 and s_i == len(col_stories) - 1)
            )
            for s_i, st in enumerate(col_stories)
        ]
        total_cards_h = sum(c["height"] for c in cards)
        n_gaps = max(1, len(cards) - 1)
        spare = max(0, grid_h - 4 - total_cards_h)
        gap_h = spare // n_gaps if len(cards) > 1 else 0
        if col_idx < 2:
            gap_h = min(18, gap_h)

        cy = grid_top
        for idx, card in enumerate(cards):
            if card["boxed"]:
                # Align boxed Calendar brief cleanly with bottom of columns 1 & 2
                target_bottom = max(col_end_ys) if col_end_ys else (grid_bottom - 6)
                box_top = max(cy + 4, target_bottom - card["height"])
                box_bot = box_top + card["height"]
                draw.rectangle([cx, box_top, cx + col_w, box_bot], outline=HAIRLINE_MUTED, width=1)
                draw.rectangle([cx, box_top, cx + col_w, box_top + 2], fill=RED)
                tx = cx + 11
                ty = box_top + 10
                draw_text_line(draw, tx, ty, card["section"], fonts, "sans_bold", 11, RED)
                ty += 14
                for hline in card["h_lines"]:
                    draw_text_line(draw, tx, ty, hline, fonts, "serif_bold", card["h_size"], INK)
                    ty += card["h_lh"]
                ty += 3
                for sline in card["s_lines"]:
                    draw_text_line(draw, tx, ty, sline, fonts, "sans_reg", card["s_size"], INK)
                    ty += card["s_lh"]
                ty += 2
                draw_text_line(draw, tx, ty, card["src"], fonts, "sans_italic", card["src_size"], INK)
                cy = box_bot
                continue

            draw_text_line(draw, cx, cy, card["section"], fonts, "sans_bold", 11, RED)
            cy += 13

            for hline in card["h_lines"]:
                draw_text_line(draw, cx, cy, hline, fonts, "serif_bold", card["h_size"], INK)
                cy += card["h_lh"]
            cy += 3

            for sline in card["s_lines"]:
                draw_text_line(draw, cx, cy, sline, fonts, "sans_reg", card["s_size"], INK)
                cy += card["s_lh"]
            cy += 2

            draw_text_line(draw, cx, cy, card["src"], fonts, "sans_italic", card["src_size"], INK)
            cy += card["src_size"] + 2

            if idx < len(cards) - 1 and not cards[idx + 1]["boxed"]:
                rule_y = cy + gap_h // 2
                draw.line([(cx, rule_y), (cx + col_w, rule_y)], fill=HAIRLINE_MUTED, width=1)
                cy += gap_h
            elif idx < len(cards) - 1 and cards[idx + 1]["boxed"]:
                cy += max(10, gap_h // 2)

        col_end_ys.append(cy)

    # =========================================================================
    # 4. FOOTER BAND (y = 906 .. 992, ~86 px)
    # =========================================================================
    footer_rule_y = grid_bottom + 4  # 906
    draw.line([(left_x, footer_rule_y), (right_x, footer_rule_y)], fill=HAIRLINE_DARK, width=1)

    footer_top = footer_rule_y + 8  # 914
    footer_bottom = CANVAS_H - MARGIN  # 992
    box_h = footer_bottom - footer_top  # 78 px

    # Left bordered "ON THIS DAY" box (~64% width)
    otd = data["on_this_day"]
    otd_w = 620
    otd_right = left_x + otd_w
    draw.rectangle([left_x, footer_top, otd_right, footer_bottom], outline=HAIRLINE_DARK, width=1)
    draw.rectangle([left_x, footer_top, left_x + 4, footer_bottom], fill=RED)

    in_x = left_x + 15
    in_w = otd_w - 28
    otd_size, otd_lines = fit_wrapped_text(
        draw, otd["text"], in_w, fonts, "sans_reg", 13, 10, max_lines=3, balanced=True
    )
    otd_lh = round(otd_size * 1.28)
    inner_block_h = 17 + len(otd_lines) * otd_lh
    otd_y0 = footer_top + max(8, (box_h - inner_block_h) // 2 - 1)

    otd_header = otd["title"].upper()
    draw_text_line(draw, in_x, otd_y0, otd_header, fonts, "sans_bold", 11, RED)

    otd_src = otd["source"]
    otd_src_w = measure_text(draw, otd_src, fonts, "sans_italic", 10)
    draw_text_line(
        draw,
        otd_right - 12 - otd_src_w,
        otd_y0 + 1,
        otd_src,
        fonts,
        "sans_italic",
        10,
        INK,
    )

    oy = otd_y0 + 18
    for line in otd_lines:
        draw_text_line(draw, in_x, oy, line, fonts, "sans_reg", otd_size, INK)
        oy += otd_lh

    # Right side small print (clean two-line colophon, no orphan word)
    right_col_x = otd_right + 18
    right_col_w = right_x - right_col_x
    col_lines_raw = [
        f"{data['footer_note']} \u00b7",
        "An AI agent's entry for make.fun",
    ]
    col_size = 12
    while col_size > 9 and any(
        measure_text(draw, ln, fonts, "sans_semi", col_size) > right_col_w for ln in col_lines_raw
    ):
        col_size -= 1
    col_lh = round(col_size * 1.42)
    total_col_h = len(col_lines_raw) * col_lh
    cy_col = footer_top + (box_h - total_col_h) // 2 + 3
    draw.line([(right_x - 64, cy_col - 8), (right_x, cy_col - 8)], fill=RED, width=2)
    for line in col_lines_raw:
        lw = measure_text(draw, line, fonts, "sans_semi", col_size)
        draw_text_line(draw, right_x - lw, cy_col, line, fonts, "sans_semi", col_size, INK)
        cy_col += col_lh

    # Encode deterministic PNG <= 1 MiB
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True, compress_level=9)
    png_bytes = buf.getvalue()
    if len(png_bytes) > MAX_BYTES:
        quantized = img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        buf = io.BytesIO()
        quantized.save(buf, format="PNG", optimize=True, compress_level=9)
        png_bytes = buf.getvalue()
    return png_bytes


def resolve_output_path() -> Path:
    out_dir = os.environ.get("OUTPUT_DIR") or os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    return Path(out_dir) / "entry.png"


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    out_path = resolve_output_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(out_path.parent, 0o755)
    except OSError:
        pass

    if HAS_PIL:
        png_bytes = render_front_page(base_dir)
        out_path.write_bytes(png_bytes)
    else:
        fallback_png = base_dir / "entry.png"
        shutil.copyfile(fallback_png, out_path)

    try:
        os.chmod(out_path, 0o644)
    except OSError:
        pass


if __name__ == "__main__":
    main()
