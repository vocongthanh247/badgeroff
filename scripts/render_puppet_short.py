#!/usr/bin/env python3
"""Badgeroff 2D Ugly-Cute Puppet Animation Renderer (1080x1920, 30fps).

Produces a genuine 2D animated cartoon short (Berd / Poorly Drawn Lines / Nutshell Animations style)
with:
  - Hand-drawn felt-tip marker splines + 7.5Hz 2D animation 'line boil'
  - Articulated multi-part 2D rigs for Badgeroff, Crocodile (Doctor Doom), Giraffe, and Snake
  - Multi-voice character acting (edge-tts) + real 30fps PCM waveform amplitude lip-sync & squash-stretch
  - Physics props (swinging ceiling lamp on BONK!, billowing cape, swirling portal, tossing coffee mug, sweat drops)
  - Synthesized sitcom sound effects (portal surge, metallic BONK, cricket chirps during deadpan blink, coin clinks)
  - Snappy sitcom hard cuts (Wide -> Action Panic -> Extreme Deadpan Close-up -> Sheepish Punchline)

Usage:
  .venv/bin/python3 scripts/render_puppet_short.py --preview-only
  .venv/bin/python3 scripts/render_puppet_short.py
"""

from __future__ import annotations

import argparse
import array
import asyncio
import math
import random
import shutil
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "posts" / "shorts" / "002-doctor-doom-five-bucks"
WORK_DIR = OUT_DIR / "_work"
VIDEOS_DIR = OUT_DIR / "videos"

W, H = 1080, 1920
FPS = 30
SAMPLE_RATE = 44100

# Palette (matches 030 TRUE UGLY-CUTE marker comic)
C_INK = (24, 24, 26)
C_WALL = (245, 239, 226)
C_FLOOR = (219, 198, 168)
C_SOFA = (250, 248, 244)
C_SOFA_SHADE = (228, 223, 214)
C_BADGER = (54, 56, 60)
C_BADGER_WHITE = (248, 246, 240)
C_CROC = (74, 136, 72)
C_CROC_BELLY = (142, 191, 118)
C_CAPE = (44, 96, 50)
C_FOIL = (202, 211, 220)
C_FOIL_DARK = (152, 163, 175)
C_GIRAFFE = (244, 196, 74)
C_GIRAFFE_SPOT = (158, 96, 44)
C_SNAKE = (110, 158, 68)
C_PORTAL_OUTER = (94, 232, 92)
C_PORTAL_INNER = (188, 255, 166)
C_TONGUE = (224, 92, 96)
C_WHITE = (255, 255, 255)
C_YELLOW = (255, 230, 85)
C_SWEAT = (110, 195, 255)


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
# Hand-Drawn Wobbly Marker Geometry Helpers
# ---------------------------------------------------------------------------

def boil_rng(boil_id: int, tag: int) -> random.Random:
    return random.Random(boil_id * 9973 + tag * 131)


def catmull_rom_closed(pts: list[tuple[float, float]], subdiv: int = 8) -> list[tuple[float, float]]:
    n = len(pts)
    if n < 3:
        return pts
    out: list[tuple[float, float]] = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        for s in range(subdiv):
            t = s / subdiv
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def jitter_pts(
    pts: list[tuple[float, float]],
    boil_id: int,
    tag: int,
    amp: float = 2.6,
) -> list[tuple[float, float]]:
    rng = boil_rng(boil_id, tag)
    return [(x + rng.uniform(-amp, amp), y + rng.uniform(-amp, amp)) for x, y in pts]


def draw_marker_stroke(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    width: int = 11,
    color: tuple[int, int, int] = C_INK,
    closed: bool = False,
) -> None:
    if len(pts) < 2:
        return
    seq = pts + [pts[0]] if closed else pts
    draw.line(seq, fill=color, width=width, joint="curve")
    r = width // 2
    for x, y in (pts if closed else [pts[0], pts[-1]]):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def draw_blob(
    draw: ImageDraw.ImageDraw,
    ctrl_pts: list[tuple[float, float]],
    fill: tuple[int, int, int] | None,
    boil_id: int,
    tag: int,
    width: int = 11,
    wobble: float = 2.6,
    outline: tuple[int, int, int] | None = C_INK,
) -> list[tuple[float, float]]:
    jpts = jitter_pts(ctrl_pts, boil_id, tag, amp=wobble)
    poly = catmull_rom_closed(jpts, subdiv=7)
    if fill is not None:
        draw.polygon(poly, fill=fill)
    if outline is not None and width > 0:
        draw_marker_stroke(draw, poly, width=width, color=outline, closed=True)
    return poly


def draw_wobbly_line(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    boil_id: int,
    tag: int,
    width: int = 10,
    wobble: float = 2.4,
    color: tuple[int, int, int] = C_INK,
    steps: int = 5,
) -> None:
    rng = boil_rng(boil_id, tag)
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        x = p0[0] + (p1[0] - p0[0]) * t
        y = p0[1] + (p1[1] - p0[1]) * t
        if 0 < i < steps:
            x += rng.uniform(-wobble, wobble)
            y += rng.uniform(-wobble, wobble)
        pts.append((x, y))
    draw_marker_stroke(draw, pts, width=width, color=color, closed=False)


# ---------------------------------------------------------------------------
# Background Props & Physics Set
# ---------------------------------------------------------------------------

def draw_living_room(
    draw: ImageDraw.ImageDraw,
    boil_id: int,
    t_global: float,
    portal_scale: float = 1.0,
    lamp_angle: float = 0.0,
    frame_tilt: float = 0.0,
    zoom_badger: bool = False,
    spilled_mug: bool = False,
) -> None:
    draw.rectangle((0, 0, W, H), fill=C_WALL)
    if zoom_badger:
        # Cozy closeup background: wall + hint of framed art edge & sofa back
        draw.rectangle((0, 1340, W, H), fill=C_SOFA)
        draw_wobbly_line(draw, (0, 1340), (W, 1345), boil_id, 10, width=12)
        return

    floor_y = 1360
    draw.rectangle((0, floor_y, W, H), fill=C_FLOOR)
    draw_wobbly_line(draw, (0, floor_y), (W, floor_y), boil_id, 11, width=11)

    # Crooked framed cactus picture on left wall
    cx, cy = 155, 590
    ang = math.radians(frame_tilt)
    ca, sa = math.cos(ang), math.sin(ang)

    def rot(px: float, py: float) -> tuple[float, float]:
        dx, dy = px - cx, py - cy
        return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)

    # Nail & hanging string
    nail = (cx, cy - 155)
    c_tl, c_tr, c_br, c_bl = rot(cx - 105, cy - 110), rot(cx + 105, cy - 110), rot(cx + 105, cy + 110), rot(cx - 105, cy + 110)
    draw_wobbly_line(draw, nail, c_tl, boil_id, 12, width=5)
    draw_wobbly_line(draw, nail, c_tr, boil_id, 13, width=5)
    draw.ellipse((nail[0] - 6, nail[1] - 6, nail[0] + 6, nail[1] + 6), fill=C_INK)
    draw.polygon([c_tl, c_tr, c_br, c_bl], fill=C_WHITE)
    draw_marker_stroke(draw, [c_tl, c_tr, c_br, c_bl], width=9, closed=True)
    # Tiny doodle desert hill + sun inside frame
    draw_wobbly_line(draw, rot(cx - 85, cy + 45), rot(cx + 85, cy + 35), boil_id, 14, width=6)
    sun = rot(cx - 45, cy - 55)
    draw.ellipse((sun[0] - 22, sun[1] - 22, sun[0] + 22, sun[1] + 22), outline=C_INK, width=5)

    # Swirling green magic portal on right wall
    if portal_scale > 0.05:
        px, py = 860, 960
        rx, ry = 195 * portal_scale, 355 * portal_scale
        for ring_i, (col, sc) in enumerate([(C_PORTAL_OUTER, 1.0), ((135, 245, 122), 0.78), (C_PORTAL_INNER, 0.52)]):
            pts = []
            for k in range(18):
                a = (k / 18) * math.tau + t_global * (2.6 if ring_i % 2 == 0 else -3.2)
                wob = 1.0 + 0.09 * math.sin(k * 3 + t_global * 9.0)
                pts.append((px + math.cos(a) * rx * sc * wob, py + math.sin(a) * ry * sc * wob))
            draw.polygon(pts, fill=col)
            if ring_i == 0:
                draw_marker_stroke(draw, pts, width=9, color=(38, 145, 42), closed=True)
        # Electric sparks around portal
        for s_i in range(6):
            sa_ang = (s_i / 6) * math.tau + t_global * 2.1
            sx = px + math.cos(sa_ang) * (rx + 36)
            sy = py + math.sin(sa_ang) * (ry + 36)
            draw_wobbly_line(draw, (sx, sy), (sx + math.cos(sa_ang) * 28, sy + math.sin(sa_ang) * 28), boil_id, 30 + s_i, width=6, color=(52, 185, 58))

    # Hanging ceiling pendant lamp (swings with lamp_angle)
    anchor_x, anchor_y = 560, 140
    cord_len = 230
    lx = anchor_x + math.sin(lamp_angle) * cord_len
    ly = anchor_y + math.cos(lamp_angle) * cord_len
    draw.ellipse((anchor_x - 28, anchor_y - 12, anchor_x + 28, anchor_y + 12), fill=C_SOFA, outline=C_INK, width=8)
    draw_wobbly_line(draw, (anchor_x, anchor_y + 6), (lx, ly), boil_id, 20, width=8)
    # Lamp dome rotated slightly with swing
    dome = [
        (lx - 95, ly + 72),
        (lx - 55, ly + 10),
        (lx + 55, ly + 10),
        (lx + 95, ly + 72),
    ]
    draw.polygon(dome, fill=C_WHITE)
    draw_marker_stroke(draw, dome, width=9, closed=True)

    # Cozy white sofa on left
    sofa_back = [(20, 910), (380, 910), (390, 1260), (20, 1260)]
    draw_blob(draw, sofa_back, C_SOFA, boil_id, 21, width=10, wobble=2.0)
    sofa_seat = [(20, 1175), (430, 1175), (430, 1385), (20, 1385)]
    draw_blob(draw, sofa_seat, C_SOFA_SHADE, boil_id, 22, width=10, wobble=2.0)
    sofa_arm = [(350, 1055), (445, 1055), (445, 1385), (350, 1385)]
    draw_blob(draw, sofa_arm, C_SOFA, boil_id, 23, width=10, wobble=2.0)

    # Messy newspaper & spilled mug on floor
    paper = [(280, 1525), (455, 1500), (495, 1575), (310, 1600)]
    draw.polygon(paper, fill=C_WHITE)
    draw_marker_stroke(draw, paper, width=7, closed=True)
    draw_wobbly_line(draw, (320, 1545), (440, 1530), boil_id, 24, width=4)
    draw_wobbly_line(draw, (330, 1568), (450, 1554), boil_id, 25, width=4)

    if spilled_mug:
        puddle = [(540, 1500), (630, 1492), (660, 1530), (575, 1546), (520, 1526)]
        draw_blob(draw, puddle, (125, 82, 48), boil_id, 26, width=6, wobble=2.5)
        mug_box = [(625, 1465), (685, 1475), (675, 1528), (615, 1518)]
        draw.polygon(mug_box, fill=C_WHITE)
        draw_marker_stroke(draw, mug_box, width=7, closed=True)


# ---------------------------------------------------------------------------
# Articulated 2D TRUE UGLY-CUTE Character Rigs
# ---------------------------------------------------------------------------

def draw_badgeroff(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    scale: float,
    boil_id: int,
    mouth_open: float = 0.0,
    blink: bool = False,
    holding_receipt: bool = False,
    sitting: bool = True,
) -> None:
    # Squash & stretch from voice amplitude
    sy = scale * (1.0 + 0.035 * mouth_open)
    sx = scale * (1.0 - 0.018 * mouth_open)

    def pt(dx: float, dy: float) -> tuple[float, float]:
        return (x + dx * sx, y + dy * sy)

    # Jagged messy white dorsal fur stripe along back/crown (seamless spiky tufts)
    fur_pts = [
        pt(-92, 92),
        pt(-118, 35),
        pt(-102, -18),
        pt(-120, -65),
        pt(-98, -112),
        pt(-108, -150),
        pt(-62, -168),
        pt(-38, -188),
        pt(-12, -168),
        pt(8, -190),
        pt(30, -168),
        pt(52, -184),
        pt(68, -155),
        pt(30, -115),
        pt(-45, 85),
    ]
    draw_blob(draw, fur_pts, C_BADGER_WHITE, boil_id, 101, width=max(9, int(10 * min(scale, 1.5))), wobble=1.8)

    # Stubby legs (when sitting on sofa, dangle down)
    if sitting and scale < 2.2:
        for lx_off, tag_i in [(-46, 102), (42, 103)]:
            p_top = pt(lx_off, 120)
            p_bot = pt(lx_off + (6 if lx_off > 0 else -6), 198)
            draw_wobbly_line(draw, p_top, p_bot, boil_id, tag_i, width=int(15 * scale))
            draw_wobbly_line(draw, p_bot, (p_bot[0] + 18 * scale, p_bot[1] + 6 * scale), boil_id, tag_i + 10, width=int(12 * scale))

    # Lumpy potato-blob charcoal body + fused head
    body_pts = [
        pt(-86, -135),
        pt(-35, -166),
        pt(38, -164),
        pt(88, -128),
        pt(112, -45),
        pt(118, 65),
        pt(96, 132),
        pt(25, 146),
        pt(-55, 142),
        pt(-102, 96),
        pt(-104, -22),
    ]
    draw_blob(draw, body_pts, C_BADGER, boil_id, 104, width=max(10, int(10 * min(scale, 1.5))), wobble=2.4)

    # White forehead wedge stripe (seamlessly connects into top spiky fur)
    crown_pts = [
        pt(-56, -166),
        pt(0, -172),
        pt(52, -162),
        pt(30, -120),
        pt(6, -96),
        pt(-24, -120),
    ]
    draw.polygon(crown_pts, fill=C_BADGER_WHITE)

    # Tiny round ears
    for ex, ey, tag_e in [(-74, -146, 105), (72, -142, 106)]:
        ep = pt(ex, ey)
        er = 16 * sx
        draw.ellipse((ep[0] - er, ep[1] - er, ep[0] + er, ep[1] + er), fill=C_BADGER, outline=C_INK, width=max(7, int(7 * min(scale, 1.4))))

    # Tiny wide-set black dot eyes (• _ •)
    for ex, ey in [(-42, -98), (54, -96)]:
        ep = pt(ex, ey)
        if blink:
            draw_wobbly_line(draw, (ep[0] - 11 * sx, ep[1]), (ep[0] + 11 * sx, ep[1]), boil_id, 107, width=max(6, int(6 * min(scale, 1.4))))
        else:
            er = max(5.5, 6.5 * sx)
            draw.ellipse((ep[0] - er, ep[1] - er, ep[0] + er, ep[1] + er), fill=C_INK)
            if scale >= 2.0:
                # Tiny deadpan white pupil glint on extreme close-up
                hr = er * 0.35
                draw.ellipse((ep[0] - hr, ep[1] - hr, ep[0] + hr, ep[1] + hr), fill=C_WHITE)

    # Cute dark oval snout nose
    np_c = pt(12, -82)
    nrx, nry = 15 * sx, 9 * sy
    draw.ellipse((np_c[0] - nrx, np_c[1] - nry, np_c[0] + nrx, np_c[1] + nry), fill=C_INK)
    draw.ellipse((np_c[0] - nrx * 0.35, np_c[1] - nry * 0.45, np_c[0] + nrx * 0.15, np_c[1] - nry * 0.05), fill=(180, 185, 190))

    # Lip-synced mouth
    mx, my = pt(8, -54)
    if mouth_open < 0.12:
        draw_wobbly_line(draw, (mx - 22 * sx, my), (mx + 22 * sx, my + 2 * sy), boil_id, 108, width=max(7, int(6.5 * min(scale, 1.5))))
    else:
        mw = (18 + 14 * mouth_open) * sx
        mh = (10 + 24 * mouth_open) * sy
        draw.ellipse((mx - mw, my - mh * 0.3, mx + mw, my + mh), fill=(30, 18, 22), outline=C_INK, width=max(6, int(6 * min(scale, 1.4))))
        # Tiny pink tongue inside open mouth
        draw.ellipse((mx - mw * 0.55, my + mh * 0.35, mx + mw * 0.55, my + mh * 0.92), fill=C_TONGUE)

    # Left arm (resting down)
    arm_w = max(10, int(11 * min(scale, 1.6)))
    draw_wobbly_line(draw, pt(-78, -25), pt(-86, 78), boil_id, 109, width=arm_w)

    # Right arm (resting OR holding out the crinkled $5 receipt!)
    if holding_receipt:
        elbow = pt(105, 18)
        hand = pt(158, -32)
        draw_wobbly_line(draw, pt(76, -15), elbow, boil_id, 110, width=arm_w)
        draw_wobbly_line(draw, elbow, hand, boil_id, 111, width=arm_w)
        # Crinkled paper receipt with "$5" scribble lines
        rw, rh = 44 * sx, 68 * sy
        rx0, ry0 = hand[0] - rw * 0.3, hand[1] - rh * 0.85
        rec_pts = [
            (rx0, ry0),
            (rx0 + rw, ry0 - 5 * sy),
            (rx0 + rw * 0.92, ry0 + rh),
            (rx0 - 4 * sx, ry0 + rh * 0.96),
        ]
        draw.polygon(rec_pts, fill=C_WHITE)
        draw_marker_stroke(draw, rec_pts, width=max(5, int(5 * min(scale, 1.4))), closed=True)
        for li in range(4):
            ly_r = ry0 + rh * (0.22 + li * 0.18)
            draw_wobbly_line(draw, (rx0 + rw * 0.18, ly_r), (rx0 + rw * 0.78, ly_r), boil_id, 120 + li, width=max(3, int(3 * min(scale, 1.4))))
    else:
        draw_wobbly_line(draw, pt(78, -22), pt(84, 78), boil_id, 112, width=arm_w)


def draw_crocodile_doom(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    scale: float,
    boil_id: int,
    t_global: float,
    mouth_open: float = 0.0,
    pose: str = "villain",  # 'villain' | 'sheepish'
) -> None:
    sy = scale * (1.0 + 0.04 * mouth_open)
    sx = scale * (1.0 - 0.02 * mouth_open)

    def pt(dx: float, dy: float) -> tuple[float, float]:
        return (x + dx * sx, y + dy * sy)

    # Tattered green Doom cape billowing behind
    flap = math.sin(t_global * 8.0) * (18 if pose == "villain" else 4)
    cape_pts = [
        pt(-55, -135),
        pt(65, -135),
        pt(135 + flap, 130),
        pt(85 + flap * 0.5, 110),
        pt(55, 142),
        pt(10, 118),
        pt(-45, 145),
        pt(-95 - flap * 0.4, 125),
    ]
    draw_blob(draw, cape_pts, C_CAPE, boil_id, 201, width=10, wobble=2.6)

    # Stubby legs + tail
    tail_pts = [pt(70, 80), pt(155, 95), pt(178, 65), pt(125, 125), pt(65, 120)]
    draw_blob(draw, tail_pts, C_CROC, boil_id, 202, width=9, wobble=2.0)
    for lx_off, tag_l in [(-45, 203), (38, 204)]:
        draw_wobbly_line(draw, pt(lx_off, 125), pt(lx_off, 195), boil_id, tag_l, width=16, color=C_INK)
        draw_wobbly_line(draw, pt(lx_off, 195), pt(lx_off - 24, 198), boil_id, tag_l + 10, width=13, color=C_INK)

    # Chubby green sausage-potato body
    body_pts = [
        pt(-68, -110),
        pt(58, -110),
        pt(92, -10),
        pt(95, 98),
        pt(55, 142),
        pt(-55, 142),
        pt(-88, 82),
        pt(-84, -18),
    ]
    draw_blob(draw, body_pts, C_CROC, boil_id, 205, width=10, wobble=2.3)

    # Lighter belly patch
    belly_pts = [pt(-46, -20), pt(32, -20), pt(48, 95), pt(22, 132), pt(-38, 132), pt(-56, 82)]
    draw_blob(draw, belly_pts, C_CROC_BELLY, boil_id, 206, width=7, wobble=1.8)

    # Raised villain arms drawn BEFORE snout so left arm stays cleanly behind snout!
    if pose == "villain":
        for side, ax_s, ax_e, ay_e, tag_a in [(-1, -52, -118, -196, 211), (1, 68, 138, -162, 212)]:
            sh = pt(ax_s, -72)
            hd = pt(ax_e, ay_e + math.sin(t_global * 10 + side) * 10)
            draw_wobbly_line(draw, sh, hd, boil_id, tag_a, width=15, color=C_INK)
            draw_wobbly_line(draw, sh, hd, boil_id, tag_a, width=8, color=C_CROC)

    # Hood collar + knot
    draw_blob(draw, [pt(-62, -92), pt(62, -92), pt(75, -185), pt(-5, -212), pt(-75, -178)], C_CAPE, boil_id, 207, width=10)

    # Crocodile upper snout pointing LEFT toward Badgeroff!
    snout_pts = [
        pt(38, -172),
        pt(-35, -176),
        pt(-72, -150),
        pt(-158, -154),
        pt(-172, -132),
        pt(-156, -112),
        pt(-42, -112),
        pt(46, -110),
    ]
    draw_blob(draw, snout_pts, C_CROC, boil_id, 208, width=10, wobble=2.1)

    # Articulated lower jaw (opens downward with mouth_open!)
    jaw_drop = 10 + 36 * mouth_open if pose == "villain" else 4 + 18 * mouth_open
    jaw_pts = [
        pt(-35, -112),
        pt(-148, -110 + jaw_drop * 0.85),
        pt(-152, -92 + jaw_drop),
        pt(-30, -86 + jaw_drop * 0.35),
        pt(25, -95),
    ]
    if mouth_open > 0.08 or pose == "villain":
        # Dark mouth interior
        draw.polygon([pt(-38, -114), pt(-150, -114), pt(-146, -108 + jaw_drop * 0.85), pt(-35, -98)], fill=(45, 22, 26))
    draw_blob(draw, jaw_pts, C_CROC, boil_id, 209, width=9, wobble=1.8)

    # Crooked white zigzag teeth along upper snout
    for tx in (-142, -116, -90, -64):
        t0 = pt(tx, -113)
        t1 = pt(tx + 9, -113)
        t2 = pt(tx + 4, -99)
        draw.polygon([t0, t1, t2], fill=C_WHITE, outline=C_INK)

    # Crinkled Tin-Foil Doctor Doom Mask!
    if pose == "villain":
        # Worn over face
        mask_pts = [pt(-56, -176), pt(22, -176), pt(30, -112), pt(-58, -112)]
        draw_blob(draw, mask_pts, C_FOIL, boil_id, 210, width=8, wobble=2.0)
        for ex in (-36, -2):
            ep = pt(ex, -146)
            draw.ellipse((ep[0] - 13 * sx, ep[1] - 10 * sy, ep[0] + 13 * sx, ep[1] + 10 * sy), fill=(35, 38, 40), outline=C_INK, width=5)
            draw.ellipse((ep[0] - 4 * sx, ep[1] - 4 * sy, ep[0] + 4 * sx, ep[1] + 4 * sy), fill=C_WHITE)
    else:
        # Flipped UP onto forehead — revealing sheepish nervous eyes + falling sweat drops!
        mask_pts = [pt(-54, -222), pt(26, -220), pt(32, -178), pt(-56, -180)]
        draw_blob(draw, mask_pts, C_FOIL, boil_id, 210, width=8, wobble=1.8)
        for ex in (-34, 0):
            ep = pt(ex, -148)
            draw.ellipse((ep[0] - 6 * sx, ep[1] - 6 * sy, ep[0] + 6 * sx, ep[1] + 6 * sy), fill=C_INK)
            # Worried tilted eyebrow
            draw_wobbly_line(draw, (ep[0] - 10 * sx, ep[1] - 12 * sy), (ep[0] + 10 * sx, ep[1] - 18 * sy), boil_id, 213, width=5)
        # Falling blue sweat drop
        sw_y = -135 + ((t_global * 85) % 45)
        sp = pt(26, sw_y)
        draw.ellipse((sp[0] - 6, sp[1] - 10, sp[0] + 6, sp[1] + 10), fill=C_SWEAT, outline=C_INK, width=3)
        # Right hand scratching head, left hand digging silver coins out of pocket!
        draw_wobbly_line(draw, pt(58, -62), pt(48, -175), boil_id, 214, width=11)
        pocket = pt(-20, 48)
        hand_wiggle = pt(-24 + math.sin(t_global * 18) * 7, 36)
        draw_wobbly_line(draw, pt(-65, -45), hand_wiggle, boil_id, 215, width=11)
        draw_wobbly_line(draw, pt(-42, 55), pt(4, 55), boil_id, 216, width=7)
        for cx_off, cy_off in [(-18, 22), (-2, 14)]:
            cp = pt(cx_off, cy_off)
            draw.ellipse((cp[0] - 10, cp[1] - 10, cp[0] + 10, cp[1] + 10), fill=C_FOIL, outline=C_INK, width=4)


def draw_giraffe(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    boil_id: int,
    jump_y: float = 0.0,
    bonked: bool = False,
    shocked: bool = False,
) -> None:
    by = y - jump_y
    # Legs
    for lx in (-42, -14, 18, 44):
        foot_y = y + 175 if jump_y < 10 else by + 165
        draw_wobbly_line(draw, (x + lx, by + 55), (x + lx + (12 if jump_y > 15 else 0), foot_y), boil_id, 300 + lx, width=10)

    # Potato torso
    torso = [(x - 68, by - 10), (x + 62, by - 12), (x + 74, by + 65), (x - 65, by + 68)]
    draw_blob(draw, torso, C_GIRAFFE, boil_id, 301, width=10)

    # Absurdly tall wobbly noodle neck curving up to head
    head_x = x - (35 if bonked else 15)
    head_y = by - (490 if not bonked else 468)
    neck_pts = [
        (x - 28, by - 5),
        (x - 36, by - 240),
        (head_x - 24, head_y + 35),
        (head_x + 28, head_y + 35),
        (x + 22, by - 240),
        (x + 28, by - 5),
    ]
    draw_blob(draw, neck_pts, C_GIRAFFE, boil_id, 302, width=10, wobble=2.5)

    # Scribbled brown giraffe spots along neck & torso
    for sx_o, sy_o, sr in [(-6, -90, 18), (6, -195, 20), (-10, -305, 17), (-12, -395, 15), (22, 24, 22), (-28, 30, 18)]:
        draw.ellipse((x + sx_o - sr, by + sy_o - sr * 1.2, x + sx_o + sr, by + sy_o + sr * 1.2), fill=C_GIRAFFE_SPOT)

    # Ossicones (horns)
    for ox in (-16, 14):
        draw_wobbly_line(draw, (head_x + ox, head_y - 32), (head_x + ox, head_y - 68), boil_id, 310 + ox, width=8)
        draw.ellipse((head_x + ox - 9, head_y - 78, head_x + ox + 9, head_y - 60), fill=C_GIRAFFE_SPOT, outline=C_INK, width=5)

    # Head blob
    squash = 14 if bonked else 0
    h_pts = [
        (head_x - 58, head_y - 26 + squash),
        (head_x + 36, head_y - 34 + squash),
        (head_x + 48, head_y + 26),
        (head_x - 52, head_y + 32),
    ]
    draw_blob(draw, h_pts, C_GIRAFFE, boil_id, 303, width=10)

    # Eyes (wide panicked circles when bonked/shocked, else tiny dots)
    for ex in (-24, 12):
        if bonked or shocked:
            draw.ellipse((head_x + ex - 12, head_y - 12, head_x + ex + 12, head_y + 12), fill=C_WHITE, outline=C_INK, width=5)
            draw.ellipse((head_x + ex - 4, head_y - 4, head_x + ex + 4, head_y + 4), fill=C_INK)
        else:
            draw.ellipse((head_x + ex - 5, head_y - 6, head_x + ex + 5, head_y + 4), fill=C_INK)

    if bonked:
        # Open yelling mouth + comic BONK impact stars!
        draw.ellipse((head_x - 36, head_y + 8, head_x - 6, head_y + 32), fill=(40, 18, 22), outline=C_INK, width=5)
        for ang_deg in (-135, -95, -50, -15):
            ra = math.radians(ang_deg)
            p_a = (head_x + math.cos(ra) * 58, head_y - 45 + math.sin(ra) * 42)
            p_b = (head_x + math.cos(ra) * 102, head_y - 45 + math.sin(ra) * 82)
            draw_wobbly_line(draw, p_a, p_b, boil_id, 320 + ang_deg, width=7)


def draw_snake(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    boil_id: int,
    t_global: float,
    panicking: bool = False,
    mouth_open: float = 0.0,
) -> None:
    # Wiggly S-curve olive-green noodle snake
    pts_top: list[tuple[float, float]] = []
    pts_bot: list[tuple[float, float]] = []
    segs = 14
    for i in range(segs + 1):
        u = i / segs
        sx = x - 110 + u * 210
        wave_y = math.sin(u * 6.0 + t_global * (14.0 if panicking else 4.0)) * (26 if panicking else 14)
        rise = -115 * ((1.0 - u) ** 1.7) if panicking else -45 * ((1.0 - u) ** 2.0)
        sy = y + wave_y + rise
        thick = 22 * (1.0 - 0.55 * u)
        pts_top.append((sx, sy - thick))
        pts_bot.append((sx, sy + thick))

    poly = pts_top + list(reversed(pts_bot))
    draw.polygon(poly, fill=C_SNAKE)
    draw_marker_stroke(draw, poly, width=9, closed=True)

    # Head at left end (u=0)
    hx, hy = pts_top[0][0], (pts_top[0][1] + pts_bot[0][1]) * 0.5
    draw.ellipse((hx - 34, hy - 26, hx + 22, hy + 26), fill=C_SNAKE, outline=C_INK, width=9)
    draw.ellipse((hx - 14, hy - 11, hx - 4, hy - 1), fill=C_INK)
    if panicking or mouth_open > 0.15:
        draw.ellipse((hx - 32, hy + 2, hx - 6, hy + 22), fill=(40, 18, 20), outline=C_INK, width=5)
    # Tiny forked red tongue
    draw_wobbly_line(draw, (hx - 34, hy + 6), (hx - 58, hy + 4), boil_id, 401, width=4, color=C_TONGUE)
    draw_wobbly_line(draw, (hx - 58, hy + 4), (hx - 68, hy - 4), boil_id, 402, width=4, color=C_TONGUE)
    draw_wobbly_line(draw, (hx - 58, hy + 4), (hx - 68, hy + 12), boil_id, 403, width=4, color=C_TONGUE)


def draw_subtitle_pill(draw: ImageDraw.ImageDraw, text: str, speaker_color: tuple[int, int, int]) -> None:
    if not text:
        return
    font = load_comic_font(54)
    # Word-wrap max ~24 chars per line
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= 24 or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    line_boxes = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
    max_w = max(b[2] - b[0] for b in line_boxes)
    line_h = max(b[3] - b[1] for b in line_boxes) + 14
    total_h = line_h * len(lines)

    cx, cy = W // 2, 1715
    pad_x, pad_y = 42, 26
    box = (cx - max_w // 2 - pad_x, cy - total_h // 2 - pad_y, cx + max_w // 2 + pad_x, cy + total_h // 2 + pad_y)
    draw.rounded_rectangle((box[0] + 6, box[1] + 8, box[2] + 6, box[3] + 8), radius=32, fill=C_INK)
    draw.rounded_rectangle(box, radius=32, fill=C_WHITE, outline=C_INK, width=8)

    for idx, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        lw = bb[2] - bb[0]
        ly = cy - total_h // 2 + idx * line_h
        draw.text((cx - lw // 2, ly), ln, font=font, fill=speaker_color)


def draw_watermark(draw: ImageDraw.ImageDraw) -> None:
    font = load_comic_font(30)
    draw.text((W - 205, 52), "@badgeroff", font=font, fill=(95, 92, 86))


# ---------------------------------------------------------------------------
# Audio Synthesis: Multi-Voice TTS + Real PCM Waveform Lip-Sync + Sitcom SFX
# ---------------------------------------------------------------------------

VOICE_LINES = [
    ("v1_doom", "en-US-ChristopherNeural", "-18Hz", "+14%", "Tremble mortals! I am DOOM!"),
    ("v2_panic", "en-US-EricNeural", "+32Hz", "+26%", "Oh god! Run for your lives!"),
    ("v3_badger", "en-US-RogerNeural", "-14Hz", "-4%", "Cool cape. You still owe me five bucks."),
    ("v4_sheepish", "en-US-ChristopherNeural", "+8Hz", "+10%", "Uh... do you take coins?"),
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
                "-ac", "1", "-ar", str(SAMPLE_RATE), "-sample_fmt", "s16",
                str(wav_path),
            ],
            check=True,
        )
        wav_paths[key] = wav_path
    return wav_paths


def read_wav_samples(path: Path) -> array.array:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    arr = array.array("h")
    arr.frombytes(raw)
    return arr


def compute_envelope(samples: array.array, total_frames: int) -> list[float]:
    spf = SAMPLE_RATE / FPS
    env: list[float] = []
    n = len(samples)
    for f in range(total_frames):
        i0 = int(f * spf)
        i1 = min(n, int((f + 1) * spf))
        if i0 >= n or i1 <= i0:
            env.append(0.0)
            continue
        acc = 0.0
        step = max(1, (i1 - i0) // 64)
        cnt = 0
        for idx in range(i0, i1, step):
            v = samples[idx] / 32768.0
            acc += v * v
            cnt += 1
        rms = math.sqrt(acc / max(1, cnt))
        env.append(min(1.0, rms * 5.2))
    return env


def mix_samples(buf: array.array, clip: array.array, start_sec: float, gain: float = 1.0) -> None:
    offset = int(start_sec * SAMPLE_RATE)
    n_buf = len(buf)
    for i, s in enumerate(clip):
        idx = offset + i
        if 0 <= idx < n_buf:
            val = int(buf[idx] + s * gain)
            buf[idx] = max(-32767, min(32767, val))


def sfx_portal_whoosh(dur: float = 1.1) -> array.array:
    n = int(dur * SAMPLE_RATE)
    out = array.array("h", [0] * n)
    rng = random.Random(7)
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.sin(math.pi * min(1.0, t / dur)) ** 0.8
        freq = 95 + 140 * math.sin(t * 9.0) + 180 * (t / dur)
        val = (0.55 * math.sin(math.tau * freq * t) + 0.25 * rng.uniform(-1, 1)) * env * 9500
        out[i] = int(max(-32767, min(32767, val)))
    return out


def sfx_bonk(dur: float = 0.42) -> array.array:
    n = int(dur * SAMPLE_RATE)
    out = array.array("h", [0] * n)
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 14.0)
        # Classic hollow cartoon metallic lamp BONK (two inharmonic modes + pitch drop)
        f1 = 420 - 110 * min(1.0, t * 8)
        f2 = 790
        val = (0.7 * math.sin(math.tau * f1 * t) + 0.45 * math.sin(math.tau * f2 * t)) * env * 21000
        out[i] = int(max(-32767, min(32767, val)))
    return out


def sfx_cricket_chirp() -> array.array:
    dur = 0.22
    n = int(dur * SAMPLE_RATE)
    out = array.array("h", [0] * n)
    for i in range(n):
        t = i / SAMPLE_RATE
        pulse = 0.5 * (1.0 + math.sin(math.tau * 28.0 * t))
        env = math.sin(math.pi * (t / dur)) * pulse
        val = math.sin(math.tau * 4150.0 * t) * env * 4200
        out[i] = int(val)
    return out


def sfx_blink_pop() -> array.array:
    dur = 0.06
    n = int(dur * SAMPLE_RATE)
    out = array.array("h", [0] * n)
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 60.0)
        val = math.sin(math.tau * (900 - 450 * (t / dur)) * t) * env * 6500
        out[i] = int(val)
    return out


def sfx_coin_jingle(dur: float = 0.55) -> array.array:
    n = int(dur * SAMPLE_RATE)
    out = array.array("h", [0] * n)
    for hit_t, f_base in [(0.0, 2450), (0.14, 2880), (0.27, 2620)]:
        start = int(hit_t * SAMPLE_RATE)
        for j in range(int(0.25 * SAMPLE_RATE)):
            if start + j >= n:
                break
            t = j / SAMPLE_RATE
            env = math.exp(-t * 18.0)
            val = (0.6 * math.sin(math.tau * f_base * t) + 0.4 * math.sin(math.tau * (f_base * 1.51) * t)) * env * 7500
            out[start + j] = int(max(-32767, min(32767, out[start + j] + val)))
    return out


# ---------------------------------------------------------------------------
# Timeline & Frame Renderer
# ---------------------------------------------------------------------------

def build_timeline(wav_paths: dict[str, Path]) -> dict:
    s1 = read_wav_samples(wav_paths["v1_doom"])
    s2 = read_wav_samples(wav_paths["v2_panic"])
    s3 = read_wav_samples(wav_paths["v3_badger"])
    s4 = read_wav_samples(wav_paths["v4_sheepish"])

    d1 = len(s1) / SAMPLE_RATE
    d2 = len(s2) / SAMPLE_RATE
    d3 = len(s3) / SAMPLE_RATE
    d4 = len(s4) / SAMPLE_RATE

    # Exact sitcom shot boundaries (around ~14.5 - 15.2 seconds total!)
    t_shot1_start = 0.0
    t_v1_start = 0.25
    t_shot1_end = t_v1_start + d1 + 0.20

    t_shot2_start = t_shot1_end
    t_bonk = t_shot2_start + 0.18
    t_v2_start = t_shot2_start + 0.26
    t_shot2_end = max(t_v2_start + d2 + 0.20, t_shot2_start + 2.3)

    t_shot3_start = t_shot2_end
    # 0.90s of deadpan cricket-chirp double-blink silence before Badgeroff speaks!
    t_v3_start = t_shot3_start + 0.90
    t_shot3_end = t_v3_start + d3 + 0.25

    t_shot4_start = t_shot3_end
    t_v4_start = t_shot4_start + 0.22
    t_total = t_v4_start + d4 + 0.50

    total_frames = int(math.ceil(t_total * FPS))
    master_samples = array.array("h", [0] * int(math.ceil(t_total * SAMPLE_RATE)))

    # Mix voice tracks
    mix_samples(master_samples, s1, t_v1_start, gain=1.05)
    mix_samples(master_samples, s2, t_v2_start, gain=1.0)
    mix_samples(master_samples, s3, t_v3_start, gain=1.10)
    mix_samples(master_samples, s4, t_v4_start, gain=1.0)

    # Mix sitcom SFX
    mix_samples(master_samples, sfx_portal_whoosh(1.2), 0.02, gain=0.85)
    mix_samples(master_samples, sfx_bonk(), t_bonk, gain=0.95)
    mix_samples(master_samples, sfx_cricket_chirp(), t_shot3_start + 0.18, gain=0.9)
    mix_samples(master_samples, sfx_cricket_chirp(), t_shot3_start + 0.55, gain=0.9)
    mix_samples(master_samples, sfx_blink_pop(), t_shot3_start + 0.25, gain=0.8)
    mix_samples(master_samples, sfx_blink_pop(), t_shot3_start + 0.62, gain=0.8)
    mix_samples(master_samples, sfx_coin_jingle(), t_shot4_start + 0.12, gain=0.95)

    master_wav = WORK_DIR / "master_audio.wav"
    with wave.open(str(master_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(master_samples.tobytes())

    # Build per-character 30fps lip-sync envelopes aligned to global frame index
    def place_env(clip: array.array, start_t: float) -> list[float]:
        raw_env = compute_envelope(clip, len(clip) * FPS // SAMPLE_RATE + 2)
        out = [0.0] * total_frames
        f0 = int(round(start_t * FPS))
        for i, val in enumerate(raw_env):
            if 0 <= f0 + i < total_frames:
                out[f0 + i] = val
        return out

    return {
        "total_sec": t_total,
        "total_frames": total_frames,
        "master_wav": master_wav,
        "t_shot1_end": t_shot1_end,
        "t_shot2_end": t_shot2_end,
        "t_shot3_end": t_shot3_end,
        "t_bonk": t_bonk,
        "t_v1_start": t_v1_start,
        "t_v2_start": t_v2_start,
        "t_v3_start": t_v3_start,
        "t_v4_start": t_v4_start,
        "env_doom": place_env(s1, t_v1_start),
        "env_panic": place_env(s2, t_v2_start),
        "env_badger": place_env(s3, t_v3_start),
        "env_sheepish": place_env(s4, t_v4_start),
    }


def render_frame(f_idx: int, tl: dict) -> Image.Image:
    t = f_idx / FPS
    boil_id = f_idx // 4  # Classic 7.5fps 2D hand-drawn line boil!

    img = Image.new("RGB", (W, H), C_WALL)
    draw = ImageDraw.Draw(img)

    # Determine current shot (Snappy Sitcom Hard Cuts!)
    if t < tl["t_shot1_end"]:
        # ---------------- SHOT 1: WIDE PORTAL ENTRANCE ----------------
        portal_grow = min(1.0, 0.25 + (t / 0.45) * 0.75)
        amp_croc = tl["env_doom"][f_idx]
        draw_living_room(draw, boil_id, t, portal_scale=portal_grow, lamp_angle=0.0, frame_tilt=0.0)
        draw_giraffe(draw, 495, 1185, boil_id, jump_y=0.0, bonked=False, shocked=(t > 0.5))
        draw_badgeroff(draw, 225, 1135, scale=1.0, boil_id=boil_id, mouth_open=0.0, blink=(f_idx % 95 in (40, 41, 42)))
        croc_slide = min(1.0, t / 0.42)
        croc_x = 875 - 125 * croc_slide
        draw_crocodile_doom(draw, croc_x, 1215, scale=1.05, boil_id=boil_id, t_global=t, mouth_open=amp_croc, pose="villain")
        draw_snake(draw, 430, 1495, boil_id, t, panicking=False)
        if t >= tl["t_v1_start"]:
            draw_subtitle_pill(draw, "TREMBLE MORTALS! I AM DOOM!", (36, 110, 42))
        # Subtle screen shake when shouting DOOM
        if amp_croc > 0.55:
            rng = random.Random(f_idx)
            dx, dy = rng.randint(-7, 7), rng.randint(-6, 6)
            img = img.transform((W, H), Image.Transform.AFFINE, (1, 0, dx, 0, 1, dy), fillcolor=C_WALL)
            draw = ImageDraw.Draw(img)

    elif t < tl["t_shot2_end"]:
        # ---------------- SHOT 2: GIRAFFE BONKS LAMP & SNAKE PANICS ----------------
        dt = t - tl["t_shot1_end"]
        dt_bonk = t - tl["t_bonk"]
        if dt_bonk < 0:
            # Launching upward into the lamp
            jump_y = max(0.0, (1.0 - abs(dt_bonk) / 0.22) * 335)
            lamp_ang = 0.0
            tilt = 0.0
        else:
            jump_y = max(0.0, 335 * math.exp(-dt_bonk * 3.8))
            lamp_ang = 0.52 * math.exp(-dt_bonk * 2.2) * math.cos(dt_bonk * 13.5)
            tilt = -9.5 * (1.0 - math.exp(-dt_bonk * 8.0))

        is_bonk_moment = -0.04 <= dt_bonk <= 0.42
        draw_living_room(draw, boil_id, t, portal_scale=1.0, lamp_angle=lamp_ang, frame_tilt=tilt, spilled_mug=(dt_bonk > 0.35))
        draw_giraffe(draw, 545, 1185, boil_id, jump_y=jump_y, bonked=is_bonk_moment, shocked=True)
        # Crocodile still standing proudly by portal watching the chaos!
        draw_crocodile_doom(draw, 825, 1235, scale=0.98, boil_id=boil_id, t_global=t, mouth_open=0.0, pose="villain")
        # Badgeroff STILL completely unbothered on sofa!
        draw_badgeroff(draw, 215, 1135, scale=1.0, boil_id=boil_id, mouth_open=0.0, blink=False)
        amp_panic = tl["env_panic"][f_idx]
        draw_snake(draw, 735, 1485, boil_id, t, panicking=True, mouth_open=amp_panic)

        # Flying coffee mug tossed in the air before hitting floor!
        if 0.0 <= dt_bonk <= 0.35:
            u = dt_bonk / 0.35
            mx = 695 - 50 * u
            my = 1340 - 150 * math.sin(math.pi * u) + 140 * u
            draw.rectangle((mx - 24, my - 28, mx + 24, my + 28), fill=C_WHITE, outline=C_INK, width=7)

        if is_bonk_moment:
            font_bonk = load_comic_font(68)
            draw.text((685, 295), "BONK!", font=font_bonk, fill=(210, 42, 42))

        if t >= tl["t_v2_start"]:
            draw_subtitle_pill(draw, "OH GOD! RUN FOR YOUR LIVES!", (175, 92, 24))

        if -0.02 <= dt_bonk <= 0.14:
            rng = random.Random(f_idx)
            img = img.transform((W, H), Image.Transform.AFFINE, (1, 0, rng.randint(-14, 14), 0, 1, rng.randint(-14, 14)), fillcolor=C_WALL)
            draw = ImageDraw.Draw(img)

    elif t < tl["t_shot3_end"]:
        # ---------------- SHOT 3: EXTREME CLOSE-UP DEADPAN BADGEROFF ----------------
        dt3 = t - tl["t_shot2_end"]
        # Comedic double-blink during the 1.05s cricket silence!
        is_blink = (0.23 <= dt3 <= 0.33) or (0.60 <= dt3 <= 0.70)
        show_receipt = dt3 >= 0.85
        amp_badger = tl["env_badger"][f_idx]
        draw_living_room(draw, boil_id, t, zoom_badger=True)
        draw_badgeroff(
            draw,
            x=435,
            y=1140,
            scale=3.15,
            boil_id=boil_id,
            mouth_open=amp_badger,
            blink=is_blink,
            holding_receipt=show_receipt,
            sitting=False,
        )
        if t >= tl["t_v3_start"]:
            draw_subtitle_pill(draw, "Cool cape. You still owe me $5.", C_INK)

    else:
        # ---------------- SHOT 4: WIDE PUNCHLINE — SHEEPISH DOOM DIGS FOR COINS ----------------
        amp_sheep = tl["env_sheepish"][f_idx]
        draw_living_room(draw, boil_id, t, portal_scale=0.82, lamp_angle=0.05 * math.sin(t * 4.0), frame_tilt=-9.5, spilled_mug=True)
        draw_giraffe(draw, 885, 1185, boil_id, jump_y=0.0, bonked=False, shocked=True)
        draw_badgeroff(draw, 235, 1135, scale=1.02, boil_id=boil_id, mouth_open=0.0, blink=(f_idx % 80 in (20, 21)), holding_receipt=True)
        draw_crocodile_doom(draw, 615, 1225, scale=1.05, boil_id=boil_id, t_global=t, mouth_open=amp_sheep, pose="sheepish")
        draw_snake(draw, 780, 1530, boil_id, t, panicking=False)
        if t >= tl["t_v4_start"]:
            draw_subtitle_pill(draw, "Uh... do you take coins?", (36, 110, 42))

    draw_watermark(draw)
    return img


def main() -> int:
    parser = argparse.ArgumentParser(description="Render 15s Badgeroff 2D ugly-cute puppet cartoon short.")
    parser.add_argument("--preview-only", action="store_true", help="Render 4 shot keyframe PNGs only for visual QA")
    args = parser.parse_args()

    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)

    print("1/3 Synthesizing 4 character voices (edge-tts) + sitcom SFX...")
    wav_paths = asyncio.run(synth_all_tts(WORK_DIR))
    tl = build_timeline(wav_paths)
    print(f"    Timeline locked: {tl['total_sec']:.2f}s ({tl['total_frames']} frames @ {FPS}fps)")

    if args.preview_only:
        preview_times = [
            ("shot1_doom_portal.png", tl["t_v1_start"] + 0.6),
            ("shot2_giraffe_bonk.png", tl["t_bonk"] + 0.08),
            ("shot3_badger_closeup.png", tl["t_v3_start"] + 0.8),
            ("shot4_sheepish_coins.png", tl["t_v4_start"] + 0.5),
        ]
        for fname, ts in preview_times:
            f_i = min(tl["total_frames"] - 1, max(0, int(ts * FPS)))
            im = render_frame(f_i, tl)
            out_p = OUT_DIR / fname
            im.save(out_p)
            print("    SAVED PREVIEW:", out_p.relative_to(ROOT))
        return 0

    print(f"2/3 Rendering {tl['total_frames']} hand-drawn frames ({W}x{H}) + piping directly to FFmpeg H.264...")
    out_mp4 = VIDEOS_DIR / "final.mp4"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(tl["master_wav"]),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for f_i in range(tl["total_frames"]):
        im = render_frame(f_i, tl)
        proc.stdin.write(im.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg exited with code {rc}")

    # Save a cover thumbnail from Shot 1 and clean temporary _work files
    render_frame(int((tl["t_v1_start"] + 0.6) * FPS), tl).save(OUT_DIR / "cover.jpg", quality=92)
    shutil.rmtree(WORK_DIR, ignore_errors=True)
    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"3/3 DONE! Saved {out_mp4.relative_to(ROOT)} ({tl['total_sec']:.2f}s, {size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
