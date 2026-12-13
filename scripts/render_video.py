#!/usr/bin/env python3
"""Badgeroff Video Pipeline Renderer (inspired by MoneyPrinterTurbo's edge-tts + FFmpeg architecture).

Turns a post folder containing `storyboard.json` + `images/` into a ready-to-publish
1080x1920 vertical MP4 (`videos/final.mp4`) with:
  - Free Microsoft Neural Voice narration via `edge-tts`
  - Smooth Ken Burns / camera motion (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `shake`, `static`)
  - Clean Reels/TikTok-safe burned-in subtitles (white bold text + thick black stroke)
  - Subtle `@badgeroff` corner signature watermark
  - Optional ducked background music (`bgm`)
  - H.264 (`yuv420p`) + AAC + `faststart` encoding compatible with IG Reels, FB, Threads, TikTok, Shorts.

Usage:
  .venv/bin/python scripts/render_video.py --post posts/shorts/001-yakuza-alley
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOICE = "en-US-ChristopherNeural"
DEFAULT_FPS = 30
DEFAULT_SIZE = (1080, 1920)


def run_cmd(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr}")
    return proc.stdout.strip()


def probe_duration(media_path: Path) -> float:
    out = run_cmd([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ])
    return max(0.5, float(out))


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        if draw.textbbox((0, 0), test, font=font)[2] <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def prepare_scene_frame(
    src_img: Path,
    dst_img: Path,
    size: tuple[int, int],
    subtitle: str,
    watermark: str = "@badgeroff",
) -> None:
    """Create a crisp 1080x1920 frame (overscaled slightly for smooth Ken Burns zoom) with watermark & caption."""
    w, h = size
    with Image.open(src_img) as img:
        img = img.convert("RGB")
        bg_color = img.getpixel((0, 0))
        canvas = ImageOps.pad(img, (w, h), color=bg_color, method=Image.Resampling.LANCZOS)

    rgba = canvas.convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Subtle corner watermark (top-right safe from Reels/TikTok bottom-right icons)
    if watermark:
        wm_font = load_font(30)
        wb = draw.textbbox((0, 0), watermark, font=wm_font)
        tw = wb[2] - wb[0]
        wx, wy = w - tw - 42, 90
        r, g, b = canvas.getpixel((max(0, wx), max(0, wy)))[:3]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        wm_fill = (30, 30, 30, 145) if lum > 128 else (245, 245, 245, 175)
        draw.text((wx, wy), watermark, font=wm_font, fill=wm_fill)

    # Bold Reels/TikTok-safe subtitle in lower-third safe zone (y ~ 74%..84%)
    if subtitle.strip():
        sub_font = load_font(58)
        lines = wrap_text(draw, subtitle.strip(), sub_font, max_width=int(w * 0.84))
        line_h = 74
        total_h = len(lines) * line_h
        start_y = int(h * 0.77) - total_h // 2
        for idx, line in enumerate(lines):
            bb = draw.textbbox((0, 0), line, font=sub_font)
            lw = bb[2] - bb[0]
            lx = (w - lw) // 2
            ly = start_y + idx * line_h
            draw.text(
                (lx, ly),
                line,
                font=sub_font,
                fill=(255, 255, 255, 255),
                stroke_width=6,
                stroke_fill=(20, 20, 20, 245),
            )

    out = Image.alpha_composite(rgba, overlay).convert("RGB")
    out.save(dst_img, format="JPEG", quality=94)


async def synthesize_voice(text: str, voice: str, rate: str, out_mp3: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_mp3))


def motion_filter(motion: str, frames: int, w: int, h: int, fps: int) -> str:
    """Return an FFmpeg zoompan/crop filter for smooth Ken Burns or impact shake."""
    if motion == "zoom_in":
        return f"scale={w*2}:{h*2},zoompan=z='min(zoom+0.0012,1.14)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
    if motion == "zoom_out":
        return f"scale={w*2}:{h*2},zoompan=z='if(lte(on,1),1.14,max(1.0,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
    if motion == "pan_left":
        return f"scale={int(w*1.15)}:{int(h*1.15)},zoompan=z='1.12':x='max(0,(iw-iw/zoom)*(1-on/{max(1,frames)}))':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
    if motion == "pan_right":
        return f"scale={int(w*1.15)}:{int(h*1.15)},zoompan=z='1.12':x='min(iw-iw/zoom,(iw-iw/zoom)*(on/{max(1,frames)}))':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
    if motion == "shake":
        return f"scale={int(w*1.08)}:{int(h*1.08)},crop={w}:{h}:'(in_w-out_w)/2+12*sin(n*1.9)':'(in_h-out_h)/2+10*cos(n*2.3)',fps={fps}"
    return f"scale={w}:{h},fps={fps}"


def render_post(post_dir: Path) -> Path:
    sb_file = post_dir / "storyboard.json"
    if not sb_file.is_file():
        raise FileNotFoundError(f"Missing storyboard.json in {post_dir}")

    sb: dict[str, Any] = json.loads(sb_file.read_text(encoding="utf-8"))
    voice = sb.get("voice", DEFAULT_VOICE)
    voice_rate = sb.get("voice_rate", "-4%")
    fps = int(sb.get("fps", DEFAULT_FPS))
    w, h = tuple(sb.get("resolution", list(DEFAULT_SIZE)))
    watermark = sb.get("watermark", "@badgeroff")
    scenes = sb.get("scenes", [])
    if not scenes:
        raise ValueError("storyboard.json has no scenes.")

    out_dir = post_dir / "videos"
    out_dir.mkdir(parents=True, exist_ok=True)
    final_mp4 = out_dir / sb.get("output", "final.mp4")

    with tempfile.TemporaryDirectory(prefix="badgeroff_render_") as tmp:
        tmp_dir = Path(tmp)
        segment_paths: list[Path] = []

        for idx, sc in enumerate(scenes, 1):
            src_img = post_dir / "images" / sc["image"]
            if not src_img.is_file():
                raise FileNotFoundError(f"Scene {idx} image not found: {src_img}")

            narration = str(sc.get("narration", "")).strip()
            subtitle = str(sc.get("subtitle", narration)).strip()
            motion = str(sc.get("motion", "zoom_in"))
            pad_after = float(sc.get("pad_after", 0.35))

            audio_path = tmp_dir / f"scene_{idx:02d}.mp3"
            if narration:
                asyncio.run(synthesize_voice(narration, voice, voice_rate, audio_path))
                dur = probe_duration(audio_path) + pad_after
            else:
                dur = float(sc.get("duration", 2.5))
                run_cmd([
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", f"{dur:.3f}", "-q:a", "9", "-acodec", "libmp3lame", str(audio_path),
                ])

            frame_path = tmp_dir / f"frame_{idx:02d}.jpg"
            prepare_scene_frame(src_img, frame_path, (w, h), subtitle=subtitle, watermark=watermark)

            seg_path = tmp_dir / f"seg_{idx:02d}.mp4"
            frames = max(fps, int(round(dur * fps)))
            vf = motion_filter(motion, frames, w, h, fps)

            run_cmd([
                "ffmpeg", "-y",
                "-loop", "1", "-i", str(frame_path),
                "-i", str(audio_path),
                "-vf", vf,
                "-af", f"apad=pad_dur={pad_after:.3f}",
                "-t", f"{dur:.3f}",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                "-shortest",
                str(seg_path),
            ])
            segment_paths.append(seg_path)
            print(f"RENDERED scene {idx}/{len(scenes)}: {sc['image']} ({dur:.2f}s, motion={motion})")

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in segment_paths) + "\n",
            encoding="utf-8",
        )
        merged_mp4 = tmp_dir / "merged.mp4"
        run_cmd([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            str(merged_mp4),
        ])

        # Optional background music mixing
        bgm_rel = str(sb.get("bgm", "")).strip()
        if bgm_rel and (ROOT / bgm_rel).is_file():
            bgm_vol = float(sb.get("bgm_volume", 0.14))
            run_cmd([
                "ffmpeg", "-y",
                "-i", str(merged_mp4),
                "-stream_loop", "-1", "-i", str(ROOT / bgm_rel),
                "-filter_complex", f"[1:a]volume={bgm_vol}[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                str(final_mp4),
            ])
        else:
            shutil.copy2(merged_mp4, final_mp4)

    total_dur = probe_duration(final_mp4)
    size_kb = final_mp4.stat().st_size / 1024
    try:
        display_path = final_mp4.relative_to(ROOT)
    except ValueError:
        display_path = final_mp4
    print(f"\nDONE: {display_path} ({total_dur:.2f}s, {size_kb:.1f} KB)")
    return final_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Badgeroff vertical MP4 video from storyboard.json")
    parser.add_argument("--post", required=True, help="Post directory containing storyboard.json (e.g. posts/shorts/001-yakuza)")
    args = parser.parse_args()
    render_post(Path(args.post).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
