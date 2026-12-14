#!/usr/bin/env python3
"""Badgeroff v2 Studio 2D Cartoon Short Renderer (1080x1920, 30fps).

Animates directly on top of our 10/10 hand-drawn TRUE UGLY-CUTE artwork (030 Doctor Doom) using:
  1. Seamless OpenCV speech-bubble removal + architectural line restoration (zero comic screenshot feel)
  2. Smooth 2D Gaussian Mesh Puppet Warping (cv2.remap): breathing, squash-and-stretch, waving villain arms,
     Giraffe launching & bonking into a swinging ceiling lamp, whipping receipt arm, jiggling coin pocket
  3. Pixel-matched hand-inked lip-sync mouths & natural eye blinks painted directly on the real characters
  4. Full-bleed 9:16 vertical cinema framing (1080x1920) with virtual handheld camera, beat punch-zooms & shake
  5. Studio audio mix: quirky plucked bass sitcom groove -> ABRUPT RECORD-SCRATCH silence + crickets on
     Badgeroff's double-blink -> multi-voice character acting (edge-tts) + layered foley SFX
  6. Kinetic word-by-word pop subtitles with active-word highlight

Usage:
  .venv/bin/python3 scripts/render_puppet_short.py --preview-only
  .venv/bin/python3 scripts/render_puppet_short.py
"""

from __future__ import annotations

import argparse
import asyncio
import math
import random
import shutil
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SRC_COMIC = ROOT / "posts" / "images" / "030-doctor-doom-badger-comic" / "images" / "01_doctor_doom_2x2.jpg"
OUT_DIR = ROOT / "posts" / "shorts" / "002-doctor-doom-five-bucks"
WORK_DIR = OUT_DIR / "_work"
VIDEOS_DIR = OUT_DIR / "videos"

W, H = 1080, 1920
PW = 1000  # High-res internal panel working canvas (2x the 500x500 coordinate grid!)
FPS = 30
SAMPLE_RATE = 44100


def load_comic_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/MarkerFelt.ttc",
        "/System/Library/Fonts/Supplemental/Comic Sans MS Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# 1. Clean 10/10 Artwork Extraction & Surgical Speech-Bubble Removal
# ---------------------------------------------------------------------------

def erase_white_bubble(panel_500: np.ndarray, roi: tuple[int, int, int, int], min_area: int = 250) -> np.ndarray:
    out = panel_500.copy()
    x0, y0, x1, y1 = roi
    sub = out[y0:y1, x0:x1]
    white = ((sub[:, :, 0] > 235) & (sub[:, :, 1] > 238) & (sub[:, :, 2] > 240)).astype(np.uint8) * 255
    num, labels, stats, _ = cv2.connectedComponentsWithStats(white)
    mask = np.zeros_like(white)
    for i in range(1, num):
        if stats[i, cv2.CC_STAT_AREA] >= min_area:
            comp = (labels == i).astype(np.uint8) * 255
            cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(mask, cnts, -1, 255, thickness=cv2.FILLED)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))
    mask = cv2.dilate(mask, kernel, iterations=1)
    full_mask = np.zeros(out.shape[:2], dtype=np.uint8)
    full_mask[y0:y1, x0:x1] = mask
    return cv2.inpaint(out, full_mask, 9, cv2.INPAINT_TELEA)


def fill_wall_patch(panel_500: np.ndarray, roi: tuple[int, int, int, int], sample_xy: tuple[int, int]) -> None:
    x0, y0, x1, y1 = roi
    sx, sy = sample_xy
    base_col = panel_500[sy, sx].astype(np.float32)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.3, size=(y1 - y0, x1 - x0, 3))
    patch = np.clip(base_col + noise, 0, 255).astype(np.uint8)
    panel_500[y0:y1, x0:x1] = patch


def prepare_clean_panels() -> dict[str, np.ndarray]:
    """Extract all 4 panels from 01_doctor_doom_2x2.jpg, cleanly remove static bubbles, and upscale crisp to 1000x1000 RGB."""
    bgr = cv2.imread(str(SRC_COMIC))
    if bgr is None:
        raise FileNotFoundError(f"Missing source artwork: {SRC_COMIC}")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    p1 = cv2.resize(rgb[28:494, 25:492], (500, 500), interpolation=cv2.INTER_CUBIC)
    p2 = cv2.resize(rgb[26:492, 531:994], (500, 500), interpolation=cv2.INTER_CUBIC)
    p3 = cv2.resize(rgb[529:995, 28:492], (500, 500), interpolation=cv2.INTER_CUBIC)
    p4 = cv2.resize(rgb[529:994, 529:995], (500, 500), interpolation=cv2.INTER_CUBIC)

    # --- P1: Remove "I AM DOOM!" bubble + restore clean corner ceiling lines ---
    p1 = erase_white_bubble(p1, (105, 2, 345, 190))
    fill_wall_patch(p1, (125, 0, 330, 152), sample_xy=(70, 30))
    fill_wall_patch(p1, (276, 164, 294, 182), sample_xy=(260, 160))  # tiny tail dot
    # Redraw crisp ceiling lines matching original room corner (x=227, y=91)
    ink = (42, 40, 38)
    cv2.line(p1, (118, 70), (227, 91), ink, 2, cv2.LINE_AA)
    cv2.line(p1, (227, 91), (336, 74), ink, 2, cv2.LINE_AA)
    cv2.line(p1, (227, 91), (227, 192), ink, 2, cv2.LINE_AA)

    # --- P2: Remove "RUN!" bubble (all the way to x=485) + static "BONK!" text ---
    p2 = erase_white_bubble(p2, (310, 218, 488, 346))
    fill_wall_patch(p2, (365, 68, 456, 118), sample_xy=(440, 40))

    # --- P3: Remove "you owe $5." bubble ONLY via white-component mask (preserves Badgeroff's ear 100%!) ---
    p3 = erase_white_bubble(p3, (272, 52, 468, 238))
    fill_wall_patch(p3, (356, 184, 370, 198), sample_xy=(380, 180))  # tiny 1px bubble tail speck only

    # Upscale 500x500 -> 1000x1000 with mild sharpening so black marker lines look razor-crisp at 1080p
    out: dict[str, np.ndarray] = {}
    for k, p in [("P1", p1), ("P2", p2), ("P3", p3), ("P4", p4)]:
        up = cv2.resize(p, (PW, PW), interpolation=cv2.INTER_LANCZOS4)
        blur = cv2.GaussianBlur(up, (0, 0), 1.1)
        sharp = cv2.addWeighted(up, 1.28, blur, -0.28, 0)
        out[k] = sharp
    return out


# ---------------------------------------------------------------------------
# 2. Smooth 2D Gaussian Mesh Puppet Warping (cv2.remap)
# ---------------------------------------------------------------------------

_BASE_GRID_X, _BASE_GRID_Y = np.meshgrid(np.arange(PW, dtype=np.float32), np.arange(PW, dtype=np.float32))


def apply_puppet_warps(
    img_1000: np.ndarray,
    pushes: list[tuple[float, float, float, float, float]],
    scales: list[tuple[float, float, float, float, float]] | None = None,
) -> np.ndarray:
    """Apply smooth localized 2D puppet deformations in 1000x1000 space.
    pushes: list of (cx, cy, radius, dx, dy) — moves pixels smoothly around (cx, cy) by (dx, dy).
    scales: list of (cx, cy, radius, sx, sy) — local squash & stretch around (cx, cy)!
    """
    map_x = _BASE_GRID_X.copy()
    map_y = _BASE_GRID_Y.copy()

    for cx, cy, rad, dx, dy in pushes:
        if abs(dx) < 0.05 and abs(dy) < 0.05:
            continue
        dist2 = (_BASE_GRID_X - cx) ** 2 + (_BASE_GRID_Y - cy) ** 2
        w = np.exp(-dist2 / (2.0 * (rad ** 2)))
        # Backward mapping: to push image content by (+dx, +dy), sample from (-dx, -dy)
        map_x -= dx * w
        map_y -= dy * w

    if scales:
        for cx, cy, rad, sx, sy in scales:
            if abs(sx - 1.0) < 0.002 and abs(sy - 1.0) < 0.002:
                continue
            dx_g = _BASE_GRID_X - cx
            dy_g = _BASE_GRID_Y - cy
            dist2 = dx_g ** 2 + dy_g ** 2
            w = np.exp(-dist2 / (2.0 * (rad ** 2)))
            map_x -= dx_g * (1.0 - 1.0 / sx) * w
            map_y -= dy_g * (1.0 - 1.0 / sy) * w

    return cv2.remap(img_1000, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


# ---------------------------------------------------------------------------
# 3. Pixel-Matched Hand-Inked Lip-Sync, Blinks & Live FX Overlays (1000x1000)
# ---------------------------------------------------------------------------

def overlay_p1_fx(canvas: Image.Image, t: float, amp_croc: float, f_idx: int) -> None:
    """Panel 1 (1000x1000): pulsing green portal glow, animated lightning sparks, Badgeroff blink, Croc jaw shadow."""
    draw = ImageDraw.Draw(canvas, "RGBA")
    # Portal electric sparks dancing around (790, 500)
    rng = random.Random(f_idx // 2)
    for i in range(7):
        ang = (i / 7) * math.tau + t * 3.8
        r0 = 175 + 18 * math.sin(t * 9 + i)
        x0 = 785 + math.cos(ang) * r0
        y0 = 515 + math.sin(ang) * (r0 * 1.38)
        xm = x0 + math.cos(ang + 0.35) * 26 + rng.uniform(-8, 8)
        ym = y0 + math.sin(ang + 0.35) * 26 + rng.uniform(-8, 8)
        x1 = xm + math.cos(ang - 0.25) * 26
        y1 = ym + math.sin(ang - 0.25) * 26
        if 10 < x0 < 990 and 20 < y0 < 850:
            draw.line([(x0, y0), (xm, ym), (x1, y1)], fill=(120, 255, 110, 220), width=5)

    # Crocodile glowing Doom eyes intensity pulse with voice!
    glow_a = int(70 + 165 * amp_croc)
    for ex, ey in [(650, 420), (702, 418)]:
        draw.ellipse((ex - 12, ey - 10, ex + 12, ey + 10), fill=(195, 255, 190, glow_a))

    # Badgeroff subtle unbothered blink on sofa: eyes at (160, 526) & (242, 520) in 1000x1000
    if f_idx % 85 in (32, 33, 34):
        fur = (76, 78, 82, 255)
        for ex, ey in [(160, 526), (242, 520)]:
            draw.ellipse((ex - 11, ey - 11, ex + 11, ey + 11), fill=fur)
            draw.line([(ex - 9, ey), (ex + 9, ey)], fill=(25, 25, 25, 255), width=4)


def overlay_p2_fx(canvas: Image.Image, dt_bonk: float, amp_panic: float, f_idx: int) -> None:
    """Panel 2 (1000x1000): Impact BONK! pop-text, comic stars, coffee splash droplets, Snake mouth pulse."""
    draw = ImageDraw.Draw(canvas, "RGBA")
    if -0.02 <= dt_bonk <= 0.55:
        scale_pop = min(1.18, 0.65 + (dt_bonk + 0.02) * 4.5) if dt_bonk < 0.12 else max(0.95, 1.18 - (dt_bonk - 0.12) * 0.5)
        f_sz = max(36, int(66 * scale_pop))
        font = load_comic_font(f_sz)
        # Draw crisp hand-lettered BONK! with white sticker halo (fully inside right margin)
        bx, by = 665, 128
        for ox, oy in [(-4, 0), (4, 0), (0, -4), (0, 4), (-3, -3), (3, 3)]:
            draw.text((bx + ox, by + oy), "BONK!", font=font, fill=(255, 255, 255, 245))
        draw.text((bx, by), "BONK!", font=font, fill=(220, 38, 38, 255))

    # Coffee droplets splashing out of mug around (635, 915) right after bonk
    if 0.05 <= dt_bonk <= 0.65:
        u = (dt_bonk - 0.05) / 0.60
        for ang_d, spd in [(-135, 95), (-105, 120), (-70, 110), (-40, 85)]:
            rad = math.radians(ang_d)
            px = 635 + math.cos(rad) * spd * u
            py = 905 + math.sin(rad) * spd * u + 140 * (u ** 2)
            r = max(3, int(8 * (1.0 - u * 0.6)))
            draw.ellipse((px - r, py - r, px + r, py + r), fill=(112, 68, 38, 240), outline=(28, 25, 24, 240), width=2)


def overlay_p3_badger_rig(
    canvas: Image.Image,
    p3_arr: np.ndarray,
    blink: bool,
    mouth_open: float,
) -> None:
    """Panel 3 (1000x1000): Surgical pixel-matched eye blinks & lip-synced talking mouth on close-up Badgeroff!"""
    draw = ImageDraw.Draw(canvas, "RGBA")
    sampled = p3_arr[520, 415]
    fur_col = (int(sampled[0]), int(sampled[1]), int(sampled[2]), 255)
    ink_col = (22, 22, 24, 255)

    if blink:
        for ex, ey in [(323, 493), (625, 488)]:
            draw.ellipse((ex - 32, ey - 31, ex + 32, ey + 31), fill=fur_col)
            draw.arc((ex - 23, ey - 8, ex + 23, ey + 15), start=10, end=170, fill=ink_col, width=8)

    if mouth_open > 0.035:
        # Cover static flat mouth line with exact sampled fur patch, then draw authentic hand-inked talking mouth!
        mx, my = 504, 562
        draw.ellipse((mx - 78, my - 25, mx + 76, my + 27), fill=fur_col)
        mw = 26 + 42 * mouth_open
        mh = 14 + 46 * mouth_open
        bbox = (mx - mw, my - mh * 0.32, mx + mw, my + mh * 0.92)
        draw.ellipse(bbox, fill=(32, 18, 22, 255), outline=ink_col, width=8)
        # Cute hand-drawn pink tongue curved at bottom of mouth
        tw = mw * 0.64
        draw.pieslice(
            (mx - tw, my + mh * 0.15, mx + tw, my + mh * 0.90),
            start=0,
            end=180,
            fill=(226, 98, 102, 255),
            outline=ink_col,
            width=4,
        )
        # Re-stroke outer mouth ring so tongue seam is cleanly tucked inside
        draw.ellipse(bbox, outline=ink_col, width=8)


def overlay_p4_sheepish_fx(canvas: Image.Image, t: float, amp_sheep: float, f_idx: int) -> None:
    """Panel 4 (1000x1000): Animated falling blue sweat drop on Crocodile + talking mouth + coin sparkles!"""
    draw = ImageDraw.Draw(canvas, "RGBA")
    # Animated falling sweat drops down Crocodile's temple (x=612, y=475..545 in 1000x1000)
    u = (t * 1.7) % 1.0
    sx = 614
    sy = 472 + u * 72
    alpha = int(255 * math.sin(math.pi * u))
    draw.polygon([(sx, sy - 14), (sx - 9, sy + 4), (sx + 9, sy + 4)], fill=(115, 205, 255, alpha))
    draw.ellipse((sx - 9, sy - 2, sx + 9, sy + 14), fill=(115, 205, 255, alpha), outline=(24, 24, 26, alpha), width=3)

    # Crocodile sheepish talking mouth around (455, 526) when speaking "Uh... do you take coins?"
    if amp_sheep > 0.10:
        mx, my = 458, 526
        mw = 18 + 20 * amp_sheep
        mh = 8 + 18 * amp_sheep
        draw.ellipse((mx - mw, my - mh * 0.4, mx + mw, my + mh), fill=(38, 22, 24, 255), outline=(24, 24, 26, 255), width=5)

    # Little metallic coin glint at pocket (585, 675)
    if (f_idx // 3) % 4 in (0, 1):
        gx, gy = 576, 658
        draw.line([(gx - 12, gy), (gx + 12, gy)], fill=(255, 255, 255, 235), width=4)
        draw.line([(gx, gy - 12), (gx, gy + 12)], fill=(255, 255, 255, 235), width=4)


# ---------------------------------------------------------------------------
# 4. Full-Bleed 9:16 Vertical Cinema Compositor + Kinetic Word-Pop Subtitles
# ---------------------------------------------------------------------------

def compose_vertical_9x16(
    panel_1000: np.ndarray,
    cam_zoom: float = 1.0,
    cam_dx: float = 0.0,
    cam_dy: float = 0.0,
    is_closeup_badger: bool = False,
) -> Image.Image:
    """Frame the animated scene inside a crisp gallery-grade hand-inked vertical webcomic stage (1080x1920)
    on warm textured sketchbook paper — ZERO edge stretching or barcode artifacts!"""
    # Warm textured zine paper background (#F3ECE0)
    bg = Image.new("RGB", (W, H), (243, 236, 224))
    draw = ImageDraw.Draw(bg)

    # Viewport box: 996 x 1160 centered nicely above the subtitle stage
    vw, vh = 996, 1150
    vx0, vy0 = (W - vw) // 2, 235

    # Zoom & pan inside the 1000x1000 panel cleanly
    scale_px = max(vw, vh) * cam_zoom * 1.04
    ts = int(round(scale_px))
    scaled = cv2.resize(panel_1000, (ts, ts), interpolation=cv2.INTER_LINEAR)

    cx0 = max(0, min(ts - vw, (ts - vw) // 2 - int(round(cam_dx))))
    cy0 = max(0, min(ts - vh, (ts - vh) // 2 - int(round(cam_dy))))
    crop = scaled[cy0 : cy0 + vh, cx0 : cx0 + vw]

    # Soft comic card drop shadow + crisp thick hand-inked rounded frame
    draw.rounded_rectangle((vx0 + 10, vy0 + 12, vx0 + vw + 10, vy0 + vh + 12), radius=28, fill=(26, 25, 24))
    crop_pil = Image.fromarray(crop)
    mask = Image.new("L", (vw, vh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, vw, vh), radius=24, fill=255)
    bg.paste(crop_pil, (vx0, vy0), mask)
    draw.rounded_rectangle((vx0, vy0, vx0 + vw, vy0 + vh), radius=24, outline=(24, 24, 26), width=11)

    return bg


def draw_kinetic_subtitles(
    draw: ImageDraw.ImageDraw,
    words: list[str],
    progress: float,
    accent_rgb: tuple[int, int, int],
    pop_scale: float = 1.0,
) -> None:
    """TikTok/Reels word-by-word highlighted comic caption pill in the bottom safe zone."""
    if not words:
        return
    active_idx = min(len(words) - 1, max(0, int(progress * len(words))))
    font = load_comic_font(int(58 * pop_scale))

    # Group into 1-2 balanced lines
    mid = (len(words) + 1) // 2 if len(words) >= 5 else len(words)
    lines_words = [words[:mid], words[mid:]] if len(words) >= 5 else [words]

    space_w = draw.textbbox((0, 0), " ", font=font)[2]
    line_widths: list[int] = []
    line_h = 74
    for lw in lines_words:
        w_sum = sum(draw.textbbox((0, 0), w, font=font)[2] for w in lw) + space_w * max(0, len(lw) - 1)
        line_widths.append(w_sum)

    box_w = max(line_widths) + 84
    box_h = line_h * len(lines_words) + 46
    cx, cy = W // 2, 1625
    x0, y0 = cx - box_w // 2, cy - box_h // 2
    x1, y1 = cx + box_w // 2, cy + box_h // 2

    # Crisp comic drop-shadow pill
    draw.rounded_rectangle((x0 + 8, y0 + 10, x1 + 8, y1 + 10), radius=34, fill=(22, 22, 24))
    draw.rounded_rectangle((x0, y0, x1, y1), radius=34, fill=(255, 253, 247), outline=(22, 22, 24), width=8)

    w_global = 0
    for l_i, lw in enumerate(lines_words):
        cur_x = cx - line_widths[l_i] // 2
        cur_y = y0 + 20 + l_i * line_h
        for w in lw:
            bb = draw.textbbox((0, 0), w, font=font)
            ww = bb[2] - bb[0]
            wh = bb[3] - bb[1]
            if w_global == active_idx:
                # Highlight pill behind active spoken word!
                draw.rounded_rectangle(
                    (cur_x - 10, cur_y - 4, cur_x + ww + 10, cur_y + wh + 12),
                    radius=16,
                    fill=accent_rgb,
                )
                txt_col = (22, 22, 24)
            else:
                txt_col = (38, 38, 42)
            draw.text((cur_x, cur_y), w, font=font, fill=txt_col)
            cur_x += ww + space_w
            w_global += 1


def draw_header_tag(draw: ImageDraw.ImageDraw) -> None:
    title_font = load_comic_font(48)
    sub_font = load_comic_font(30)
    draw.text((52, 118), "BADGEROFF", font=title_font, fill=(28, 27, 25))
    draw.text((W - 235, 132), "@badgeroff", font=sub_font, fill=(105, 98, 88))


# ---------------------------------------------------------------------------
# 5. Studio Audio Engine: Multi-Voice TTS + Sitcom Bass Groove + Record Scratch + Foley
# ---------------------------------------------------------------------------

VOICE_LINES = [
    ("v1_doom", "en-US-ChristopherNeural", "-20Hz", "+8%", "Kneel before me, puny mortals! For I... am DOOM!"),
    ("v2_panic", "en-US-EricNeural", "+34Hz", "+22%", "Oh sweet mother of mercy! Run for your lives!"),
    ("v3_badger", "en-US-RogerNeural", "-14Hz", "-6%", "Cool cape, bro. You still owe me five bucks for pizza."),
    ("v4_sheepish", "en-US-ChristopherNeural", "+10Hz", "+6%", "Uh... yeah, my bad. Do you take loose coins?"),
]


async def synth_all_tts(work_dir: Path) -> dict[str, Path]:
    import edge_tts

    work_dir.mkdir(parents=True, exist_ok=True)
    wav_paths: dict[str, Path] = {}
    for key, voice, pitch, rate, text in VOICE_LINES:
        mp3_path = work_dir / f"{key}.mp3"
        wav_path = work_dir / f"{key}.wav"
        comm = edge_tts.Communicate(text=text, voice=voice, pitch=pitch, rate=rate)
        await comm.save(str(mp3_path))
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(mp3_path),
                "-af", "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB,areverse",
                "-ac", "1", "-ar", str(SAMPLE_RATE), "-sample_fmt", "s16",
                str(wav_path),
            ],
            check=True,
        )
        wav_paths[key] = wav_path
    return wav_paths


def load_wav_float(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def synth_sitcom_music_bed(total_sec: float, cut_start: float, cut_end: float) -> np.ndarray:
    """Quirky plucked upright-bass + brush hi-hat comedic groove that STOPS dead during Badgeroff's blink!"""
    n = int(math.ceil(total_sec * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    out = np.zeros(n, dtype=np.float32)

    # Bouncy 124 BPM quirky minor-pentatonic walking bassline (C2 - Eb2 - F2 - Gb2 - G2)
    beat_dur = 60.0 / 124.0
    notes_hz = [130.81, 155.56, 174.61, 185.00, 196.00, 174.61, 155.56, 98.00]
    num_beats = int(total_sec / (beat_dur * 0.5)) + 2
    rng = np.random.default_rng(19)

    for b in range(num_beats):
        bt = b * (beat_dur * 0.5)
        if cut_start - 0.04 <= bt < cut_end:
            continue  # DEAD SILENCE during Badgeroff's blank stare!
        i0 = int(bt * SAMPLE_RATE)
        dur_n = int(min(beat_dur * 0.48, total_sec - bt) * SAMPLE_RATE)
        if dur_n <= 0 or i0 >= n:
            continue
        i1 = min(n, i0 + dur_n)
        lt = np.arange(i1 - i0, dtype=np.float32) / SAMPLE_RATE
        freq = notes_hz[b % len(notes_hz)]
        # Warm plucked upright bass (fundamental + 2nd & 3rd harmonics with fast wood decay)
        env = np.exp(-lt * 8.5) * (1.0 - np.exp(-lt * 180.0))
        note = (0.68 * np.sin(math.tau * freq * lt) + 0.24 * np.sin(math.tau * freq * 2 * lt) + 0.08 * np.sin(math.tau * freq * 3 * lt)) * env
        out[i0:i1] += note * 0.14

        # Soft brush hi-hat tick on off-beats
        if b % 2 == 1:
            hat_len = min(i1 - i0, int(0.045 * SAMPLE_RATE))
            ht = np.arange(hat_len, dtype=np.float32) / SAMPLE_RATE
            hat = rng.normal(0, 1, hat_len).astype(np.float32) * np.exp(-ht * 85.0) * 0.035
            out[i0 : i0 + hat_len] += hat

    return out


def sfx_record_scratch() -> np.ndarray:
    """Classic comedic vinyl record scratch ('krrrrt!') right when cutting to Badgeroff's deadpan face."""
    dur = 0.24
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    rng = np.random.default_rng(99)
    # Rapid downward pitch chirp + vinyl friction grit
    phase = 2.0 * math.pi * (1350.0 * t - 2400.0 * (t ** 2))
    env = np.sin(math.pi * (t / dur)) ** 0.5
    grit = rng.normal(0, 0.25, n).astype(np.float32)
    return (0.72 * np.sin(phase) + 0.35 * np.sign(np.sin(phase * 1.7)) + grit) * env * 0.34


def sfx_portal_surge() -> np.ndarray:
    dur = 1.15
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    rng = np.random.default_rng(11)
    env = np.sin(math.pi * (t / dur)) ** 0.7
    sub = np.sin(math.tau * (58.0 + 95.0 * (t / dur)) * t)
    shimmer = np.sin(math.tau * (220.0 + 45.0 * np.sin(t * 18.0)) * t)
    crackle = rng.normal(0, 1, n).astype(np.float32) * (rng.random(n) > 0.92)
    return (0.55 * sub + 0.30 * shimmer + 0.22 * crackle) * env * 0.38


def sfx_cartoon_bonk() -> np.ndarray:
    dur = 0.52
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    # Punchy hollow coconut/lamp hit + comic spring wobble tail!
    hit_env = np.exp(-t * 16.0)
    f_drop = 480.0 - 150.0 * np.minimum(1.0, t * 12.0)
    hit = (0.70 * np.sin(math.tau * f_drop * t) + 0.45 * np.sin(math.tau * 865.0 * t)) * hit_env
    boing_env = np.exp(-t * 5.5) * (t > 0.04)
    boing = np.sin(math.tau * (235.0 + 38.0 * np.sin(math.tau * 17.0 * t)) * t) * boing_env * 0.35
    return (hit + boing) * 0.68


def sfx_mug_clatter() -> np.ndarray:
    dur = 0.28
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    rng = np.random.default_rng(55)
    env = np.exp(-t * 19.0)
    ring = np.sin(math.tau * 1420.0 * t) + 0.6 * np.sin(math.tau * 2190.0 * t)
    noise = rng.normal(0, 0.5, n).astype(np.float32) * np.exp(-t * 35.0)
    return (0.55 * ring * env + noise) * 0.28


def sfx_cricket() -> np.ndarray:
    dur = 0.24
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    pulses = np.maximum(0.0, np.sin(math.tau * 26.0 * t))
    env = np.sin(math.pi * (t / dur)) * pulses
    return np.sin(math.tau * 4250.0 * t) * env * 0.16


def sfx_blink() -> np.ndarray:
    dur = 0.055
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    return np.sin(math.tau * (980.0 - 480.0 * (t / dur)) * t) * np.exp(-t * 65.0) * 0.24


def sfx_paper_whip() -> np.ndarray:
    dur = 0.14
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    rng = np.random.default_rng(71)
    env = np.sin(math.pi * (t / dur)) ** 1.4
    whoosh = np.sin(math.tau * (260.0 + 520.0 * (t / dur)) * t)
    snap = rng.normal(0, 1, n).astype(np.float32) * np.exp(-((t - 0.08) ** 2) / 0.0005)
    return (0.45 * whoosh * env + 0.55 * snap) * 0.32


def sfx_coins() -> np.ndarray:
    dur = 0.65
    n = int(dur * SAMPLE_RATE)
    out = np.zeros(n, dtype=np.float32)
    for delay, f0 in [(0.0, 2680.0), (0.13, 3180.0), (0.28, 2890.0), (0.43, 3420.0)]:
        i0 = int(delay * SAMPLE_RATE)
        ln = min(n - i0, int(0.22 * SAMPLE_RATE))
        if ln <= 0:
            continue
        t = np.arange(ln, dtype=np.float32) / SAMPLE_RATE
        ping = (0.65 * np.sin(math.tau * f0 * t) + 0.35 * np.sin(math.tau * (f0 * 1.48) * t)) * np.exp(-t * 20.0)
        out[i0 : i0 + ln] += ping * 0.22
    return out


def mix_into(master: np.ndarray, clip: np.ndarray, start_sec: float, gain: float = 1.0) -> None:
    i0 = int(round(start_sec * SAMPLE_RATE))
    if i0 < 0:
        clip = clip[-i0:]
        i0 = 0
    i1 = min(len(master), i0 + len(clip))
    if i1 > i0:
        master[i0:i1] += clip[: i1 - i0] * gain


def frame_rms_envelope(clip: np.ndarray, start_sec: float, total_frames: int) -> list[float]:
    spf = SAMPLE_RATE / FPS
    raw = [0.0] * total_frames
    f0 = int(round(start_sec * FPS))
    n_frames = int(math.ceil(len(clip) / spf))
    for i in range(n_frames):
        s0 = int(i * spf)
        s1 = min(len(clip), int((i + 1) * spf))
        if s1 > s0 and 0 <= f0 + i < total_frames:
            rms = float(np.sqrt(np.mean(clip[s0:s1] ** 2)))
            raw[f0 + i] = min(1.0, rms * 5.4)
    # Light 3-frame smoothing so mouth open/close glides naturally at 30fps without 1-frame flicker
    out = [0.0] * total_frames
    for k in range(total_frames):
        vals = [raw[j] for j in (k - 1, k, k + 1) if 0 <= j < total_frames]
        out[k] = sum(vals) / len(vals)
    return out


# ---------------------------------------------------------------------------
# 6. Master Timeline & Per-Frame Scene Director
# ---------------------------------------------------------------------------

def build_show(wav_paths: dict[str, Path]) -> dict:
    v1 = load_wav_float(wav_paths["v1_doom"])
    v2 = load_wav_float(wav_paths["v2_panic"])
    v3 = load_wav_float(wav_paths["v3_badger"])
    v4 = load_wav_float(wav_paths["v4_sheepish"])

    d1, d2, d3, d4 = len(v1) / SAMPLE_RATE, len(v2) / SAMPLE_RATE, len(v3) / SAMPLE_RATE, len(v4) / SAMPLE_RATE

    # Tight, zero-dead-air ~14.6s sitcom edit!
    t_v1 = 0.22
    t_s1_end = t_v1 + d1 + 0.18

    t_s2_start = t_s1_end
    t_bonk = t_s2_start + 0.14
    t_v2 = t_s2_start + 0.24
    t_s2_end = max(t_v2 + d2 + 0.18, t_s2_start + 2.25)

    t_s3_start = t_s2_end
    # Record-scratch into 0.95s of pure awkward cricket double-blink silence!
    t_whip = t_s3_start + 0.86
    t_v3 = t_s3_start + 0.96
    t_s3_end = t_v3 + d3 + 0.22

    t_s4_start = t_s3_end
    t_v4 = t_s4_start + 0.22
    t_total = t_v4 + d4 + 0.48

    total_frames = int(math.ceil(t_total * FPS))
    master = synth_sitcom_music_bed(t_total, cut_start=t_s3_start, cut_end=t_s4_start)

    # Layer voices cleanly forward in the mix
    mix_into(master, v1, t_v1, gain=0.95)
    mix_into(master, v2, t_v2, gain=0.92)
    mix_into(master, v3, t_v3, gain=1.02)
    mix_into(master, v4, t_v4, gain=0.95)

    # Layer studio SFX
    mix_into(master, sfx_portal_surge(), 0.0, gain=0.85)
    mix_into(master, sfx_cartoon_bonk(), t_bonk, gain=0.95)
    mix_into(master, sfx_mug_clatter(), t_bonk + 0.26, gain=0.85)
    mix_into(master, sfx_record_scratch(), t_s3_start - 0.04, gain=0.82)
    mix_into(master, sfx_cricket(), t_s3_start + 0.20, gain=0.95)
    mix_into(master, sfx_cricket(), t_s3_start + 0.56, gain=0.95)
    mix_into(master, sfx_blink(), t_s3_start + 0.24, gain=0.90)
    mix_into(master, sfx_blink(), t_s3_start + 0.60, gain=0.90)
    mix_into(master, sfx_paper_whip(), t_whip, gain=0.95)
    mix_into(master, sfx_coins(), t_s4_start + 0.08, gain=0.95)

    # Soft limiter so audio is loud, punchy, and never clips
    peak = float(np.max(np.abs(master)))
    if peak > 0.96:
        master *= 0.96 / peak
    pcm16 = (np.clip(master, -1.0, 1.0) * 32767.0).astype(np.int16)

    master_wav = WORK_DIR / "master_v2.wav"
    with wave.open(str(master_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm16.tobytes())

    return {
        "total_sec": t_total,
        "total_frames": total_frames,
        "master_wav": master_wav,
        "t_s1_end": t_s1_end,
        "t_s2_end": t_s2_end,
        "t_s3_end": t_s3_end,
        "t_bonk": t_bonk,
        "t_whip": t_whip,
        "t_v1": (t_v1, d1),
        "t_v2": (t_v2, d2),
        "t_v3": (t_v3, d3),
        "t_v4": (t_v4, d4),
        "env1": frame_rms_envelope(v1, t_v1, total_frames),
        "env2": frame_rms_envelope(v2, t_v2, total_frames),
        "env3": frame_rms_envelope(v3, t_v3, total_frames),
        "env4": frame_rms_envelope(v4, t_v4, total_frames),
    }


def render_v2_frame(f_idx: int, panels: dict[str, np.ndarray], sh: dict) -> Image.Image:
    t = f_idx / FPS
    rng = random.Random(f_idx)

    # Gentle organic handheld camera drift
    drift_x = 7.0 * math.sin(t * 1.9)
    drift_y = 6.0 * math.cos(t * 1.5)

    if t < sh["t_s1_end"]:
        # ==================== SHOT 1: DOOM PORTAL ENTRANCE ====================
        u = t / max(0.01, sh["t_s1_end"])
        amp = sh["env1"][f_idx]
        # Crocodile lunges forward out of portal in first 0.35s + jaw & chest bounce with voice!
        entry = max(0.0, 1.0 - t / 0.35)
        arm_wave = math.sin(t * 13.0) * (10.0 + 12.0 * amp)
        pushes = [
            (710, 580, 195, -55.0 * entry, 8.0 * entry - 10.0 * amp),      # Crocodile lunges out of portal!
            (635, 492, 52, 0.0, 22.0 * amp),                               # Crocodile lower jaw drops on syllables!
            (545, 500, 55, 0.0, -arm_wave),                                # Left villain arm waves
            (855, 488, 55, 0.0, arm_wave),                                 # Right villain arm waves
            (395, 395, 70, -8.0 * math.sin(t * 5.0), 0.0),                 # Giraffe startled lean-back
            (390, 900, 85, 14.0 * math.sin(t * 7.0), 0.0),                 # Snake slither on floor
        ]
        scales = [
            (710, 590, 185, 1.0 - 0.03 * amp, 1.0 + 0.05 * amp),           # Crocodile voice squash-stretch
            (795, 510, 220, 1.0 + 0.035 * math.sin(t * 9.0), 1.0 + 0.025 * math.cos(t * 8.0)),  # Swirling portal pulse
            (185, 620, 130, 1.0, 1.0 + 0.012 * math.sin(t * 3.0)),         # Badgeroff calm breathing
        ]
        warped = apply_puppet_warps(panels["P1"], pushes, scales)
        pil_p = Image.fromarray(warped)
        overlay_p1_fx(pil_p, t, amp, f_idx)

        shake_x = rng.uniform(-8, 8) if amp > 0.55 else 0.0
        shake_y = rng.uniform(-7, 7) if amp > 0.55 else 0.0
        zoom = 1.02 + 0.06 * u + 0.015 * amp
        frame = compose_vertical_9x16(np.array(pil_p), cam_zoom=zoom, cam_dx=drift_x + shake_x, cam_dy=drift_y + shake_y)
        draw = ImageDraw.Draw(frame)
        v_t0, v_d = sh["t_v1"]
        if t >= v_t0:
            prog = min(1.0, (t - v_t0) / max(0.1, v_d))
            draw_kinetic_subtitles(draw, ["KNEEL", "MORTALS!", "FOR", "I", "AM", "DOOM!"], prog, (132, 242, 125))

    elif t < sh["t_s2_end"]:
        # ==================== SHOT 2: GIRAFFE BONKS SWINGING LAMP ====================
        dt_b = t - sh["t_bonk"]
        amp = sh["env2"][f_idx]
        if dt_b < 0:
            giraffe_dy = 52.0 * (abs(dt_b) / 0.14)  # Crouched down before springing up!
            lamp_dx = 0.0
        else:
            giraffe_dy = -16.0 * math.exp(-dt_b * 7.0) * math.cos(dt_b * 18.0)
            lamp_dx = 46.0 * math.exp(-dt_b * 2.4) * math.sin(dt_b * 15.0)

        pushes = [
            (600, 520, 210, 0.0, giraffe_dy),                              # Giraffe launches upward into lamp!
            (610, 185, 115, lamp_dx, -abs(lamp_dx) * 0.22),                # Ceiling lamp swings like a pendulum!
            (795, 810, 110, 18.0 * math.sin(t * 16.0), -12.0 * amp),       # Panicking Snake thrashing!
            (780, 755, 38, 0.0, 16.0 * amp),                               # Snake yelling jaw open
            (635, 915, 65, 18.0 * max(0.0, min(1.0, dt_b * 3)), 10.0 * max(0.0, min(1.0, dt_b * 3))),  # Spilling mug
        ]
        scales = [
            (650, 290, 95, 1.0 + (0.08 if 0 <= dt_b < 0.15 else 0.0), 1.0 - (0.09 if 0 <= dt_b < 0.15 else 0.0)),  # Head squash on BONK!
        ]
        warped = apply_puppet_warps(panels["P2"], pushes, scales)
        pil_p = Image.fromarray(warped)
        overlay_p2_fx(pil_p, dt_b, amp, f_idx)

        impact = 1.0 if -0.02 <= dt_b <= 0.16 else 0.0
        shake_x = rng.uniform(-20, 20) * impact
        shake_y = rng.uniform(-20, 20) * impact
        zoom = 1.04 + (0.06 if 0 <= dt_b <= 0.25 else 0.02)
        frame = compose_vertical_9x16(np.array(pil_p), cam_zoom=zoom, cam_dx=drift_x + shake_x, cam_dy=drift_y + shake_y)
        draw = ImageDraw.Draw(frame)
        v_t0, v_d = sh["t_v2"]
        if t >= v_t0:
            prog = min(1.0, (t - v_t0) / max(0.1, v_d))
            draw_kinetic_subtitles(draw, ["SWEET", "MERCY!", "RUN", "FOR", "YOUR", "LIVES!"], prog, (255, 214, 92))

    elif t < sh["t_s3_end"]:
        # ==================== SHOT 3: RECORD-SCRATCH DEADPAN BADGEROFF ====================
        dt3 = t - sh["t_s2_end"]
        amp = sh["env3"][f_idx]
        is_blink = (0.22 <= dt3 <= 0.31) or (0.58 <= dt3 <= 0.67)

        # Receipt arm stays lowered during the awkward silence, then WHIPS up with elastic overshoot at t_whip!
        dt_w = t - sh["t_whip"]
        if dt_w < 0:
            arm_dy = 115.0  # Lowered out of focus during silence
            arm_dx = -25.0
        else:
            # Damped spring overshoot!
            arm_dy = -26.0 * math.exp(-dt_w * 9.0) * math.cos(dt_w * 22.0)
            arm_dx = 10.0 * math.exp(-dt_w * 9.0) * math.sin(dt_w * 22.0)

        pushes = [
            (785, 695, 165, arm_dx, arm_dy),                               # Receipt + stubby arm whip-up!
            (504, 625, 95, 0.0, 18.0 * amp),                               # Badgeroff chin drops naturally with speech
        ]
        scales = [
            (450, 620, 310, 1.0 - 0.015 * amp, 1.0 + 0.028 * amp),         # Subtle talking head/body bounce
        ]
        warped = apply_puppet_warps(panels["P3"], pushes, scales)
        pil_p = Image.fromarray(warped)
        overlay_p3_badger_rig(pil_p, panels["P3"], blink=is_blink, mouth_open=amp)

        # Slow dramatic push-in zoom during the awkward silence!
        zoom = 1.02 + min(0.10, dt3 * 0.028)
        frame = compose_vertical_9x16(np.array(pil_p), cam_zoom=zoom, cam_dx=drift_x * 0.4, cam_dy=drift_y * 0.4, is_closeup_badger=True)
        draw = ImageDraw.Draw(frame)
        v_t0, v_d = sh["t_v3"]
        if t >= v_t0:
            prog = min(1.0, (t - v_t0) / max(0.1, v_d))
            draw_kinetic_subtitles(draw, ["Cool", "cape,", "bro.", "You", "still", "owe", "me", "$5", "for", "pizza."], prog, (255, 232, 102))

    else:
        # ==================== SHOT 4: SHEEPISH DOOM DIGS FOR COINS ====================
        dt4 = t - sh["t_s3_end"]
        amp = sh["env4"][f_idx]
        # Crocodile shivers nervously + hand digs rapidly inside coin pocket at (585, 685)!
        dig_x = 14.0 * math.sin(t * 24.0)
        dig_y = 12.0 * math.cos(t * 24.0)
        pushes = [
            (585, 680, 62, dig_x, dig_y),                                  # Hand rummaging for coins in pocket!
            (535, 430, 85, 4.0 * math.sin(t * 20.0), 8.0 * amp),           # Nervous shivering Crocodile head
            (324, 608, 45, 0.0, -5.0 * math.sin(t * 4.0)),                 # Badgeroff waving the $5 receipt slightly
            (760, 320, 95, 6.0 * math.sin(t * 3.0), 0.0),                  # Giraffe leaning in watching
        ]
        scales = [
            (550, 620, 175, 1.0 - 0.02 * amp, 1.0 + 0.035 * amp),
        ]
        warped = apply_puppet_warps(panels["P4"], pushes, scales)
        pil_p = Image.fromarray(warped)
        overlay_p4_sheepish_fx(pil_p, dt4, amp, f_idx)

        zoom = 1.03 + min(0.05, dt4 * 0.02)
        frame = compose_vertical_9x16(np.array(pil_p), cam_zoom=zoom, cam_dx=drift_x * 0.6, cam_dy=drift_y * 0.6)
        draw = ImageDraw.Draw(frame)
        v_t0, v_d = sh["t_v4"]
        if t >= v_t0:
            prog = min(1.0, (t - v_t0) / max(0.1, v_d))
            draw_kinetic_subtitles(draw, ["Uh...", "my", "bad.", "Do", "you", "take", "coins?"], prog, (165, 238, 155))

    draw_header_tag(draw)
    return frame


def main() -> int:
    parser = argparse.ArgumentParser(description="Render v2 Studio 2D Cartoon Short on real 10/10 artwork.")
    parser.add_argument("--preview-only", action="store_true", help="Save 4 QA keyframe PNGs only")
    args = parser.parse_args()

    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)

    print("1/4 Extracting & inpainting clean 10/10 hand-drawn panels...")
    panels = prepare_clean_panels()

    print("2/4 Composing sitcom bass groove, record-scratch, foley SFX & 4 voices...")
    wav_paths = asyncio.run(synth_all_tts(WORK_DIR))
    sh = build_show(wav_paths)
    print(f"    Timeline locked: {sh['total_sec']:.2f}s ({sh['total_frames']} frames @ {FPS}fps)")

    if args.preview_only:
        checks = [
            ("v2_shot1_portal.png", sh["t_v1"][0] + 0.55),
            ("v2_shot2_bonk.png", sh["t_bonk"] + 0.06),
            ("v2_shot3_blink.png", sh["t_s2_end"] + 0.25),
            ("v2_shot3_talk.png", sh["t_v3"][0] + 0.65),
            ("v2_shot4_coins.png", sh["t_v4"][0] + 0.45),
        ]
        for fname, ts in checks:
            fi = min(sh["total_frames"] - 1, max(0, int(round(ts * FPS))))
            im = render_v2_frame(fi, panels, sh)
            out_p = OUT_DIR / fname
            im.save(out_p)
            print("    QA PREVIEW:", out_p.relative_to(ROOT))
        return 0

    print(f"3/4 Rendering {sh['total_frames']} 2.5D puppet frames ({W}x{H}) -> FFmpeg H.264...")
    out_mp4 = VIDEOS_DIR / "final.mp4"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(sh["master_wav"]),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "19",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for fi in range(sh["total_frames"]):
        im = render_v2_frame(fi, panels, sh)
        proc.stdin.write(im.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg failed with code {rc}")

    render_v2_frame(int((sh["t_v1"][0] + 0.5) * FPS), panels, sh).save(OUT_DIR / "cover.jpg", quality=93)
    shutil.rmtree(WORK_DIR, ignore_errors=True)
    for p in OUT_DIR.glob("v2_shot*.png"):
        p.unlink(missing_ok=True)
    (OUT_DIR / "_debug_grid.jpg").unlink(missing_ok=True)

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"4/4 DONE! Saved {out_mp4.relative_to(ROOT)} ({sh['total_sec']:.2f}s, {size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
