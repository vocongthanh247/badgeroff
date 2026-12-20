#!/usr/bin/env python3
"""Zero-token automated daily batch generator for Badgeroff CI/CD.

Connects existing Badgeroff scripts into a single hands-free pipeline:
  1. Checks ready-queue buffer (--min-queue) so CI never over-generates.
  2. Spins fresh, non-repeating deadpan topics via scripts/spin_topics.py (--mode deadpan).
  3. Writes Brand-Bible-compliant English captions/alt_text/first_comment via free
     Cloudflare Workers AI Llama (@cf/meta/llama-3.1-8b-instruct), with a zero-API
     curated fallback if the LLM is unavailable.
  4. Generates 100% fresh text-to-image art (zero image recycling) via
     scripts/generate_image_free.py (Cloudflare Flux-1-Schnell -> AI Horde fallback).
  5. Prepares platform-sized watermarked media via scripts/prepare_media.py.
  6. Validates every generated post via scripts/validate.py.

Usage:
  python3 scripts/auto_generate_batch.py --count 4 --min-queue 4
  python3 scripts/auto_generate_batch.py --count 1 --dry-run
  python3 scripts/auto_generate_batch.py --count 4 --force --status ready
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import requests
from PIL import Image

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


PLATFORM_HASHTAGS: dict[str, list[str]] = {
    "instagram": ["badgeroff", "relatablememes", "honeybadger", "webcomic"],
    "threads": ["badgeroff", "relatable", "dailyhumor"],
    "bluesky": ["badgeroff", "art", "indiecomics"],
    "facebook": ["badgeroff", "relatablehumor", "memesdaily"],
    "x": ["badgeroff", "relatable"],
}

FALLBACK_FIRST_COMMENTS: dict[str, list[str]] = {
    "instagram": [
        "Be honest: how many times did this happen to you this week?",
        "Tag the friend who does this with zero shame.",
        "Drop a 🦡 if this is literally your current mood.",
    ],
    "facebook": [
        "Anyone else or is it just me? Be honest.",
        "Share this with the person who needs to hear it today.",
        "Zero regrets, honestly. Agree or disagree?",
    ],
    "threads": [
        "Tell me I'm not the only one.",
        "Rate your week from 1 to this badger.",
    ],
}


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
        if status in {"ready", "published"} and data.get("scheduled_at"):
            try:
                dt = datetime.fromisoformat(str(data["scheduled_at"]).replace("Z", "+00:00"))
                scheduled_dates.add(dt.astimezone(VN_TZ).strftime("%Y-%m-%d"))
            except ValueError:
                pass

    return ready_count, max_num, scheduled_dates


def pick_target_date_vn(scheduled_dates: set[str], explicit_date: str | None) -> str:
    if explicit_date:
        datetime.strptime(explicit_date, "%Y-%m-%d")
        return explicit_date

    now_vn = datetime.now(VN_TZ)
    # If before 20:45 ICT today and today has no scheduled posts, schedule for tonight's 21:00 ICT slot
    start_offset = 0 if (now_vn.hour < 20 or (now_vn.hour == 20 and now_vn.minute < 45)) else 1
    for offset in range(start_offset, start_offset + 60):
        cand = (now_vn + timedelta(days=offset)).strftime("%Y-%m-%d")
        if cand not in scheduled_dates:
            return cand
    return (now_vn + timedelta(days=1)).strftime("%Y-%m-%d")


def run_spin_topics(count: int, style: str, from_trends: bool, save: bool) -> list[dict[str, Any]]:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "spin_topics.py"),
        "--mode",
        "deadpan",
        "--batch",
        str(count),
        "--style",
        str(style),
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


def generate_copy_cloudflare(post_spin: dict[str, Any]) -> dict[str, Any] | None:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        return None

    platform = post_spin["platform"]
    idea = post_spin["idea"]
    cast = ", ".join(post_spin.get("cast", ["Badgeroff"]))
    hook_seed = post_spin.get("caption_direction", {}).get("relatable_hook_seed", "")
    tone = post_spin.get("caption_direction", {}).get("platform_tone", "")

    max_caption = 220 if platform in {"bluesky", "x"} else 320
    system_prompt = (
        "You are the sassy, deadpan English copywriter for Badgeroff (@badgeroff), a grumpy honey badger comic brand.\n"
        "Rule 1: 100% natural, witty, sharp-tongued everyday English.\n"
        "Rule 2: NEVER literally describe the image in the caption. Pair the absurd deadpan art with a painfully relatable real-life caption.\n"
        "Rule 3: Output ONLY a single valid JSON object with keys: slug, title, caption, first_comment, alt_text, hashtags.\n"
        "- slug: 3-4 lowercase words separated by hyphens (a-z0-9- only)\n"
        "- title: punchy 4-8 word English title\n"
        f"- caption: 1-2 short relatable sentences, strictly under {max_caption} characters, no hashtags inside caption\n"
        "- first_comment: 1 short witty engagement question (empty string '' if platform is bluesky or x)\n"
        "- alt_text: 1-2 clear visual sentences describing the deadpan illustration for screen readers\n"
        "- hashtags: list of 3-4 lowercase tags without '#' (first tag MUST be 'badgeroff')"
    )
    user_prompt = (
        f"Platform: {platform}\n"
        f"Platform tone: {tone}\n"
        f"Cast: {cast}\n"
        f"Absurd visual scene: {idea['premise']} | Mood: {idea['mood']} | Twist: {idea['twist']}\n"
        f"Relatable hook inspiration (make it fresher/sharper): {hook_seed}\n"
        "Return ONLY raw JSON."
    )

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/meta/llama-3.1-8b-instruct"
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"},
            json={
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "max_tokens": 350,
                "temperature": 0.8,
            },
            timeout=30,
        )
        if not resp.ok:
            print(f"WARN: Cloudflare LLM HTTP {resp.status_code}, using fallback copy.", file=sys.stderr)
            return None
        raw_resp = resp.json().get("result", {}).get("response", "")
        parsed = raw_resp if isinstance(raw_resp, dict) else extract_json_object(str(raw_resp))
        if not parsed or not str(parsed.get("caption", "")).strip():
            return None
        return parsed
    except Exception as exc:
        print(f"WARN: Cloudflare LLM error ({exc}), using fallback copy.", file=sys.stderr)
        return None


def build_copy(post_spin: dict[str, Any], slot_idx: int, use_llm: bool) -> dict[str, Any]:
    platform = post_spin["platform"]
    idea = post_spin["idea"]
    cast = post_spin.get("cast", ["Badgeroff (Honey Badger)"])
    hook_seed = str(
        post_spin.get("caption_direction", {}).get(
            "relatable_hook_seed",
            "My last two brain cells pretending everything is completely fine.",
        )
    ).strip()

    llm_copy = generate_copy_cloudflare(post_spin) if use_llm else None

    if llm_copy:
        caption = str(llm_copy.get("caption", "")).strip()
        title = str(llm_copy.get("title", "")).strip() or hook_seed[:52]
        slug = slugify(str(llm_copy.get("slug", "") or title))
        alt_text = str(llm_copy.get("alt_text", "")).strip()
        first_comment = str(llm_copy.get("first_comment", "")).strip()
        raw_tags = llm_copy.get("hashtags", [])
    else:
        caption = hook_seed if hook_seed.endswith((".", "!", "?")) else f"{hook_seed}."
        title = f"{idea['mood'].title()} {cast[0].split('(')[0].strip()} — {post_spin['world'].replace('_', ' ').title()}"
        slug = slugify(f"{idea['mood']}-{post_spin['world'].split('_')[0]}-{platform}")
        alt_text = ""
        fc_pool = FALLBACK_FIRST_COMMENTS.get(platform, [])
        first_comment = fc_pool[slot_idx % len(fc_pool)] if fc_pool else ""
        raw_tags = PLATFORM_HASHTAGS.get(platform, ["badgeroff", "relatable"])

    # Enforce platform limits & defaults
    if platform in {"bluesky", "x"}:
        first_comment = ""
        if len(caption) > 260:
            caption = caption[:257].rstrip() + "..."
    elif len(caption) > 2000:
        caption = caption[:1997].rstrip() + "..."

    if not alt_text:
        alt_text = (
            f"Ugly-cute deadpan illustration of {' and '.join(cast)} in a {post_spin['world'].replace('_', ' ')} "
            f"scene featuring {idea['premise']}, with a {idea['mood']} expression."
        )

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
    }


def compress_flux_prompt(post_spin: dict[str, Any], max_len: int = 1850) -> str:
    """Ensure the prompt fits Cloudflare Flux's 2048-char limit while keeping style, cast, scene, and no-text rule."""
    prompt = str(post_spin.get("final_prompt", "")).strip()
    if len(prompt) <= max_len:
        return prompt
    # Preserve the tail "Strict Avoid: ..." constraint if present
    avoid_marker = "Strict Avoid:"
    if avoid_marker in prompt:
        head, tail = prompt.split(avoid_marker, 1)
        tail_block = f" {avoid_marker}{tail.strip()}"
        budget = max_len - len(tail_block)
        if budget > 600:
            cut = head[:budget]
            last_sep = max(cut.rfind(". "), cut.rfind(", "), cut.rfind(" "))
            return (cut[:last_sep].rstrip(" ,.") + "." if last_sep > 400 else cut) + tail_block
    cut = prompt[:max_len]
    last_sep = max(cut.rfind(". "), cut.rfind(", "), cut.rfind(" "))
    return cut[:last_sep].rstrip(" ,.") if last_sep > 600 else cut


def generate_artwork(prompt: str, out_jpg: Path, provider: str) -> str:
    has_cf = bool(os.getenv("CLOUDFLARE_ACCOUNT_ID") and os.getenv("CLOUDFLARE_API_TOKEN"))
    chosen = provider
    if chosen == "auto":
        chosen = "cloudflare" if has_cf else "horde"

    if chosen == "cloudflare":
        try:
            generate_image_free.generate_cloudflare(prompt, out_jpg, steps=6)
            ensure_jpeg(out_jpg)
            return "cloudflare"
        except Exception as exc:
            if provider == "cloudflare":
                raise
            print(f"WARN: Cloudflare Flux failed ({exc}); falling back to AI Horde...", file=sys.stderr)
            generate_image_free.generate_aihorde(prompt, out_jpg, width=768, height=768)
            ensure_jpeg(out_jpg)
            return "horde"
    else:
        generate_image_free.generate_aihorde(prompt, out_jpg, width=768, height=768)
        ensure_jpeg(out_jpg)
        return "horde"


def ensure_jpeg(path: Path) -> None:
    raw = path.read_bytes()
    with Image.open(BytesIO(raw)) as img:
        img.convert("RGB").save(path, format="JPEG", quality=92, optimize=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-generate Badgeroff posts via free Cloud AI (0 chat tokens).")
    parser.add_argument("--count", type=int, default=4, help="Number of posts to generate (default: 4, one per active platform)")
    parser.add_argument(
        "--min-queue",
        type=int,
        default=4,
        help="Skip generation if at least N 'ready' image posts already exist (0 = always generate)",
    )
    parser.add_argument("--force", action="store_true", help="Ignore --min-queue and always generate")
    parser.add_argument("--status", choices=["ready", "draft"], default="ready", help="Status for generated posts (default: ready)")
    parser.add_argument("--style", default="7", help="Visual style code 1-14 (default: 7 = TRUE UGLY-CUTE)")
    parser.add_argument("--provider", choices=["auto", "cloudflare", "horde"], default="auto", help="Image provider (default: auto)")
    parser.add_argument("--date", help="Optional explicit VN schedule date YYYY-MM-DD")
    parser.add_argument("--from-trends", action="store_true", help="Spin topics from live trends instead of evergreen worlds")
    parser.add_argument("--no-llm", action="store_true", help="Skip Cloudflare Llama copywriting and use built-in relatable hook bank")
    parser.add_argument("--dry-run", action="store_true", help="Plan and preview posts without writing files or calling image API")
    args = parser.parse_args()

    ready_count, max_num, scheduled_dates = scan_existing_image_posts()
    print(f"Queue check: ready={ready_count}, max_id={max_num:03d}, min_queue={args.min_queue}")

    if not args.force and args.min_queue > 0 and ready_count >= args.min_queue:
        print(f"SKIP: Queue already has {ready_count} ready post(s) (>= {args.min_queue}).")
        return 0

    target_date_vn = pick_target_date_vn(scheduled_dates, args.date)
    scheduled_at_utc = f"{target_date_vn}T14:00:00Z"  # 21:00 ICT (picked up by 21:17 ICT publish-posts.yml)
    print(f"Target batch: {args.count} post(s) for {target_date_vn} 21:00 ICT ({scheduled_at_utc})")

    spins = run_spin_topics(
        count=args.count,
        style=args.style,
        from_trends=args.from_trends,
        save=not args.dry_run,
    )
    if not spins:
        print("ERROR: spin_topics.py returned no posts.", file=sys.stderr)
        return 1

    created: list[Path] = []
    next_num = max_num + 1

    for idx, sp in enumerate(spins):
        copy = build_copy(sp, slot_idx=idx, use_llm=not args.no_llm)
        post_id = f"{next_num:03d}-{copy['slug']}"
        next_num += 1
        post_dir = POSTS_IMAGES_DIR / target_date_vn / post_id
        img_name = "01.jpg"
        platform = sp["platform"]

        post_data: dict[str, Any] = {
            "id": post_id,
            "title": copy["title"],
            "media_type": "image",
            "style": f"{args.style}. AUTO_DEADPAN",
            "split_2x2_carousel": False,
            "status": args.status,
            "scheduled_at": scheduled_at_utc,
            "caption": copy["caption"],
            "alt_text": copy["alt_text"],
            "hashtags": copy["hashtags"],
            "platforms": [platform],
            "images": [img_name],
            "art_brief": [
                f"{target_date_vn} {platform} — auto-generated deadpan ({sp['world']}, seed={sp['seed_hash']}).",
                sp["final_prompt"],
            ],
        }
        if copy["first_comment"]:
            post_data["first_comment"] = copy["first_comment"]

        if args.dry_run:
            print(f"[DRY-RUN] {post_dir.relative_to(ROOT)} | {platform} | {copy['title']}")
            print(f"          caption: {copy['caption']}")
            print(f"          prompt : {sp['final_prompt'][:120]}...")
            continue

        try:
            img_path = post_dir / "images" / img_name
            flux_prompt = compress_flux_prompt(sp)
            used_provider = generate_artwork(flux_prompt, img_path, args.provider)
            post_file = post_dir / "post.json"
            post_file.write_text(json.dumps(post_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            # Prepare watermarked, platform-sized ready/<platform>/01.jpg
            prepare_media.process_post(post_dir, watermark=True)

            # Validate strictly before accepting
            errs = validate.validate_post(post_file)
            if errs:
                raise RuntimeError("Validation failed: " + "; ".join(errs))

            created.append(post_dir)
            print(f"CREATED [{used_provider}]: {post_dir.relative_to(ROOT)} ({platform}) — {copy['caption']}")
        except Exception as exc:
            print(f"ERROR generating {post_id}: {exc}", file=sys.stderr)
            if post_dir.exists():
                shutil.rmtree(post_dir, ignore_errors=True)

    if args.dry_run:
        print(f"DRY-RUN complete: previewed {len(spins)} post(s).")
        return 0

    if not created:
        print("ERROR: No posts were successfully generated.", file=sys.stderr)
        return 1

    print(f"SUCCESS: Generated and validated {len(created)}/{len(spins)} post(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
