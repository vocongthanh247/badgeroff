#!/usr/bin/env python3
"""Badgeroff Free Cloud Image Generator (Zero-Dollar Backup for Nano Banana 429s).

Supports 2 100% free, no-credit-card providers:
  1. Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`) — FASTEST (2-4s/img, 10,000 Neurons/day FREE).
     Set CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN in .env.
  2. AI Horde / Stable Horde (`stablehorde.net`) — ZERO SIGNUP needed (uses anonymous key '0000000000' by default,
     or set AI_HORDE_API_KEY in .env for faster priority queue).

Usage:
  python3 scripts/generate_image_free.py --prompt "your prompt..." --out test.jpg
  python3 scripts/generate_image_free.py --provider cloudflare --prompt "..." --out out.jpg
  python3 scripts/generate_image_free.py --provider horde --prompt "..." --out out.jpg
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def generate_cloudflare(prompt: str, out_path: Path, steps: int = 6) -> Path:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        raise RuntimeError(
            "CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN not set in .env "
            "(free at dash.cloudflare.com -> Workers AI -> no credit card required)."
        )

    # Cloudflare Flux-1-Schnell strictly enforces prompt length <= 2048 chars
    safe_prompt = prompt.strip()
    if len(safe_prompt) > 2000:
        cut = safe_prompt[:2000]
        last_sep = max(cut.rfind(". "), cut.rfind(", "), cut.rfind(" "))
        safe_prompt = cut[:last_sep].rstrip(" ,.") if last_sep > 1200 else cut

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }
    resp = requests.post(url, headers=headers, json={"prompt": safe_prompt, "steps": steps}, timeout=60)
    if not resp.ok:
        raise RuntimeError(f"Cloudflare Workers AI error ({resp.status_code}): {resp.text[:300]}")

    content_type = resp.headers.get("content-type", "")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if "application/json" in content_type:
        body = resp.json()
        b64 = body.get("result", {}).get("image")
        if not b64:
            raise RuntimeError(f"Unexpected Cloudflare response: {body}")
        out_path.write_bytes(base64.b64decode(b64))
    else:
        out_path.write_bytes(resp.content)

    return out_path


def generate_aihorde(
    prompt: str,
    out_path: Path,
    width: int = 768,
    height: int = 768,
    model: str | None = None,
    timeout_s: int = 180,
) -> Path:
    api_key = os.getenv("AI_HORDE_API_KEY", "").strip() or "0000000000"
    headers = {
        "apikey": api_key,
        "Client-Agent": "BadgeroffGenerator:1.0:badgeroff.hq@gmail.com",
        "Content-Type": "application/json",
    }

    # Strictly prefer clean SFW Flux / SDXL models (NEVER pick NSFW/anime-only checkpoints)
    models = [model] if model else ["Flux.1-Schnell fp8", "AlbedoBase XL (SDXL)", "Juggernaut XL"]
    if not model:
        try:
            mr = requests.get("https://stablehorde.net/api/v2/status/models?type=image", timeout=10)
            if mr.ok:
                active = sorted(mr.json(), key=lambda m: m.get("count", 0), reverse=True)
                preferred = [
                    m["name"] for m in active
                    if m.get("count", 0) >= 1
                    and not any(bad in m["name"].lower() for bad in ("nsfw", "hentai", "porn", "pony", "illustrious", "waifu"))
                    and any(good in m["name"].lower() for good in ("flux", "albedo", "juggernaut", "dreamshaper", "z-image"))
                ]
                if preferred:
                    models = [preferred[0]]
        except Exception:
            pass

    payload = {
        "prompt": prompt,
        "params": {
            "width": width,
            "height": height,
            "steps": 20,
            "n": 1,
        },
        "nsfw": False,
        "censor_nsfw": True,
        "models": models,
        "r2": True,
    }
    print(f"[AI Horde] Submitting job (model={models[0]}, {width}x{height})...", file=sys.stderr)
    r = requests.post("https://stablehorde.net/api/v2/generate/async", headers=headers, json=payload, timeout=20)
    if not r.ok:
        raise RuntimeError(f"AI Horde submit failed ({r.status_code}): {r.text}")
    job_id = r.json()["id"]

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        st = requests.get(f"https://stablehorde.net/api/v2/generate/check/{job_id}", timeout=15).json()
        if st.get("done"):
            break
        if st.get("faulted"):
            raise RuntimeError(f"AI Horde job faulted: {st}")
        wait = st.get("wait_time", "?")
        pos = st.get("queue_position", "?")
        print(f"  queue={pos}, est_wait={wait}s...", file=sys.stderr)
        time.sleep(5)
    else:
        raise TimeoutError(f"AI Horde job {job_id} timed out after {timeout_s}s.")

    res = requests.get(f"https://stablehorde.net/api/v2/generate/status/{job_id}", timeout=20).json()
    gens = res.get("generations", [])
    if not gens:
        raise RuntimeError(f"AI Horde returned no generations: {res}")

    img_data = gens[0]["img"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = requests.get(img_data, timeout=30).content if img_data.startswith("http") else base64.b64decode(img_data)
    if out_path.suffix.lower() in {".jpg", ".jpeg"}:
        from io import BytesIO
        from PIL import Image
        Image.open(BytesIO(raw_bytes)).convert("RGB").save(out_path, format="JPEG", quality=92)
    else:
        out_path.write_bytes(raw_bytes)

    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate images via free Cloud APIs (Cloudflare Workers AI / AI Horde).")
    parser.add_argument("--prompt", required=True, help="Image prompt")
    parser.add_argument("--out", required=True, help="Output image path (e.g. out.jpg)")
    parser.add_argument(
        "--provider",
        choices=["auto", "cloudflare", "horde"],
        default="auto",
        help="Provider: auto (Cloudflare if configured, else AI Horde), cloudflare, or horde",
    )
    parser.add_argument("--width", type=int, default=768, help="Image width (horde)")
    parser.add_argument("--height", type=int, default=768, help="Image height (horde)")
    parser.add_argument("--model", help="Optional model override for AI Horde")
    args = parser.parse_args()

    out_path = Path(args.out)
    has_cf = bool(os.getenv("CLOUDFLARE_ACCOUNT_ID") and os.getenv("CLOUDFLARE_API_TOKEN"))
    provider = args.provider
    if provider == "auto":
        provider = "cloudflare" if has_cf else "horde"

    if provider == "cloudflare":
        saved = generate_cloudflare(args.prompt, out_path)
    else:
        saved = generate_aihorde(args.prompt, out_path, width=args.width, height=args.height, model=args.model)

    print(f"OK [{provider}]: saved -> {saved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
