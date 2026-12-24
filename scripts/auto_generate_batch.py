#!/usr/bin/env python3
"""Badgeroff Studio v2 — Zero-token automated daily batch generator for CI/CD.

Whole-system pipeline (0 VND, 0 chat tokens):
  1. Smart Queue Gate (--min-queue): skips when ready buffer is already healthy.
  2. Non-repeating Seed Roulette: spins fresh worlds/cast via scripts/spin_topics.py.
  3. Llama 3.3 70B Creative Director (Cloudflare Workers AI):
     - Crafts cohesive Visual × Caption concepts tailored per platform:
       * Instagram -> 4-Panel 2x2 Webcomic (1024x1024, crisp 1-4 word speech bubbles)
       * Facebook  -> Alternates 4-Panel Webcomic & 4:5 Cinematic Pixar/Claymation
       * Threads   -> 4:5 Cinematic Single-Panel (896x1120, scroll-stopping art + sharp 1-liner)
       * Bluesky   -> 1:1 High-Craft Indie/Anime/Claymation Single-Panel (1024x1024)
     - Enforces Locked Character Visual DNA (no literal "crown" artifacts, consistent Badgeroff cast).
  4. FLUX.2 Dev Image Engine (Cloudflare Workers AI, fallback Klein 9B -> Lucid Origin -> AI Horde):
     - Native 4:5 portrait (896x1120) or 1:1 (1024x1024) — zero ugly letterbox bars.
  5. Automated Image Quality Gate: rejects blank/flat/corrupt images & auto-retries fallback model.
  6. Platform Media Prep (scripts/prepare_media.py) + Strict Validation (scripts/validate.py).

Usage:
  python3 scripts/auto_generate_batch.py --count 4 --min-queue 4
  python3 scripts/auto_generate_batch.py --count 2 --dry-run
  python3 scripts/auto_generate_batch.py --count 4 --force --status ready
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parent.parent
POSTS_IMAGES_DIR = ROOT / "posts" / "images"
VN_TZ = timezone(timedelta(hours=7))

sys.path.insert(0, str(ROOT / "scripts"))
import generate_image_free  # noqa: E402
import prepare_media  # noqa: E402
import validate  # noqa: E402

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass


# Locked visual descriptions (explicitly avoids ambiguous words like "crown")
CHARACTER_DNA: dict[str, str] = {
    "Badgeroff": (
        "Badgeroff, a chunky small black-and-white honey badger with a broad white fur mantle "
        "covering the top of his head and back, jet-black face and round belly, tiny rounded ears, "
        "and heavy-lidded unimpressed deadpan eyes"
    ),
    "Crocodile": (
        "a grumpy bipedal green cartoon crocodile with thick angry eyebrows, chunky snout, "
        "and secretly caring tsundere body language"
    ),
    "Giraffe": (
        "a tall gentle yellow giraffe with warm brown spots, long skinny neck, "
        "and sweet anxious expression"
    ),
    "Snake": (
        "a tiny expressive green garden snake with big nervous eyes"
    ),
}

# High-craft cinematic styles that shine on FLUX.2 Dev (replaces flat MS-Paint default)
CINEMATIC_STYLES: list[dict[str, str]] = [
    {
        "code": "11. PIXAR_3D",
        "name": "Pixar 3D",
        "directive": (
            "Stylized Pixar and DreamWorks 3D CGI animated feature film still, "
            "plush fur and tactile fabric textures, warm volumetric cinematic lighting, "
            "rich atmospheric background with bokeh depth of field, movie-grade color grading"
        ),
    },
    {
        "code": "12. CLAYMATION",
        "name": "Stop-Motion Claymation",
        "directive": (
            "Handcrafted stop-motion Aardman and Laika plasticine clay and needle-felted wool "
            "miniature diorama, subtle handmade texture, cozy miniature set props, "
            "warm macro studio lighting, shallow tilt-shift depth of field"
        ),
    },
    {
        "code": "6. ANIME_90S",
        "name": "90s Ghibli Cel Anime",
        "directive": (
            "Retro 1990s Studio Ghibli hand-painted cel anime film still, "
            "lush gouache painted background full of cozy everyday clutter, "
            "warm golden-hour light shafts, gentle nostalgic 35mm film grain"
        ),
    },
    {
        "code": "14. MIXED_MEDIA",
        "name": "2D-in-Real-Life Mixed Media",
        "directive": (
            "2D thick-ink flat-colored cartoon animal characters composited seamlessly with "
            "realistic contact shadows into a candid real-life 35mm street or cafe photograph, "
            "natural daylight, authentic urban depth of field"
        ),
    },
    {
        "code": "1. INDIE_ZINE",
        "name": "Editorial Indie Risograph",
        "directive": (
            "Editorial New Yorker style indie risograph comic illustration on warm cream textured paper, "
            "expressive crisp ink linework, rich layered pastel and teal-terracotta spot colors, "
            "detailed lived-in room or street background"
        ),
    },
    {
        "code": "5. STREET_CEL",
        "name": "Streetwear Cel Illustration",
        "directive": (
            "Bold contemporary streetwear cel-shaded illustration, crisp dynamic ink outlines, "
            "vibrant urban dusk color palette, dramatic rim lighting, detailed city background"
        ),
    },
]

COMIC4_STYLE_DIRECTIVE = (
    "Clean 4-panel 2x2 square webcomic strip with thick hand-drawn black ink outlines, "
    "flat cozy warm pastel colors, subtle paper grain texture, clean white gutter borders separating the 4 panels"
)

PLATFORM_HASHTAGS: dict[str, list[str]] = {
    "instagram": ["badgeroff", "webcomic", "relatablememes", "honeybadger"],
    "threads": ["badgeroff", "relatable", "dailyhumor"],
    "bluesky": ["badgeroff", "indieart", "comics"],
    "facebook": ["badgeroff", "relatablehumor", "webcomic"],
    "x": ["badgeroff", "relatable"],
}

FALLBACK_FIRST_COMMENTS: dict[str, list[str]] = {
    "instagram": [
        "Be honest: which panel is literally your whole week?",
        "Send this to the friend who does this with zero shame.",
        "Drop a 🦡 if this is your exact energy today.",
    ],
    "facebook": [
        "Anyone else or is it just me? Be honest.",
        "Tag the person who needs to see this right now.",
        "Zero regrets, honestly. Agree or disagree?",
    ],
    "threads": [
        "Tell me I'm not the only one.",
        "Rate your week from 1 to this honey badger.",
    ],
}

CF_LLM_MODELS = [
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/meta/llama-3.1-8b-instruct",
]


def slugify(text: str, max_len: int = 34) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not cleaned:
        cleaned = "badgeroff-post"
    parts = cleaned.split("-")
    out: list[str] = []
    for p in parts:
        candidate = "-".join(out + [p])
        if len(candidate) > max_len and out:
            break
        out.append(p)
    return "-".join(out)[:max_len].strip("-") or "badgeroff-post"


def scan_existing_image_posts() -> tuple[int, int, set[str]]:
    """Return (ready_count, max_post_number, scheduled_vn_dates_with_ready_or_published)."""
    ready_count = 0
    max_num = 0
    scheduled_dates: set[str] = set()

    if not POSTS_IMAGES_DIR.is_dir():
        return 0, 0, set()

    for pf in POSTS_IMAGES_DIR.rglob("post.json"):
        m = re.match(r"^(\d{3})-", pf.parent.name)
        if m:
            max_num = max(max_num, int(m.group(1)))
        try:
            data = json.loads(pf.read_text(encoding="utf-8"))
        except Exception:
            continue
        status = data.get("status", "draft")
        if status == "ready":
            ready_count += 1
        if status == "ready" and data.get("scheduled_at"):
            try:
                dt = datetime.fromisoformat(str(data["scheduled_at"]).replace("Z", "+00:00"))
                scheduled_dates.add(dt.astimezone(VN_TZ).strftime("%Y-%m-%d"))
            except ValueError:
                pass
        elif status == "published" and data.get("published_at"):
            try:
                dt = datetime.fromisoformat(str(data["published_at"]).replace("Z", "+00:00"))
                scheduled_dates.add(dt.astimezone(VN_TZ).strftime("%Y-%m-%d"))
            except ValueError:
                pass

    return ready_count, max_num, scheduled_dates


def pick_target_date_vn(scheduled_dates: set[str], explicit_date: str | None) -> str:
    if explicit_date:
        datetime.strptime(explicit_date, "%Y-%m-%d")
        return explicit_date

    now_vn = datetime.now(VN_TZ)
    start_offset = 0 if (now_vn.hour < 20 or (now_vn.hour == 20 and now_vn.minute < 45)) else 1
    for offset in range(start_offset, start_offset + 60):
        cand = (now_vn + timedelta(days=offset)).strftime("%Y-%m-%d")
        if cand not in scheduled_dates:
            return cand
    return (now_vn + timedelta(days=1)).strftime("%Y-%m-%d")


def run_spin_topics(count: int, from_trends: bool, save: bool) -> list[dict[str, Any]]:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "spin_topics.py"),
        "--mode",
        "deadpan",
        "--batch",
        str(count),
        "--style",
        "7",
        "--format",
        "json",
    ]
    if from_trends:
        cmd.append("--from-trends")
    if save:
        cmd.append("--save")

    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=True)
    payload = json.loads(proc.stdout)
    return payload.get("posts", [])


def extract_json_object(raw: str) -> dict[str, Any] | None:
    raw = raw.strip()
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def resolve_cast_dna(cast_list: list[str]) -> tuple[str, str]:
    costar_name = "Crocodile"
    for c in cast_list:
        low = c.lower()
        if "giraffe" in low:
            costar_name = "Giraffe"
        elif "snake" in low:
            costar_name = "Snake"
        elif "croc" in low:
            costar_name = "Crocodile"
    dna_text = f"- {CHARACTER_DNA['Badgeroff']}\n- {CHARACTER_DNA[costar_name]}"
    return costar_name, dna_text


def choose_format_and_dimensions(
    platform: str,
    mode: str,
    target_date_vn: str,
    style_pick: dict[str, str],
) -> tuple[str, int, int, int, str, str]:
    """Return (format_kind, width, height, steps, style_label, style_directive)."""
    day_num = int(target_date_vn.split("-")[-1])
    if mode == "comic4":
        is_comic = True
    elif mode == "cinematic":
        is_comic = False
    else:
        # Studio smart mix: IG always 4-panel comic; FB alternates comic & 4:5 cinematic; Threads/Bluesky cinematic
        is_comic = (platform == "instagram") or (platform == "facebook" and day_num % 2 == 1)

    if is_comic:
        # 16 steps on FLUX.2 Dev gives crisp 4-panel text while staying well inside the 10k free daily Neuron budget
        return "comic_4panel", 1024, 1024, 16, "7. COMIC_4PANEL_STUDIO", COMIC4_STYLE_DIRECTIVE

    if platform in {"instagram", "facebook", "threads"}:
        return "cinematic_single", 896, 1120, 4, style_pick["code"], style_pick["directive"]
    return "cinematic_single", 1024, 1024, 4, style_pick["code"], style_pick["directive"]


def call_creative_director_llm(
    post_spin: dict[str, Any],
    format_kind: str,
    style_directive: str,
) -> dict[str, Any] | None:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        return None

    platform = post_spin["platform"]
    idea = post_spin["idea"]
    costar_name, cast_dna = resolve_cast_dna(post_spin.get("cast", ["Badgeroff", "Crocodile"]))
    hook_seed = post_spin.get("caption_direction", {}).get("relatable_hook_seed", "")
    max_caption = 220 if platform in {"bluesky", "x"} else 300

    if format_kind == "comic_4panel":
        format_rules = (
            "FORMAT: 4-panel 2x2 square webcomic strip.\n"
            "Write 'image_prompt' as a vivid, ultra-clear 4-panel visual script starting with the art style:\n"
            f"  '{style_directive}.'\n"
            "Then describe the characters using their exact visual DNA (NEVER use the word 'crown'), "
            "then Panel 1 (top-left), Panel 2 (top-right), Panel 3 (bottom-left), Panel 4 (bottom-right).\n"
            "CRITICAL FOR CRISP TEXT: Keep speech bubbles ultra-short (1 to 4 English words MAX per bubble, "
            "total 2-3 bubbles across the whole comic, put exact dialogue in double quotes like: speech bubble says: \"5 minutes.\"). "
            "Make the 4-panel visual gag genuinely funny, heartwarming, or painfully relatable (like Poorly Drawn Lines / Sarah's Scribbles)."
        )
    else:
        format_rules = (
            "FORMAT: Single full-bleed cinematic illustration (NO panels, NO speech bubbles, ZERO text anywhere).\n"
            "Write 'image_prompt' (75-115 words) in native FLUX.2 style:\n"
            f"  1. Start with the art style: '{style_directive}.'\n"
            "  2. Subject & Action: Badgeroff (using exact visual DNA, NEVER use the word 'crown') doing a funny, "
            "expressive, relatable everyday or absurdly dramatic action with specific storytelling props "
            "(optional co-star if it enhances the joke).\n"
            "  3. Rich Environment: Detailed lived-in background (cozy rainy cafe, messy office desk at 4:59 PM, "
            "neon convenience store at 2 AM, crowded subway, etc.) — NEVER a plain white or empty background.\n"
            "  4. Camera & Lighting: Shot framing, lens depth of field, cinematic warm/cool color contrast.\n"
            "  5. End with: 'No text, no words, no watermarks, no artist signatures.'"
        )

    system_prompt = (
        "You are the Creative Director for Badgeroff (@badgeroff), a viral English honey-badger comic & art brand.\n"
        "Your job is to design ONE cohesive, scroll-stopping post where the VISUAL and CAPTION amplify each other.\n\n"
        f"LOCKED CHARACTER VISUAL DNA:\n{cast_dna}\n\n"
        f"{format_rules}\n\n"
        "CAPTION RULES:\n"
        "- 100% sharp, natural, witty everyday English (8-24 words) with strong comedic timing.\n"
        "- NEVER start with 'literally me' or generic filler; deliver a specific, relatable real-life punchline.\n"
        "- Do NOT awkwardly summarize the picture; let the caption and visual amplify each other.\n"
        f"- Strictly under {max_caption} characters, no hashtags inside caption.\n\n"
        "OUTPUT ONLY A SINGLE VALID RAW JSON OBJECT with exact keys:\n"
        "- slug: 3-4 lowercase words with hyphens (a-z0-9- only)\n"
        "- title: punchy 4-8 word English title\n"
        "- caption: witty relatable English caption\n"
        "- first_comment: 1 short engaging question for comments (empty string '' if platform is bluesky or x)\n"
        "- alt_text: 1-2 clear descriptive sentences of the artwork for accessibility\n"
        "- hashtags: list of 3-4 lowercase tags without '#' (first MUST be 'badgeroff')\n"
        "- image_prompt: the complete FLUX.2 Dev prompt following the format rules above"
    )

    user_prompt = (
        f"Platform: {platform}\n"
        f"Co-star available: {costar_name}\n"
        f"Theme spark (adapt freely for maximum comedy & relatability): "
        f"world={post_spin['world']} | premise={idea['premise']} | mood={idea['mood']} | hook={hook_seed}\n"
        "Return ONLY raw JSON."
    )

    for llm_model in CF_LLM_MODELS:
        url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{llm_model}"
        try:
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"},
                json={
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "max_tokens": 700,
                    "temperature": 0.85,
                },
                timeout=45,
            )
            if not resp.ok:
                print(f"WARN: Cloudflare LLM [{llm_model}] HTTP {resp.status_code}", file=sys.stderr)
                continue
            raw_resp = resp.json().get("result", {}).get("response", "")
            parsed = raw_resp if isinstance(raw_resp, dict) else extract_json_object(str(raw_resp))
            if parsed and str(parsed.get("caption", "")).strip() and str(parsed.get("image_prompt", "")).strip():
                return parsed
        except Exception as exc:
            print(f"WARN: Cloudflare LLM [{llm_model}] error: {exc}", file=sys.stderr)
    return None


def build_concept(
    post_spin: dict[str, Any],
    slot_idx: int,
    format_kind: str,
    style_directive: str,
    use_llm: bool,
) -> dict[str, Any]:
    platform = post_spin["platform"]
    idea = post_spin["idea"]
    costar_name, _ = resolve_cast_dna(post_spin.get("cast", ["Badgeroff", "Crocodile"]))
    hook_seed = str(
        post_spin.get("caption_direction", {}).get(
            "relatable_hook_seed",
            "My last two brain cells pretending everything is completely fine.",
        )
    ).strip()

    llm_data = call_creative_director_llm(post_spin, format_kind, style_directive) if use_llm else None

    if llm_data:
        caption = str(llm_data.get("caption", "")).strip()
        title = str(llm_data.get("title", "")).strip() or hook_seed[:52]
        slug = slugify(str(llm_data.get("slug", "") or title))
        alt_text = str(llm_data.get("alt_text", "")).strip()
        first_comment = str(llm_data.get("first_comment", "")).strip()
        image_prompt = str(llm_data.get("image_prompt", "")).strip()
        raw_tags = llm_data.get("hashtags", [])
    else:
        caption = hook_seed if hook_seed.endswith((".", "!", "?")) else f"{hook_seed}."
        title = f"{idea['mood'].title()} Badgeroff — {post_spin['world'].replace('_', ' ').title()}"
        slug = slugify(f"{idea['mood']}-{post_spin['world'].split('_')[0]}-{platform}")
        alt_text = (
            f"Detailed illustration of Badgeroff and {costar_name} in a {post_spin['world'].replace('_', ' ')} "
            f"setting with a deadpan {idea['mood']} expression."
        )
        fc_pool = FALLBACK_FIRST_COMMENTS.get(platform, [])
        first_comment = fc_pool[slot_idx % len(fc_pool)] if fc_pool else ""
        raw_tags = PLATFORM_HASHTAGS.get(platform, ["badgeroff", "relatable"])
        image_prompt = (
            f"{style_directive}. {CHARACTER_DNA['Badgeroff']}, sitting in a richly detailed "
            f"{post_spin['world'].replace('_', ' ')} environment inspired by {idea['premise']}, "
            f"unbothered {idea['mood']} expression, warm cinematic lighting, rich background details, "
            "no text, no words, no watermarks, no artist signatures."
        )

    # Guard against accidental literal "crown" word in prompt
    image_prompt = re.sub(r"\bsilver-white crown\b", "broad white fur mantle on top of his head", image_prompt, flags=re.I)

    if platform in {"bluesky", "x"}:
        first_comment = ""
        if len(caption) > 260:
            caption = caption[:257].rstrip() + "..."
    elif len(caption) > 2000:
        caption = caption[:1997].rstrip() + "..."

    if not alt_text:
        alt_text = f"Badgeroff deadpan comic illustration: {title}."

    tags: list[str] = ["badgeroff"]
    if isinstance(raw_tags, list):
        for t in raw_tags:
            clean = re.sub(r"[^a-z0-9]", "", str(t).lower())
            if clean and clean not in tags:
                tags.append(clean)
    for fallback_tag in PLATFORM_HASHTAGS.get(platform, ["relatable"]):
        if len(tags) >= 4:
            break
        if fallback_tag not in tags:
            tags.append(fallback_tag)
    tags = tags[:4]

    return {
        "slug": slug,
        "title": title[:90],
        "caption": caption,
        "first_comment": first_comment,
        "alt_text": alt_text,
        "hashtags": tags,
        "image_prompt": image_prompt,
    }


def check_image_quality(path: Path) -> tuple[bool, str]:
    """Fast automated quality gate: rejects corrupt, tiny, or blank/flat images."""
    if not path.is_file() or path.stat().st_size < 25_000:
        return False, "file too small (<25KB)"
    try:
        with Image.open(path) as img:
            w, h = img.size
            if w < 512 or h < 512:
                return False, f"resolution too low ({w}x{h})"
            stat = ImageStat.Stat(img.convert("RGB"))
            avg_stddev = sum(stat.stddev) / 3.0
            if avg_stddev < 18.0:
                return False, f"low visual variance (stddev={avg_stddev:.1f}, likely blank/flat)"
    except Exception as exc:
        return False, f"unreadable image ({exc})"
    return True, "ok"


def generate_artwork_with_qc(
    prompt: str,
    out_jpg: Path,
    provider: str,
    preferred_model: str,
    width: int,
    height: int,
    steps: int,
) -> str:
    has_cf = bool(os.getenv("CLOUDFLARE_ACCOUNT_ID") and os.getenv("CLOUDFLARE_API_TOKEN"))
    chosen = "cloudflare" if (provider == "auto" and has_cf) else (provider if provider != "auto" else "horde")

    if chosen == "cloudflare":
        try:
            _, used = generate_image_free.generate_cloudflare_best(
                prompt,
                out_jpg,
                preferred_model=preferred_model,
                width=width,
                height=height,
                steps=steps,
            )
            ok, reason = check_image_quality(out_jpg)
            if not ok:
                print(f"WARN: QC rejected {used} ({reason}); retrying with flux-2-klein-9b...", file=sys.stderr)
                _, used = generate_image_free.generate_cloudflare_best(
                    prompt,
                    out_jpg,
                    preferred_model="flux-2-klein-9b",
                    width=width,
                    height=height,
                    steps=steps,
                )
                ok2, reason2 = check_image_quality(out_jpg)
                if not ok2:
                    raise RuntimeError(f"Image failed QC after retry: {reason2}")
            return used
        except Exception as exc:
            if provider == "cloudflare" or not os.getenv("AI_HORDE_API_KEY", "").strip():
                raise
            print(f"WARN: Cloudflare unavailable ({exc}); falling back to AI Horde...", file=sys.stderr)

    generate_image_free.generate_aihorde(prompt, out_jpg, width=min(width, 768), height=min(height, 768))
    ok, reason = check_image_quality(out_jpg)
    if not ok:
        raise RuntimeError(f"AI Horde image failed QC: {reason}")
    return "horde"


def main() -> int:
    parser = argparse.ArgumentParser(description="Badgeroff Studio v2 — Auto-generate daily posts via free Cloud AI.")
    parser.add_argument("--count", type=int, default=4, help="Number of posts to generate (default: 4)")
    parser.add_argument(
        "--min-queue",
        type=int,
        default=4,
        help="Skip generation if at least N 'ready' image posts already exist (0 = always generate)",
    )
    parser.add_argument("--force", action="store_true", help="Ignore --min-queue and always generate")
    parser.add_argument("--status", choices=["ready", "draft"], default="ready", help="Status for generated posts (default: ready)")
    parser.add_argument(
        "--mode",
        choices=["studio", "comic4", "cinematic"],
        default="studio",
        help="Content mode: studio (smart platform mix: 4-panel comics + 4:5 cinematic art), comic4, or cinematic",
    )
    parser.add_argument(
        "--model",
        default="auto",
        help="Cloudflare image model: auto (flux-2-dev for comics + flux-2-klein-9b for cinematic, fits 10k free Neurons/day), flux-2-dev, flux-2-klein-9b, lucid-origin, flux-1-schnell",
    )
    parser.add_argument("--provider", choices=["auto", "cloudflare", "horde"], default="auto", help="Image provider (default: auto)")
    parser.add_argument("--date", help="Optional explicit VN schedule date YYYY-MM-DD")
    parser.add_argument("--from-trends", action="store_true", help="Spin topics from live trends instead of evergreen worlds")
    parser.add_argument("--no-llm", action="store_true", help="Skip Cloudflare Llama Creative Director and use fallback templates")
    parser.add_argument("--dry-run", action="store_true", help="Plan and preview posts without writing files or calling image API")
    args = parser.parse_args()

    ready_count, max_num, scheduled_dates = scan_existing_image_posts()
    print(f"Queue check: ready={ready_count}, max_id={max_num:03d}, min_queue={args.min_queue}")

    if not args.force and args.min_queue > 0 and ready_count >= args.min_queue:
        print(f"SKIP: Queue already has {ready_count} ready post(s) (>= {args.min_queue}).")
        return 0

    target_date_vn = pick_target_date_vn(scheduled_dates, args.date)
    scheduled_at_utc = f"{target_date_vn}T14:00:00Z"  # 21:00 ICT (picked up by 21:17 ICT publish-posts.yml)
    print(f"Target batch: {args.count} post(s) [mode={args.mode}, model={args.model}] for {target_date_vn} 21:00 ICT")

    spins = run_spin_topics(count=args.count, from_trends=args.from_trends, save=not args.dry_run)
    if not spins:
        print("ERROR: spin_topics.py returned no posts.", file=sys.stderr)
        return 1

    style_pool = list(CINEMATIC_STYLES)
    random.shuffle(style_pool)

    created: list[Path] = []
    quota_exhausted = False
    next_num = max_num + 1

    for idx, sp in enumerate(spins):
        platform = sp["platform"]
        style_pick = style_pool[idx % len(style_pool)]
        format_kind, width, height, steps, style_label, style_directive = choose_format_and_dimensions(
            platform=platform,
            mode=args.mode,
            target_date_vn=target_date_vn,
            style_pick=style_pick,
        )

        concept = build_concept(
            post_spin=sp,
            slot_idx=idx,
            format_kind=format_kind,
            style_directive=style_directive,
            use_llm=not args.no_llm,
        )
        post_id = f"{next_num:03d}-{concept['slug']}"
        next_num += 1
        post_dir = POSTS_IMAGES_DIR / target_date_vn / post_id
        img_name = "01.jpg"

        post_data: dict[str, Any] = {
            "id": post_id,
            "title": concept["title"],
            "media_type": "image",
            "style": style_label,
            "split_2x2_carousel": False,
            "status": args.status,
            "scheduled_at": scheduled_at_utc,
            "caption": concept["caption"],
            "alt_text": concept["alt_text"],
            "hashtags": concept["hashtags"],
            "platforms": [platform],
            "images": [img_name],
            "art_brief": [
                f"{target_date_vn} {platform} — {format_kind} ({style_label}, world={sp['world']}, seed={sp['seed_hash']}).",
                concept["image_prompt"],
            ],
        }
        if concept["first_comment"]:
            post_data["first_comment"] = concept["first_comment"]

        if args.dry_run:
            print(f"[DRY-RUN] {post_dir.relative_to(ROOT)} | {platform} | {format_kind} ({width}x{height}) | {style_label}")
            print(f"          title  : {concept['title']}")
            print(f"          caption: {concept['caption']}")
            print(f"          prompt : {concept['image_prompt'][:160]}...")
            continue

        try:
            img_path = post_dir / "images" / img_name
            # Smart Neuron budget routing: FLUX.2 Dev for 4-panel comics (best text), FLUX.2 Klein 9B for cinematic 4:5/1:1 (4x cheaper, super sharp)
            slot_model = args.model
            if args.model == "auto":
                slot_model = "flux-2-dev" if format_kind == "comic_4panel" else "flux-2-klein-9b"
            used_provider = generate_artwork_with_qc(
                prompt=concept["image_prompt"],
                out_jpg=img_path,
                provider=args.provider,
                preferred_model=slot_model,
                width=width,
                height=height,
                steps=steps,
            )
            post_file = post_dir / "post.json"
            post_file.write_text(json.dumps(post_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            prepare_media.process_post(post_dir, watermark=True)

            errs = validate.validate_post(post_file)
            if errs:
                raise RuntimeError("Validation failed: " + "; ".join(errs))

            created.append(post_dir)
            print(f"CREATED [{used_provider} | {format_kind} | {style_label}]: {post_dir.relative_to(ROOT)} ({platform})")
            print(f"        Caption: {concept['caption']}")
        except Exception as exc:
            err_msg = str(exc)
            print(f"ERROR generating {post_id}: {err_msg}", file=sys.stderr)
            if post_dir.exists():
                shutil.rmtree(post_dir, ignore_errors=True)
            if "429" in err_msg or "10,000 neurons" in err_msg:
                quota_exhausted = True
                print("WARN: Cloudflare daily free Neuron quota reached; stopping batch early.", file=sys.stderr)
                break

    if args.dry_run:
        print(f"DRY-RUN complete: previewed {len(spins)} post(s).")
        return 0

    if not created:
        if quota_exhausted:
            print("SKIP: Cloudflare daily free quota reached — will automatically resume tomorrow.")
            return 0
        print("ERROR: No posts were successfully generated.", file=sys.stderr)
        return 1

    print(f"SUCCESS: Generated and validated {len(created)}/{len(spins)} post(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
