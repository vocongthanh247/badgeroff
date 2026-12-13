#!/usr/bin/env python3
"""Generate real AI Image-to-Video locally via Draw Things HTTP API (Wan 2.2 TI2V 5B on Apple Silicon).

Requires Draw Things running with Settings -> API Server (HTTP) enabled on http://127.0.0.1:7860.

Usage:
  .venv/bin/python scripts/generate_video_local.py \
    --image posts/shorts/001-hue-truong-tien-4pm/images/01_hue_truong_tien_4pm.jpg \
    --out posts/shorts/001-hue-truong-tien-4pm/videos/final.mp4 \
    --prompt "Gentle 4 PM breeze sways the grass and tree leaves..."
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import random
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

DEFAULT_API = "http://127.0.0.1:7860"
DEFAULT_MODEL = "wan_v2.2_5b_ti2v_q8p.ckpt"


def encode_image_b64(img_path: Path, width: int, height: int) -> str:
    with Image.open(img_path) as im:
        im = ImageOps.fit(im.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")


def generate_video(
    image_path: Path,
    out_mp4: Path,
    prompt: str,
    negative_prompt: str = "text, watermark, subtitles, blurry, distorted face, extra limbs, static freeze",
    api_url: str = DEFAULT_API,
    model: str = DEFAULT_MODEL,
    width: int = 448,
    height: int = 768,
    num_frames: int = 49,
    steps: int = 20,
    fps_out: int = 16,
    add_breeze_audio: bool = True,
) -> Path:
    init_b64 = encode_image_b64(image_path, width, height)

    payload = {
        "init_images": [init_b64],
        "prompt": prompt,
        "negative_prompt": negative_prompt,
        "model": model,
        "width": width,
        "height": height,
        "num_frames": num_frames,
        "steps": steps,
        "strength": 1.0,
        "guidance_scale": 5.0,
        "shift": 5.0,
        "sampler": "UniPC AYS",
        "tea_cache": True,
        "tea_cache_start": 5,
        "tea_cache_end": max(6, steps - 1),
        "tea_cache_threshold": 0.06,
        "tea_cache_max_skip_steps": 3,
        "seed": random.randint(1, 2147483647),
    }

    print(f"Sending I2V request to Draw Things ({api_url})...")
    print(f"  model={model}, size={width}x{height}, frames={num_frames}, steps={steps}")

    req = urllib.request.Request(
        f"{api_url.rstrip('/')}/sdapi/v1/img2img",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=1800) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Draw Things HTTP {exc.code}: {body}") from exc

    images_b64 = data.get("images", [])
    if not images_b64:
        raise RuntimeError(f"Draw Things returned no frames: {list(data.keys())}")

    print(f"Received {len(images_b64)} generated frame(s). Encoding 1080x1920 MP4...")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = len(images_b64) / float(fps_out)

    with tempfile.TemporaryDirectory(prefix="dt_wan_") as tmp:
        tmp_dir = Path(tmp)
        for idx, b64_str in enumerate(images_b64):
            if "," in b64_str:
                b64_str = b64_str.split(",", 1)[1]
            (tmp_dir / f"frame_{idx:04d}.png").write_bytes(base64.b64decode(b64_str))

        cmd = [
            "ffmpeg", "-y",
            "-framerate", str(fps_out),
            "-i", str(tmp_dir / "frame_%04d.png"),
        ]
        if add_breeze_audio:
            cmd += [
                "-f", "lavfi", "-i",
                f"anoisesrc=d={dur:.2f}:c=brown:r=44100:a=0.04,lowpass=f=340,highpass=f=60,tremolo=f=0.25:d=0.4,afade=t=in:st=0:d=0.6,afade=t=out:st={max(0.1, dur-0.8):.2f}:d=0.8",
                "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            ]
        cmd += [
            "-vf", "scale=1080:1920:flags=lanczos",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(out_mp4),
        ]
        subprocess.run(cmd, check=True)

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"DONE: {out_mp4} ({len(images_b64)} frames @ {fps_out}fps = {dur:.2f}s, {size_mb:.2f} MB)")
    return out_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate local I2V video via Draw Things HTTP API.")
    parser.add_argument("--image", required=True, help="Source first-frame image path")
    parser.add_argument("--out", required=True, help="Output MP4 path")
    parser.add_argument("--prompt", required=True, help="Motion & scene prompt")
    parser.add_argument("--width", type=int, default=448)
    parser.add_argument("--height", type=int, default=768)
    parser.add_argument("--frames", type=int, default=49)
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--fps", type=int, default=16)
    parser.add_argument("--no-audio", action="store_true")
    args = parser.parse_args()

    generate_video(
        image_path=Path(args.image).resolve(),
        out_mp4=Path(args.out).resolve(),
        prompt=args.prompt,
        width=args.width,
        height=args.height,
        num_frames=args.frames,
        steps=args.steps,
        fps_out=args.fps,
        add_breeze_audio=not args.no_audio,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
