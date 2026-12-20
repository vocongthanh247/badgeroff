#!/usr/bin/env python3
"""Badgeroff Free Cloud Image Generator (FLUX.2 Dev + Klein 9B + Lucid Origin + AI Horde).

Upgraded multi-model free cloud pipeline (0 VND, 0 chat tokens):
  1. Cloudflare Workers AI `@cf/black-forest-labs/flux-2-dev` (default primary)
     - Native custom width/height (896x1120 4:5 portrait or 1024x1024 4-panel comic)
     - Crisp text rendering for 4-panel comics & cinematic 3D/Anime/Claymation art
  2. Cloudflare Workers AI `@cf/black-forest-labs/flux-2-klein-9b` (fast fallback #1)
  3. Cloudflare Workers AI `@cf/leonardo/lucid-origin` (artistic fallback #2)
  4. Cloudflare Workers AI `@cf/black-forest-labs/flux-1-schnell` (legacy fallback #3)
  5. AI Horde / Stable Horde (`stablehorde.net`) — zero-signup final fallback

Usage:
  python3 scripts/generate_image_free.py --prompt "your prompt..." --out out.jpg
  python3 scripts/generate_image_free.py --model flux-2-dev --width 896 --height 1120 --prompt "..." --out out.jpg
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
import time
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass


CF_MODEL_ALIASES: dict[str, str] = {
    "flux-2-dev": "@cf/black-forest-labs/flux-2-dev",
    "flux-2-klein-9b": "@cf/black-forest-labs/flux-2-klein-9b",
    "lucid-origin": "@cf/leonardo/lucid-origin",
    "phoenix": "@cf/leonardo/phoenix-1.0",
    "flux-1-schnell": "@cf/black-forest-labs/flux-1-schnell",
}

CF_FALLBACK_ORDER = [
    "flux-2-dev",
    "flux-2-klein-9b",
    "lucid-origin",
    "flux-1-schnell",
]


def _trim_prompt(prompt: str, max_len: int = 1950) -> str:
    cleaned = prompt.strip()
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[:max_len]
    last_sep = max(cut.rfind(". "), cut.rfind(", "), cut.rfind(" "))
    return cut[:last_sep].rstrip(" ,.") if last_sep > int(max_len * 0.6) else cut


def _save_as_target(raw_bytes: bytes, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() in {".jpg", ".jpeg"}:
        with Image.open(BytesIO(raw_bytes)) as img:
            img.convert("RGB").save(out_path, format="JPEG", quality=93, optimize=True)
    else:
        out_path.write_bytes(raw_bytes)
    return out_path


def _decode_cf_response(resp: requests.Response) -> bytes:
    content_type = resp.headers.get("content-type", "")
    if "application/json" in content_type:
        body = resp.json()
        b64 = body.get("result", {}).get("image")
        if not b64:
            raise RuntimeError(f"Unexpected Cloudflare JSON response: {str(body)[:250]}")
        return base64.b64decode(b64)
    return resp.content


def generate_cloudflare(
    prompt: str,
    out_path: Path,
    model: str = "flux-2-dev",
    width: int = 896,
    height: int = 1120,
    steps: int = 22,
) -> Path:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        raise RuntimeError(
            "CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN not set in .env "
            "(free at dash.cloudflare.com -> Workers AI -> no credit card required)."
        )

    model_id = CF_MODEL_ALIASES.get(model, model)
    safe_prompt = _trim_prompt(prompt, max_len=1950)
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model_id}"
    auth_header = {"Authorization": f"Bearer {api_token}"}

    if "flux-2-" in model_id:
        # FLUX.2 family requires multipart/form-data
        files: dict[str, tuple[None, str]] = {
            "prompt": (None, safe_prompt),
            "width": (None, str(width)),
            "height": (None, str(height)),
        }
        if "flux-2-dev" in model_id:
            files["steps"] = (None, str(max(12, min(steps, 28))))
        resp = requests.post(url, headers=auth_header, files=files, timeout=120)
    elif "leonardo/" in model_id:
        headers = {**auth_header, "Content-Type": "application/json"}
        payload = {
            "prompt": safe_prompt,
            "width": width,
            "height": height,
            "num_steps": max(15, min(steps, 30)),
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=120)
    else:
        # Legacy flux-1-schnell (JSON, fixed 1024x1024, max 8 steps)
        headers = {**auth_header, "Content-Type": "application/json"}
        payload = {"prompt": safe_prompt, "steps": max(4, min(steps, 8))}
        resp = requests.post(url, headers=headers, json=payload, timeout=90)

    if not resp.ok:
        raise RuntimeError(f"Cloudflare [{model_id}] HTTP {resp.status_code}: {resp.text[:300]}")

    raw_bytes = _decode_cf_response(resp)
    return _save_as_target(raw_bytes, out_path)


def generate_cloudflare_best(
    prompt: str,
    out_path: Path,
    preferred_model: str = "flux-2-dev",
    width: int = 896,
    height: int = 1120,
    steps: int = 22,
) -> tuple[Path, str]:
    """Try preferred Cloudflare model first, then gracefully cascade through fallbacks."""
    order = [preferred_model] + [m for m in CF_FALLBACK_ORDER if m != preferred_model]
    last_err: Exception | None = None
    for m in order:
        try:
            saved = generate_cloudflare(prompt, out_path, model=m, width=width, height=height, steps=steps)
            return saved, f"cloudflare:{m}"
        except Exception as exc:
            last_err = exc
            print(f"WARN: Cloudflare model '{m}' failed ({exc}); trying next...", file=sys.stderr)
    raise RuntimeError(f"All Cloudflare image models failed: {last_err}")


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
        "Client-Agent": "BadgeroffGenerator:2.0:badgeroff.hq@gmail.com",
        "Content-Type": "application/json",
    }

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
        "prompt": _trim_prompt(prompt, max_len=1500),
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
    raw_bytes = requests.get(img_data, timeout=30).content if img_data.startswith("http") else base64.b64decode(img_data)
    return _save_as_target(raw_bytes, out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate images via free Cloud APIs (Cloudflare FLUX.2 / Lucid Origin / AI Horde).")
    parser.add_argument("--prompt", required=True, help="Image prompt")
    parser.add_argument("--out", required=True, help="Output image path (e.g. out.jpg)")
    parser.add_argument(
        "--provider",
        choices=["auto", "cloudflare", "horde"],
        default="auto",
        help="Provider: auto (Cloudflare FLUX.2 -> AI Horde), cloudflare, or horde",
    )
    parser.add_argument(
        "--model",
        default="flux-2-dev",
        help="Cloudflare model alias (flux-2-dev, flux-2-klein-9b, lucid-origin, flux-1-schnell) or AI Horde model",
    )
    parser.add_argument("--width", type=int, default=896, help="Image width (default: 896 for 4:5 portrait)")
    parser.add_argument("--height", type=int, default=1120, help="Image height (default: 1120 for 4:5 portrait)")
    parser.add_argument("--steps", type=int, default=22, help="Inference steps (default: 22 for flux-2-dev)")
    args = parser.parse_args()

    out_path = Path(args.out)
    has_cf = bool(os.getenv("CLOUDFLARE_ACCOUNT_ID") and os.getenv("CLOUDFLARE_API_TOKEN"))
    provider = args.provider
    if provider == "auto":
        provider = "cloudflare" if has_cf else "horde"

    if provider == "cloudflare":
        saved, used = generate_cloudflare_best(
            args.prompt,
            out_path,
            preferred_model=args.model,
            width=args.width,
            height=args.height,
            steps=args.steps,
        )
    else:
        saved = generate_aihorde(
            args.prompt,
            out_path,
            width=args.width,
            height=args.height,
            model=None if args.model in CF_MODEL_ALIASES else args.model,
        )
        used = "horde"

    print(f"OK [{used}]: saved -> {saved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
