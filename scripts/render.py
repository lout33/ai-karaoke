#!/usr/bin/env python3
"""Fast zero-Node MP4/PNG renderer for AI Karaoke using Pillow + FFmpeg."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

FPS = 30
GOLD = (255, 227, 110)
CYAN = (114, 243, 255)
INK = (7, 9, 17)
WHITE = (255, 255, 255)
DIM_WORD = (108, 112, 124)
DIM_DONE = (92, 97, 110)
DIM_FUTURE = (158, 165, 180)
CARD_BG = (24, 23, 28)
CARD_PREVIEW_BG = (17, 28, 44)
PRACTICE_CARD_BG = (11, 16, 27)

COPY = {
    "en": {
        "now": "NOW",
        "next": "NEXT",
        "firstLine": "FIRST LINE",
        "upNext": "UP NEXT",
        "lastLine": "LAST LINE",
        "startsIn": lambda s: f"STARTS IN {s}s",
        "lineOf": lambda c, t: f"LINE {c} / {t}",
        "practiceMode": "PRACTICE MODE",
        "stanza": lambda i: f"Stanza {i}",
        "singAlong": "SING ALONG — WORD BY WORD",
        "practiceHint": "Watch each word light up and enter right on the beat.",
        "end": "END",
    },
    "es": {
        "now": "AHORA",
        "next": "SIGUE",
        "firstLine": "PRIMERA LÍNEA",
        "upNext": "YA VIENE",
        "lastLine": "ÚLTIMA LÍNEA",
        "startsIn": lambda s: f"EMPIEZA EN {s}s",
        "lineOf": lambda c, t: f"LÍNEA {c} / {t}",
        "practiceMode": "MODO PRÁCTICA",
        "stanza": lambda i: f"Estrofa {i}",
        "singAlong": "CANTA PALABRA POR PALABRA",
        "practiceHint": "Sigue el brillo en cada palabra para entrar justo a tiempo.",
        "end": "FIN",
    },
}


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def fmt_clock(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s // 60}:{s % 60:02d}"


def resolve_lang(setting: str, track_lang: str) -> str:
    if setting in ("en", "es"):
        return setting
    low = (track_lang or "").lower()
    if low.startswith("es") or "spanish" in low or "español" in low:
        return "es"
    return "en"


def _find_font_spec() -> tuple[str | None, int, str | None, int]:
    bold_candidates = [
        ("/System/Library/Fonts/Avenir Next.ttc", 0),
        ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
        ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", 0),
        ("C:/Windows/Fonts/arialbd.ttf", 0),
    ]
    med_candidates = [
        ("/System/Library/Fonts/Avenir Next.ttc", 5),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", 0),
        ("/System/Library/Fonts/HelveticaNeue.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", 0),
        ("C:/Windows/Fonts/arial.ttf", 0),
    ]
    bold_path, bold_idx = next(((p, i) for p, i in bold_candidates if Path(p).is_file()), (None, 0))
    med_path, med_idx = next(((p, i) for p, i in med_candidates if Path(p).is_file()), (bold_path, bold_idx))
    return bold_path, bold_idx, med_path, med_idx


class FontCache:
    def __init__(self) -> None:
        self.bold_path, self.bold_idx, self.med_path, self.med_idx = _find_font_spec()
        self._cache: dict[tuple[bool, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

    def get(self, size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        key = (bold, size)
        if key not in self._cache:
            path = self.bold_path if bold else self.med_path
            idx = self.bold_idx if bold else self.med_idx
            if path:
                self._cache[key] = ImageFont.truetype(path, size, index=idx)
            else:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]


def build_background(w: int, h: int) -> Image.Image:
    base = Image.new("RGB", (w, h), INK)
    px = base.load()
    cx, cy = w * 0.5, h * 0.44
    gx, gy = w * 0.5, h * 0.90
    inv_r1 = 1.0 / max(w, h * 1.1) * 2.2
    inv_r2 = 1.0 / max(w, h * 1.1) * 2.1

    # Fast row-major background gradient matching dark studio stage
    for y in range(h):
        ty = y / max(1, h - 1)
        if ty <= 0.62:
            f = ty / 0.62
            r0 = int(11 + (7 - 11) * f)
            g0 = int(16 + (9 - 16) * f)
            b0 = int(32 + (17 - 32) * f)
        else:
            f = (ty - 0.62) / 0.38
            r0 = int(7 + (4 - 7) * f)
            g0 = int(9 + (5 - 9) * f)
            b0 = int(17 + (10 - 17) * f)
        dy1 = (y - cy) * inv_r1
        dy2 = (y - gy) * inv_r2
        dy1_sq = dy1 * dy1
        dy2_sq = dy2 * dy2
        for x in range(w):
            dx1 = (x - cx) * inv_r1
            d1_sq = dx1 * dx1 + dy1_sq
            c1 = max(0.0, 1.0 - math.sqrt(d1_sq)) if d1_sq < 1.0 else 0.0
            dx2 = (x - gx) * inv_r2
            d2_sq = dx2 * dx2 + dy2_sq
            c2 = max(0.0, 1.0 - math.sqrt(d2_sq)) if d2_sq < 1.0 else 0.0
            r = min(255, int(r0 + c1 * 10 + c2 * 18))
            g = min(255, int(g0 + c1 * 21 + c2 * 16))
            b = min(255, int(b0 + c1 * 24 + c2 * 6))
            px[x, y] = (r, g, b)
    return base


def _measure_text(draw: ImageDraw.ImageDraw, text: str, font: Any) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _wrap_words_centered(
    draw: ImageDraw.ImageDraw,
    words: list[dict[str, Any]],
    font: Any,
    max_width: int,
) -> list[list[tuple[dict[str, Any], int]]]:
    space_w = max(8, _measure_text(draw, " ", font)[0])
    rows: list[list[tuple[dict[str, Any], int]]] = []
    cur: list[tuple[dict[str, Any], int]] = []
    cur_w = 0
    for w in words:
        ww = _measure_text(draw, str(w["text"]), font)[0]
        add_w = ww if not cur else space_w + ww
        if cur and cur_w + add_w > max_width:
            rows.append(cur)
            cur = [(w, ww)]
            cur_w = ww
        else:
            cur.append((w, ww))
            cur_w += add_w
    if cur:
        rows.append(cur)
    return rows


def _draw_word_with_sweep(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    text: str,
    x: int,
    y: int,
    font: Any,
    status: str,
    progress: float,
    word_sweep: str,
    accent: tuple[int, int, int],
    base_color: tuple[int, int, int],
) -> None:
    if status == "sung" or status == "preview":
        draw.text((x, y), text, font=font, fill=WHITE)
        return
    if status == "unsung":
        draw.text((x, y), text, font=font, fill=base_color)
        return
    if word_sweep == "snap":
        draw.text((x, y), text, font=font, fill=accent)
        return

    # Smooth left-to-right sweep: base unsung word + alpha-cropped gold overlay
    draw.text((x, y), text, font=font, fill=base_color)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = max(1, int(bbox[2] + 6))
    th = max(1, int(bbox[3] + 6))
    overlay = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.text((0, 0), text, font=font, fill=(*accent, 255))
    clip_w = max(1, min(tw, int(round(tw * clamp(progress, 0.0, 1.0)))))
    cropped = overlay.crop((0, 0, clip_w, th))
    img.paste(cropped, (x, y), cropped)


def build_paragraphs(lyrics: list[dict[str, Any]], requested_starts: list[int] | None) -> list[tuple[int, list[dict[str, Any]]]]:
    if not lyrics:
        return []
    if requested_starts:
        base = [0, *requested_starts]
    else:
        base = [0]
        count = 0
        for i, line in enumerate(lyrics):
            if i > 0 and (count >= 4 or float(line["start"]) - float(lyrics[i - 1]["end"]) >= 4.0):
                base.append(i)
                count = 0
            count += 1
    starts = sorted({i for i in base if isinstance(i, int) and 0 <= i < len(lyrics)})
    out: list[tuple[int, list[dict[str, Any]]]] = []
    for idx, s in enumerate(starts):
        e = starts[idx + 1] if idx + 1 < len(starts) else len(lyrics)
        out.append((s, lyrics[s:e]))
    return out


class KaraokeRenderer:
    def __init__(
        self,
        manifest: dict[str, Any],
        layout: str,
        aspect: str,
        word_sweep: str,
        ui_lang: str,
        fonts: FontCache,
    ) -> None:
        self.manifest = manifest
        self.layout = layout
        self.aspect = aspect
        self.is_vertical = aspect == "9:16"
        self.w = 1080 if self.is_vertical else 1920
        self.h = 1920 if self.is_vertical else 1080
        self.word_sweep = word_sweep
        self.copy = COPY[resolve_lang(ui_lang, str(manifest.get("language") or "en"))]
        self.fonts = fonts
        self.base_bg = build_background(self.w, self.h)
        self.lyrics = manifest.get("lyrics") or []
        self.paragraphs = build_paragraphs(self.lyrics, manifest.get("paragraphStarts"))
        artist = str(manifest.get("artist") or "").strip()
        title = str(manifest.get("title") or "AI Karaoke").strip()
        self.header_title = f"{title} — {artist}" if artist else title
        self.duration = float(manifest.get("duration") or 0.0)

    def render_frame(self, song_time: float, progress: float) -> Image.Image:
        img = self.base_bg.copy()
        draw = ImageDraw.Draw(img, "RGBA")

        side_pad = 56 if self.is_vertical else 72
        header_top = 110 if self.is_vertical else 42
        bottom_bar_y = self.h - (160 if self.is_vertical else 50)

        # Header
        h_font = self.fonts.get(25 if self.is_vertical else 28, bold=True)
        clock_str = f"{fmt_clock(song_time)} / {fmt_clock(self.duration)}"
        cw, _ = _measure_text(draw, clock_str, h_font)
        max_title_w = self.w - side_pad * 2 - cw - 30
        title_text = self.header_title
        while len(title_text) > 12 and _measure_text(draw, title_text, h_font)[0] > max_title_w:
            title_text = title_text[:-4] + "..."
        draw.text((side_pad, header_top), title_text, font=h_font, fill=(255, 255, 255, 205))
        draw.text((self.w - side_pad - cw, header_top), clock_str, font=h_font, fill=(255, 255, 255, 225))

        # Global bottom progress bar
        bar_h = 10
        draw.rounded_rectangle(
            (side_pad, bottom_bar_y, self.w - side_pad, bottom_bar_y + bar_h),
            radius=5,
            fill=(255, 255, 255, 34),
        )
        fill_w = int(round((self.w - side_pad * 2) * clamp(progress, 0.0, 1.0)))
        if fill_w > 4:
            draw.rounded_rectangle(
                (side_pad, bottom_bar_y, side_pad + fill_w, bottom_bar_y + bar_h),
                radius=5,
                fill=(*GOLD, 255),
            )

        if self.layout == "practice":
            self._draw_practice(img, draw, song_time, side_pad, header_top, bottom_bar_y)
        else:
            self._draw_stage(img, draw, song_time, side_pad, header_top, bottom_bar_y)
        return img

    def _find_indices(self, t: float) -> tuple[int, int, bool, bool, int]:
        active = next((i for i, l in enumerate(self.lyrics) if float(l["start"]) <= t <= float(l["end"])), -1)
        upcoming = next((i for i, l in enumerate(self.lyrics) if t < float(l["start"])), -1)
        is_ready = bool(self.lyrics and t < float(self.lyrics[0]["start"]))
        is_finished = bool(self.lyrics and t > float(self.lyrics[-1]["end"]) + 0.55)
        display_idx = active if active >= 0 else upcoming if upcoming >= 0 else max(0, len(self.lyrics) - 1)
        return active, upcoming, is_ready, is_finished, display_idx

    def _draw_stage(
        self,
        img: Image.Image,
        draw: ImageDraw.ImageDraw,
        t: float,
        side_pad: int,
        header_top: int,
        bottom_bar_y: int,
    ) -> None:
        if not self.lyrics:
            return
        active, upcoming, is_ready, is_finished, idx = self._find_indices(t)

        if is_finished:
            end_font = self.fonts.get(110 if self.is_vertical else 142, bold=True)
            sub_font = self.fonts.get(38 if self.is_vertical else 46, bold=True)
            ew, eh = _measure_text(draw, self.copy["end"], end_font)
            sw, _ = _measure_text(draw, self.header_title, sub_font)
            draw.text(((self.w - ew) // 2, self.h // 2 - eh), self.copy["end"], font=end_font, fill=GOLD)
            draw.text(((self.w - sw) // 2, self.h // 2 + 24), self.header_title, font=sub_font, fill=(255, 255, 255, 200))
            return

        line = self.lyrics[idx]
        next_line = self.lyrics[idx + 1] if idx + 1 < len(self.lyrics) else None
        is_preview = active == -1 and upcoming != -1

        cue_label = (
            self.copy["firstLine"]
            if is_ready
            else self.copy["upNext"]
            if is_preview
            else self.copy["lastLine"]
            if idx == len(self.lyrics) - 1
            else self.copy["now"]
        )
        cue_detail = (
            self.copy["startsIn"](max(1, int(math.ceil(float(line["start"]) - t))))
            if is_preview
            else self.copy["lineOf"](idx + 1, len(self.lyrics))
        )

        # Lyric font sizing
        txt_len = len(str(line["text"]))
        scale = 0.66 if self.is_vertical else 1.0
        base_sz = 96 if txt_len <= 28 else 84 if txt_len <= 44 else 72 if txt_len <= 64 else 62
        lyric_font = self.fonts.get(max(36, int(round(base_sz * scale))), bold=True)
        cue_font = self.fonts.get(22 if self.is_vertical else 24, bold=True)

        card_x0 = 52 if self.is_vertical else 136
        card_x1 = self.w - card_x0
        card_w = card_x1 - card_x0
        pad_x = 42 if self.is_vertical else 64
        rows = _wrap_words_centered(draw, line.get("words") or [], lyric_font, card_w - pad_x * 2)

        line_h = int(lyric_font.size * 1.24)
        text_block_h = len(rows) * line_h
        card_h = max(340 if self.is_vertical else 300, text_block_h + 132)
        center_y = (header_top + 90 + bottom_bar_y - 90) // 2 - (30 if not is_ready and next_line else 0)
        card_y0 = center_y - card_h // 2
        card_y1 = card_y0 + card_h

        # Cue Pill + Detail centered above card
        pill_w, pill_h = _measure_text(draw, cue_label, cue_font)
        det_w, _ = _measure_text(draw, cue_detail, cue_font)
        pill_box_w = pill_w + 38
        pill_box_h = pill_h + 20
        total_cue_w = pill_box_w + 18 + det_w
        cue_x = (self.w - total_cue_w) // 2
        cue_y = card_y0 - pill_box_h - 24
        pill_color = CYAN if is_preview else GOLD
        draw.rounded_rectangle((cue_x, cue_y, cue_x + pill_box_w, cue_y + pill_box_h), radius=999, fill=(*pill_color, 255))
        draw.text((cue_x + 19, cue_y + 8), cue_label, font=cue_font, fill=INK)
        draw.text((cue_x + pill_box_w + 18, cue_y + 8), cue_detail, font=cue_font, fill=(255, 255, 255, 175))

        # Lyric Card
        card_fill = (*CARD_PREVIEW_BG, 232) if is_preview else (*CARD_BG, 240)
        border_col = (*CYAN, 82) if is_preview else (*GOLD, 96)
        draw.rounded_rectangle((card_x0, card_y0, card_x1, card_y1), radius=32, fill=card_fill, outline=border_col, width=2)

        # Draw centered wrapped words
        space_w = max(8, _measure_text(draw, " ", lyric_font)[0])
        text_y = card_y0 + (card_h - (28 if not is_preview else 0) - text_block_h) // 2
        for row in rows:
            row_w = sum(ww for _, ww in row) + space_w * max(0, len(row) - 1)
            cursor_x = (card_x0 + card_x1 - row_w) // 2
            for w_obj, ww in row:
                ws = float(w_obj["start"])
                we = float(w_obj["end"])
                if is_preview:
                    status, wp = "preview", 1.0
                elif t > we:
                    status, wp = "sung", 1.0
                elif ws <= t <= we:
                    status = "active"
                    wp = clamp((t - ws) / max(0.02, we - ws), 0.0, 1.0)
                else:
                    status, wp = "unsung", 0.0
                _draw_word_with_sweep(
                    img, draw, str(w_obj["text"]), cursor_x, text_y, lyric_font, status, wp, self.word_sweep, GOLD, DIM_WORD
                )
                cursor_x += ww + space_w
            text_y += line_h

        # Per-line progress bar inside card
        if not is_preview:
            lp = clamp((t - float(line["start"])) / max(0.02, float(line["end"]) - float(line["start"])), 0.0, 1.0)
            lbar_y = card_y1 - 30
            lbar_x0 = card_x0 + pad_x
            lbar_x1 = card_x1 - pad_x
            draw.rounded_rectangle((lbar_x0, lbar_y, lbar_x1, lbar_y + 7), radius=4, fill=(255, 255, 255, 28))
            lfill_w = int(round((lbar_x1 - lbar_x0) * lp))
            if lfill_w > 3:
                draw.rounded_rectangle((lbar_x0, lbar_y, lbar_x0 + lfill_w, lbar_y + 7), radius=4, fill=(*GOLD, 255))

        # Next-line preview below card
        if not is_ready and next_line:
            n_lbl_font = self.fonts.get(20, bold=True)
            n_txt_font = self.fonts.get(34 if self.is_vertical else 42, bold=False)
            lw, lh = _measure_text(draw, self.copy["next"], n_lbl_font)
            nw, _ = _measure_text(draw, str(next_line["text"]), n_txt_font)
            ny = card_y1 + 32
            draw.text(((self.w - lw) // 2, ny), self.copy["next"], font=n_lbl_font, fill=CYAN)
            next_str = str(next_line["text"])
            if nw > self.w - side_pad * 2:
                n_txt_font = self.fonts.get(28 if self.is_vertical else 34, bold=False)
                nw, _ = _measure_text(draw, next_str, n_txt_font)
            draw.text(((self.w - nw) // 2, ny + lh + 12), next_str, font=n_txt_font, fill=(255, 255, 255, 190))

    def _draw_practice(
        self,
        img: Image.Image,
        draw: ImageDraw.ImageDraw,
        t: float,
        side_pad: int,
        header_top: int,
        bottom_bar_y: int,
    ) -> None:
        if not self.paragraphs:
            return
        active, upcoming, _, is_finished, idx = self._find_indices(t)
        is_preview = active == -1 and upcoming != -1

        pill_font = self.fonts.get(16, bold=True)
        tw = _measure_text(draw, self.header_title, self.fonts.get(25 if self.is_vertical else 28, bold=True))[0]
        pill_x = min(self.w - 300, side_pad + tw + 22)
        pw, ph = _measure_text(draw, self.copy["practiceMode"], pill_font)
        draw.rounded_rectangle(
            (pill_x, header_top, pill_x + pw + 26, header_top + ph + 14),
            radius=999,
            outline=(*CYAN, 110),
            width=1,
        )
        draw.text((pill_x + 13, header_top + 6), self.copy["practiceMode"], font=pill_font, fill=CYAN)

        p_idx = next((i for i, (s, pl) in enumerate(self.paragraphs) if s <= idx < s + len(pl)), 0)
        start_idx, p_lines = self.paragraphs[p_idx]

        card_x0 = side_pad
        card_x1 = self.w - side_pad
        card_y0 = header_top + 74
        card_y1 = bottom_bar_y - 34
        draw.rounded_rectangle(
            (card_x0, card_y0, card_x1, card_y1),
            radius=28,
            fill=(*PRACTICE_CARD_BG, 232),
            outline=(255, 255, 255, 42),
            width=1,
        )

        kicker_font = self.fonts.get(17, bold=True)
        stanza_font = self.fonts.get(28 if self.is_vertical else 34, bold=True)
        pad_in = 36 if self.is_vertical else 52
        draw.text((card_x0 + pad_in, card_y0 + 32), self.copy["singAlong"], font=kicker_font, fill=(255, 255, 255, 150))
        draw.text((card_x0 + pad_in, card_y0 + 58), self.copy["stanza"](p_idx + 1), font=stanza_font, fill=WHITE)
        cnt_str = f"{p_idx + 1} / {len(self.paragraphs)}"
        cnt_font = self.fonts.get(21, bold=True)
        cw, _ = _measure_text(draw, cnt_str, cnt_font)
        draw.text((card_x1 - pad_in - cw, card_y0 + 44), cnt_str, font=cnt_font, fill=(255, 255, 255, 165))

        if is_finished:
            end_font = self.fonts.get(64 if self.is_vertical else 88, bold=True)
            ew, _ = _measure_text(draw, self.copy["end"], end_font)
            draw.text(((self.w - ew) // 2, (card_y0 + card_y1) // 2 - 40), self.copy["end"], font=end_font, fill=GOLD)
            return

        n_lines = len(p_lines)
        dense = n_lines >= 7
        font_sz = 32 if dense else 42 if n_lines >= 5 else 48
        if self.is_vertical:
            font_sz = int(round(font_sz * 0.78))
        line_font = self.fonts.get(font_sz, bold=True)
        line_font_reg = self.fonts.get(font_sz, bold=False)

        area_top = card_y0 + 124
        area_bot = card_y1 - 64
        row_h = min(90 if not dense else 66, max(44, (area_bot - area_top) // max(1, n_lines)))
        block_h = row_h * n_lines
        y_cur = area_top + max(0, (area_bot - area_top - block_h) // 2)
        accent = CYAN if is_preview else GOLD
        space_w = max(7, _measure_text(draw, " ", line_font)[0])

        for local_i, line in enumerate(p_lines):
            g_idx = start_idx + local_i
            is_cur = g_idx == idx
            is_done = g_idx < idx
            rx0, rx1 = card_x0 + pad_in, card_x1 - pad_in
            ry0, ry1 = y_cur + 2, y_cur + row_h - 4
            if is_cur:
                draw.rounded_rectangle((rx0, ry0, rx1, ry1), radius=12, fill=(*accent, 34))
                draw.rounded_rectangle((rx0, ry0, rx0 + 7, ry1), radius=4, fill=(*accent, 255))
                tx = rx0 + 22
                ty = ry0 + max(4, (ry1 - ry0 - line_font.size) // 2) - 4
                for w_obj in line.get("words") or []:
                    ws = float(w_obj["start"])
                    we = float(w_obj["end"])
                    if is_preview:
                        status, wp = "preview", 1.0
                    elif t > we:
                        status, wp = "sung", 1.0
                    elif ws <= t <= we:
                        status = "active"
                        wp = clamp((t - ws) / max(0.02, we - ws), 0.0, 1.0)
                    else:
                        status, wp = "unsung", 0.0
                    word_txt = str(w_obj["text"])
                    _draw_word_with_sweep(
                        img, draw, word_txt, tx, ty, line_font, status, wp, self.word_sweep, accent, (130, 136, 150)
                    )
                    tx += _measure_text(draw, word_txt, line_font)[0] + space_w
            else:
                tx = rx0 + 22
                ty = ry0 + max(4, (ry1 - ry0 - line_font_reg.size) // 2) - 4
                color = DIM_DONE if is_done else DIM_FUTURE
                draw.text((tx, ty), str(line["text"]), font=line_font_reg, fill=color)
            y_cur += row_h

        hint_font = self.fonts.get(18, bold=False)
        draw.text((card_x0 + pad_in, card_y1 - 44), self.copy["practiceHint"], font=hint_font, fill=(255, 255, 255, 160))


def _resolve_media_path(manifest_path: Path, rel_file: str | None) -> Path | None:
    if not rel_file:
        return None
    p = Path(rel_file)
    if p.is_absolute() and p.is_file():
        return p
    project_root = Path(__file__).resolve().parent.parent
    for candidate in (
        project_root / rel_file,
        project_root / "docs" / rel_file,
        manifest_path.parent / p.name,
        manifest_path.parent / rel_file,
    ):
        if candidate.is_file():
            return candidate
    return None


def _build_atempo_filters(speed: float) -> list[str]:
    filters: list[str] = []
    cur = speed
    while cur < 0.5:
        filters.append("atempo=0.5")
        cur /= 0.5
    while cur > 2.0:
        filters.append("atempo=2.0")
        cur /= 2.0
    if abs(cur - 1.0) > 1e-4:
        filters.append(f"atempo={cur:.5f}")
    return filters


def render_karaoke(
    *,
    manifest_path: Path,
    out_path: Path,
    layout: str = "stage",
    aspect: str = "16:9",
    guide_vocal_volume: float = 0.0,
    instrumental_volume: float = 1.0,
    speed: float = 1.0,
    trim_start: float = 0.0,
    start: float | None = None,
    duration: float | None = None,
    word_sweep: str = "smooth",
    ui_lang: str = "auto",
    still_sec: float | None = None,
) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inst_path = _resolve_media_path(manifest_path, manifest.get("instrumentalFile"))
    if not inst_path:
        raise FileNotFoundError(f"Instrumental audio not found for {manifest_path}")
    vocals_path = _resolve_media_path(manifest_path, manifest.get("vocalsFile"))

    fonts = FontCache()
    renderer = KaraokeRenderer(manifest, layout=layout, aspect=aspect, word_sweep=word_sweep, ui_lang=ui_lang, fonts=fonts)
    total_dur = max(1.0, float(manifest.get("duration") or 1.0))

    if still_sec is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        frame_img = renderer.render_frame(still_sec, clamp(still_sec / total_dur, 0.0, 1.0))
        frame_img.save(out_path)
        return

    song_start = max(trim_start, start if start is not None else trim_start)
    remaining = max(0.5, total_dur - song_start)
    clip_song_dur = min(remaining, duration * speed) if duration is not None else remaining
    out_dur = clip_song_dur / speed
    total_frames = max(1, int(math.ceil(out_dur * FPS)))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{renderer.w}x{renderer.h}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-ss",
        f"{song_start:.3f}",
        "-t",
        f"{clip_song_dur:.3f}",
        "-i",
        str(inst_path),
    ]

    use_vocals = bool(vocals_path and guide_vocal_volume > 0.001)
    if use_vocals:
        cmd += ["-ss", f"{song_start:.3f}", "-t", f"{clip_song_dur:.3f}", "-i", str(vocals_path)]

    tempo_chain = _build_atempo_filters(speed)
    tempo_str = ("," + ",".join(tempo_chain)) if tempo_chain else ""
    if use_vocals:
        fc = (
            f"[1:a]volume={instrumental_volume:.3f}{tempo_str}[a1];"
            f"[2:a]volume={guide_vocal_volume:.3f}{tempo_str}[a2];"
            "[a1][a2]amix=inputs=2:duration=first:normalize=0[aout]"
        )
    else:
        fc = f"[1:a]volume={instrumental_volume:.3f}{tempo_str}[aout]"

    cmd += [
        "-filter_complex",
        fc,
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_path),
    ]

    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f_idx in range(total_frames):
            song_t = song_start + (f_idx / FPS) * speed
            prog = clamp(song_t / total_dur, 0.0, 1.0)
            frame_img = renderer.render_frame(song_t, prog)
            proc.stdin.write(frame_img.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg exited with code {ret}")
    elapsed = time.monotonic() - t0
    print(f"Rendered {total_frames} frames ({out_dur:.2f}s) to {out_path} in {elapsed:.2f}s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render AI Karaoke MP4/PNG without Node/Remotion")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--layout", default="stage", choices=["stage", "practice"])
    parser.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"])
    parser.add_argument("--guide-vocals", type=float, default=0.0)
    parser.add_argument("--instrumental-volume", type=float, default=1.0)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--trim-start", type=float, default=0.0)
    parser.add_argument("--start", type=float, default=None)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--word-sweep", default="smooth", choices=["smooth", "snap"])
    parser.add_argument("--lang", default="auto", choices=["auto", "en", "es"])
    parser.add_argument("--still", type=float, default=None, help="Render single PNG frame at timestamp (seconds)")
    args = parser.parse_args(argv)

    render_karaoke(
        manifest_path=args.manifest,
        out_path=args.out,
        layout=args.layout,
        aspect=args.aspect,
        guide_vocal_volume=args.guide_vocals,
        instrumental_volume=args.instrumental_volume,
        speed=args.speed,
        trim_start=args.trim_start,
        start=args.start,
        duration=args.duration,
        word_sweep=args.word_sweep,
        ui_lang=args.lang,
        still_sec=args.still,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
