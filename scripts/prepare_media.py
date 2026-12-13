#!/usr/bin/env python3
"""Prepare platform-optimized images (aspect ratio padding/resizing) into build/media/."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / "build" / "media"

# Target (width, height) per platform
PLATFORM_SPECS: dict[str, tuple[int, int]] = {
    "instagram": (1080, 1350),  # 4:5 portrait (best feed real estate)
    "facebook": (1080, 1350),   # 4:5 portrait
    "threads": (1080, 1350),    # 4:5 portrait
    "bluesky": (1200, 1200),    # 1:1 clean square
    "x": (1200, 1200),          # 1:1 clean square
    "tiktok": (1080, 1920),     # 9:16 vertical Photo Mode
}


def fit_on_canvas(src: Path, dst: Path, target_size: tuple[int, int]) -> None:
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Pillow is required. Run: pip install -r requirements.txt") from exc

    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        img = img.convert("RGB")
        # Sample top-left pixel as canvas background color for seamless padding
        bg_color = img.getpixel((0, 0))
        fitted = ImageOps.pad(img, target_size, color=bg_color, method=Image.Resampling.LANCZOS)
        fitted.save(dst, format="JPEG", quality=92, optimize=True)


def process_post(post_dir: Path) -> int:
    post_file = post_dir / "post.json"
    data = json.loads(post_file.read_text(encoding="utf-8"))
    images = data.get("images", [])
    if not images:
        print(f"SKIP: {data['id']} has no images yet.")
        return 0

    count = 0
    for platform in data.get("platforms", []):
        spec = PLATFORM_SPECS.get(platform)
        if not spec:
            continue
        for img_name in images:
            src = post_dir / "images" / img_name
            dst = BUILD_DIR / data["id"] / platform / f"{Path(img_name).stem}.jpg"
            fit_on_canvas(src, dst, spec)
            print(f"BUILT: {dst.relative_to(ROOT)} ({spec[0]}x{spec[1]})")
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare resized media assets per platform.")
    parser.add_argument("--post", help="Path to a single post folder (e.g. posts/001-intro-badgeroff)")
    args = parser.parse_args()

    if args.post:
        post_dirs = [Path(args.post).resolve()]
    else:
        post_dirs = sorted(p.parent for p in (ROOT / "posts").glob("*/post.json"))

    total = 0
    for post_dir in post_dirs:
        total += process_post(post_dir)

    print(f"Done. Generated {total} platform media file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
