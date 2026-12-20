#!/usr/bin/env python3
"""Prepare platform-optimized images (aspect ratio padding/resizing + subtle @badgeroff signature)
into posts/<id>/ready/<platform>/ so both local uploaders and Meta Graph API serve watermarked media."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Target (width, height) per platform
PLATFORM_SPECS: dict[str, tuple[int, int]] = {
    "instagram": (1080, 1350),  # 4:5 portrait (best feed real estate)
    "facebook": (1080, 1350),   # 4:5 portrait
    "threads": (1080, 1350),    # 4:5 portrait
    "bluesky": (1200, 1200),    # 1:1 clean square
    "x": (1200, 1200),          # 1:1 clean square
    "tiktok": (1080, 1920),     # 9:16 vertical Photo Mode
}

WATERMARK_TEXT = "@badgeroff"


def load_font(size: int):
    from PIL import ImageFont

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


def apply_signature(img, text: str = WATERMARK_TEXT):
    from PIL import Image, ImageDraw

    rgba = img.convert("RGBA")
    overlay = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    font_size = max(20, int(min(rgba.width, rgba.height) * 0.026))
    font = load_font(font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    pad_x = max(24, int(rgba.width * 0.032))
    pad_y = max(22, int(rgba.height * 0.028))
    x = rgba.width - tw - pad_x
    y = rgba.height - th - pad_y

    sample_r, sample_g, sample_b = img.getpixel((max(0, x), max(0, y)))[:3]
    luminance = 0.299 * sample_r + 0.587 * sample_g + 0.114 * sample_b
    fill = (35, 35, 35, 135) if luminance > 128 else (245, 245, 245, 165)

    draw.text((x, y), text, font=font, fill=fill)
    return Image.alpha_composite(rgba, overlay).convert("RGB")


def fit_on_canvas(src: Path, dst: Path, target_size: tuple[int, int], watermark: bool = True) -> None:
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Pillow is required. Run: pip install -r requirements.txt") from exc

    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        img = img.convert("RGB")
        src_ratio = img.width / max(img.height, 1)
        dst_ratio = target_size[0] / max(target_size[1], 1)
        # If source already matches target aspect ratio closely (e.g., 896x1120 -> 1080x1350),
        # do a crisp full-bleed center fit with ZERO letterbox bars; otherwise pad cleanly (preserves 2x2 comic borders).
        if abs(src_ratio - dst_ratio) <= 0.12:
            fitted = ImageOps.fit(img, target_size, method=Image.Resampling.LANCZOS)
        else:
            bg_color = img.getpixel((0, 0))
            fitted = ImageOps.pad(img, target_size, color=bg_color, method=Image.Resampling.LANCZOS)
        if watermark:
            fitted = apply_signature(fitted)
        fitted.save(dst, format="JPEG", quality=93, optimize=True)


def split_2x2_carousel(src: Path, out_dir: Path, target_size: tuple[int, int], watermark: bool = True) -> list[Path]:
    """Slice a symmetrical 2x2 comic grid into 4 ordered carousel slides (Top-Left -> Top-Right -> Bottom-Left -> Bottom-Right)."""
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Pillow is required. Run: pip install -r requirements.txt") from exc

    out_dir.mkdir(parents=True, exist_ok=True)
    built: list[Path] = []
    with Image.open(src) as img:
        img = img.convert("RGB")
        w, h = img.size
        hw, hh = w // 2, h // 2
        # Trim 1.5% along outer/inner edges to avoid ragged half-gutters
        mx, my = int(w * 0.015), int(h * 0.015)
        boxes = [
            (mx, my, hw - mx, hh - my),          # Panel 1: Top-Left (Ki)
            (hw + mx, my, w - mx, hh - my),      # Panel 2: Top-Right (Sho)
            (mx, hh + my, hw - mx, h - my),      # Panel 3: Bottom-Left (Ten)
            (hw + mx, hh + my, w - mx, h - my),  # Panel 4: Bottom-Right (Ketsu)
        ]
        for idx, box in enumerate(boxes, 1):
            panel = img.crop(box)
            bg_color = panel.getpixel((0, 0))
            fitted = ImageOps.pad(panel, target_size, color=bg_color, method=Image.Resampling.LANCZOS)
            if watermark:
                fitted = apply_signature(fitted)
            dst = out_dir / f"{idx:02d}_panel{idx}.jpg"
            fitted.save(dst, format="JPEG", quality=92, optimize=True)
            built.append(dst)
    return built


def process_post(post_dir: Path, watermark: bool = True) -> int:
    post_file = post_dir / "post.json"
    data = json.loads(post_file.read_text(encoding="utf-8"))
    if data.get("media_type", "image") != "image":
        print(f"SKIP: {data['id']} is a video post.")
        return 0

    images = data.get("images", [])
    if not images:
        print(f"SKIP: {data['id']} has no images yet.")
        return 0

    count = 0
    for platform in data.get("platforms", []):
        spec = PLATFORM_SPECS.get(platform)
        if not spec:
            continue
        if data.get("split_2x2_carousel") and platform == "instagram" and len(images) == 1:
            src = post_dir / "images" / images[0]
            slides = split_2x2_carousel(src, post_dir / "ready" / platform, spec, watermark=watermark)
            for dst in slides:
                print(f"BUILT (CAROUSEL SLIDE): {dst.relative_to(ROOT)} ({spec[0]}x{spec[1]}, watermark={watermark})")
                count += 1
            continue
        for img_name in images:
            src = post_dir / "images" / img_name
            dst = post_dir / "ready" / platform / f"{Path(img_name).stem}.jpg"
            fit_on_canvas(src, dst, spec, watermark=watermark)
            print(f"BUILT: {dst.relative_to(ROOT)} ({spec[0]}x{spec[1]}, watermark={watermark})")
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare resized + watermarked media assets per platform.")
    parser.add_argument("--post", help="Path to a single post folder (e.g. posts/001-intro-badgeroff)")
    parser.add_argument("--no-watermark", action="store_true", help="Disable the @badgeroff corner signature")
    args = parser.parse_args()

    if args.post:
        post_dirs = [Path(args.post).resolve()]
    else:
        post_dirs = sorted(p.parent for p in (ROOT / "posts").rglob("post.json"))

    total = 0
    for post_dir in post_dirs:
        total += process_post(post_dir, watermark=not args.no_watermark)

    print(f"Done. Generated {total} platform media file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
