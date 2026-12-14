#!/usr/bin/env python3
"""Badgeroff Topic Roulette & Structured Image Prompt Generator.

Spins 4 unique, non-repeating topics (1 per active CI/CD platform: instagram, threads, bluesky, facebook)
and outputs a complete, copy-paste-ready JSON with full Gemini/Imagen-grade image prompts.
(X/Twitter is excluded by default because its API requires Pay-Per-Use credits.)

Usage:
  python3 scripts/spin_topics.py                         # Spin 4 active platforms -> full JSON prompts (default style 7)
  python3 scripts/spin_topics.py --copy                  # Spin & auto-copy JSON to macOS clipboard (pbcopy)
  python3 scripts/spin_topics.py --save                  # Spin & record used hashes in data/topics/used_spins.json
  python3 scripts/spin_topics.py --style 6 --save --copy # Spin using Style 6 (ANIME_90S), save & copy
  python3 scripts/spin_topics.py --include-x             # Optionally include X (5 platforms)
  python3 scripts/spin_topics.py --out batch.json        # Write JSON directly to a file
  python3 scripts/spin_topics.py --format text           # Human-readable preview instead of JSON
  python3 scripts/spin_topics.py --list-worlds           # Show available worlds & corpora pool counts
  python3 scripts/spin_topics.py --list-styles           # Show all 14 visual styles
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOPICS_DIR = ROOT / "data" / "topics"
CORPORA_DIR = TOPICS_DIR / "corpora"
THEMES_FILE = TOPICS_DIR / "themes.json"
USED_FILE = TOPICS_DIR / "used_spins.json"
TRENDS_FILE = ROOT / "data" / "trends" / "latest.json"

PLATFORMS = ["instagram", "threads", "bluesky", "facebook"]
ALL_PLATFORMS = ["instagram", "threads", "bluesky", "x", "facebook"]


def extract_strings(obj: Any) -> list[str]:
    """Recursively pull clean short strings from any dariusk/corpora JSON structure."""
    out: list[str] = []
    if isinstance(obj, str):
        s = obj.strip()
        if 2 <= len(s) <= 80 and not s.startswith("http"):
            out.append(s)
    elif isinstance(obj, list):
        for item in obj:
            out.extend(extract_strings(item))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in {"description", "source", "sources", "meta", "url", "license"}:
                continue
            out.extend(extract_strings(v))
    return out


def load_corpora_pools() -> dict[str, list[str]]:
    pools: dict[str, list[str]] = {}
    if not CORPORA_DIR.is_dir():
        return pools
    for jf in sorted(CORPORA_DIR.glob("*.json")):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        vals = sorted(set(extract_strings(data)))
        if vals:
            pools[jf.stem] = vals
    return pools


def load_used() -> set[str]:
    if not USED_FILE.is_file():
        return set()
    try:
        data = json.loads(USED_FILE.read_text(encoding="utf-8"))
        return set(data.get("used_hashes", []))
    except json.JSONDecodeError:
        return set()


def save_used(used_hashes: set[str], history_entries: list[dict]) -> None:
    existing_history: list[dict] = []
    if USED_FILE.is_file():
        try:
            existing_history = json.loads(USED_FILE.read_text(encoding="utf-8")).get("history", [])
        except json.JSONDecodeError:
            pass
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "total_used": len(used_hashes),
        "used_hashes": sorted(used_hashes),
        "history": (existing_history + history_entries)[-500:],
    }
    USED_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def spin_one(
    worlds: dict[str, list[str]],
    twists: list[str],
    corpora: dict[str, list[str]],
    used: set[str],
    world_filter: str | None = None,
) -> dict[str, str]:
    world_names = [world_filter] if world_filter else list(worlds.keys())
    corpora_keys = list(corpora.keys())

    preferred_corpora = {
        "anime_wibu": ["games_pokemon", "games_street_fighter_ii", "mythology_monsters", "archetypes_character"],
        "gangster_fighting": ["games_wrestling_moves", "games_street_fighter_ii", "humans_occupations", "objects_objects"],
        "cinema_movies": ["film-tv_netflix-categories", "film-tv_popular-movies", "archetypes_character", "mythology_monsters"],
        "music_singing": ["music_genres", "music_instruments", "humans_moods"],
        "everyday_chaos": ["humans_atus_activities", "humans_occupations", "foods_menuItems", "sports_sports", "objects_objects"],
    }

    for _ in range(200):
        world = random.choice(world_names)
        premise = random.choice(worlds[world])
        twist = random.choice(twists)

        flavor_pool = [k for k in preferred_corpora.get(world, []) if k in corpora]
        if corpora_keys:
            pool_name = random.choice(flavor_pool) if (flavor_pool and random.random() < 0.7) else random.choice(corpora_keys)
            wildcard_raw = random.choice(corpora[pool_name])
            wildcard = f"{wildcard_raw} ({pool_name})"
        else:
            wildcard_raw = "a random misplaced prop"
            wildcard = "none"

        mood = random.choice(corpora.get("humans_moods", ["unbothered", "exhausted", "stubborn"]))
        sig = hashlib.sha1(f"{world}|{premise}|{wildcard}".encode()).hexdigest()[:12]
        if sig not in used:
            return {
                "hash": sig,
                "world": world,
                "premise": premise,
                "wildcard": wildcard,
                "wildcard_clean": wildcard_raw,
                "mood": mood,
                "twist": twist,
            }

    raise RuntimeError("Could not find an unused spin combination after 200 attempts.")


def pick_costume(world: str, premise: str, world_costumes: dict[str, list[str]]) -> str:
    options = world_costumes.get(world, ["world-appropriate casual outfit"])
    # Enforce office-tie rule strictly: only allow the necktie option if premise is actually about office/email
    is_office = any(kw in premise.lower() for kw in ("office", "email", "laptop", "reply all", "zoom"))
    filtered = [c for c in options if ("necktie" not in c.lower() or is_office)]
    return random.choice(filtered or options)


def build_comic_4panel_entry(
    slot: int,
    platform: str,
    spin: dict[str, str],
    themes: dict[str, Any],
    style_id: str,
    archetype: dict[str, str],
    costar_key: str,
    lighting_style: str,
    color_palette: str,
) -> dict[str, Any]:
    dna = themes["universe_dna"]
    plat_spec = themes["platform_specs"][platform]
    style = themes["styles"][style_id]
    world = spin["world"]
    core_cast = dna["core_cast"]
    costar = core_cast[costar_key]

    costume = pick_costume(world, spin["premise"], themes["world_costumes"])
    # Keep 4-panel comics in a coherent setting that naturally matches the premise (no clashing random backgrounds)
    environment = f"a single coherent, crudely drawn storytelling environment that naturally fits '{spin['premise']}' (consistent background across all 4 panels)"

    locked_character = f"{dna['character_core']}, wearing {costume}"
    if archetype["id"] == "gang_chaos_chain":
        cast_names = ["Badgeroff (Honey Badger)", "Giraffe", "Crocodile", "Snake"]
        costar_visual_block = (
            f"Co-stars (IDENTICAL crude ugly-cute doodle anatomy in all 4 panels): "
            f"Giraffe ({core_cast['giraffe']['visual_dna']}); "
            f"Crocodile ({core_cast['crocodile']['visual_dna']}); "
            f"Snake ({core_cast['snake']['visual_dna']})."
        )
    else:
        cast_names = ["Badgeroff (Honey Badger)", costar["name"]]
        costar_visual_block = (
            f"Co-star (IDENTICAL crude ugly-cute doodle anatomy in all 4 panels): "
            f"{costar['name']} ({costar['visual_dna']})."
        )

    fmt = {
        "premise": spin["premise"],
        "wildcard_clean": spin["wildcard_clean"],
        "costar_name": costar["name"],
        "costar_role": costar["role"],
    }
    p1 = archetype["panel_1_ki"].format(**fmt)
    p2 = archetype["panel_2_sho"].format(**fmt)
    p3 = archetype["panel_3_ten"].format(**fmt)
    p4 = archetype["panel_4_ketsu"].format(**fmt)

    # For 4-panel comics, allow short 1-3 word hand-lettered speech bubbles (remove the blanket "no speech bubbles" ban)
    comic_negatives = [
        c for c in dict.fromkeys(style["negative_constraints"] + dna["hard_rules"])
        if "speech bubbles" not in c.lower()
    ] + [
        "NO paragraphs or sentences longer than 3 words in speech bubbles",
        "NO scrambled panel order, missing gutters, or uneven panels",
        "NO watermarks, signatures, or brand logos inside the artwork",
    ]

    split_carousel = False

    final_prompt = (
        f"A four-panel comic strip arranged in a strict symmetrical 2x2 grid layout (1:1 square), "
        f"with thick wobbly black hand-drawn panel borders and wide clean white gutters cleanly separating all four equal quadrants, "
        f"read left to right, top to bottom. "
        f"Art Style: {style['medium']} ({style['style_keywords']}). "
        f"Locked Main Character (IDENTICAL appearance in all 4 panels): {locked_character}. "
        f"{costar_visual_block} "
        f"Shared World Setting: {environment}. "
        f"- Panel 1 (Top-Left — Setup): {p1} "
        f"- Panel 2 (Top-Right — Escalation): {p2} "
        f"- Panel 3 (Bottom-Left — Twist): {p3} "
        f"- Panel 4 (Bottom-Right — Punchline): {p4} "
        f"Lighting & Color (consistent across all 4 panels): {lighting_style}, colored in {color_palette}. "
        f"Speech Bubbles: simple crude white hand-drawn bubbles with thick black outlines and maximum 1-3 crisp legible English words (or silent '...' / '!' / '?'). "
        f"Strict Avoid: {', '.join(comic_negatives)}."
    )

    return {
        "slot": slot,
        "platform": platform,
        "format_type": "comic_4panel",
        "split_2x2_carousel": split_carousel,
        "cast": cast_names,
        "seed_hash": spin["hash"],
        "world": world,
        "idea": {
            "premise": spin["premise"],
            "wildcard": spin["wildcard"],
            "mood": spin["mood"],
            "archetype": archetype["name"],
        },
        "comic_script": {
            "layout": "2x2 symmetrical grid (Top-Left -> Top-Right -> Bottom-Left -> Bottom-Right)",
            "delivery": "Auto-sliced into 4-slide Instagram Carousel by prepare_media.py" if split_carousel else "Published as 1 single 2x2 comic grid image",
            "locked_character": locked_character,
            "co_stars": costar_visual_block,
            "panel_1_ki": p1,
            "panel_2_sho": p2,
            "panel_3_ten": p3,
            "panel_4_ketsu": p4,
        },
        "final_prompt": final_prompt,
        "caption_direction": {
            "language": "English (100%)",
            "platform_tone": plat_spec["caption_tone"],
            "rule": "NEVER spoil Panel 4! Write a 3-7 word English emotional hook or dry ironic anchor (e.g. 'Day 1 of the fitness journey. ->', 'He tried his best.', 'Quietly thriving.').",
            "alt_text_required": True,
        },
    }


def build_post_prompt_entry(
    slot: int,
    platform: str,
    spin: dict[str, str],
    themes: dict[str, Any],
    style_id: str,
    costar_key: str,
    shot_type: str,
    camera_angle: str,
    framing: str,
    lighting_style: str,
    color_palette: str,
) -> dict[str, Any]:
    dna = themes["universe_dna"]
    plat_spec = themes["platform_specs"][platform]
    style = themes["styles"][style_id]
    world = spin["world"]
    costar = dna["core_cast"][costar_key]

    costume = pick_costume(world, spin["premise"], themes["world_costumes"])
    # Keep 4-panel comics in a coherent setting that naturally matches the premise (no clashing random backgrounds)
    environment = f"a single coherent, crudely drawn storytelling environment that naturally fits '{spin['premise']}' (consistent background across all 4 panels)"

    action_and_pose = (
        f"In the middle of '{spin['premise']}', Badgeroff {spin['twist']}, while co-star {costar['name']} "
        f"({costar['role']}) reacts dramatically right beside him. "
        f"Naturally incorporate the absurd wildcard detail '{spin['wildcard_clean']}' into the physical comedy of the scene."
    )
    expression = (
        f"Tiny wide-set vacant black dot eyes (• _ •) radiating '{spin['mood']}' deadpan energy, "
        f"completely unfazed while chaos erupts around him."
    )

    negative_constraints = list(dict.fromkeys(style["negative_constraints"] + dna["hard_rules"]))

    prompt_schema = {
        "image_metadata": {
            "aspect_ratio": plat_spec["aspect_ratio"],
            "target_resolution": plat_spec["resolution"],
            "style_code": style["code"],
            "medium": style["medium"],
        },
        "subject": {
            "core_subject": dna["character_core"],
            "co_star": f"{costar['name']}: {costar['visual_dna']}",
            "supporting_cast_rule": dna["supporting_cast_rule"],
            "costume_and_props": f"Wearing {costume}; wildcard prop/element: {spin['wildcard_clean']}.",
            "action_and_pose": action_and_pose,
            "expression": expression,
        },
        "environment": {
            "location": environment,
            "storytelling_details": (
                f"Full messy storytelling background matching the '{world}' world with crude background gags, "
                f"clutter, and supporting animal doodle characters reacting dramatically."
            ),
        },
        "camera_and_composition": {
            "shot_type": shot_type,
            "camera_angle": camera_angle,
            "framing": framing,
        },
        "lighting_and_atmosphere": {
            "lighting_style": lighting_style,
            "color_palette": color_palette,
            "mood": f"Hilariously awkward, chaotic, deadpan '{spin['mood']}' comedy",
        },
        "negative_constraints": negative_constraints,
    }

    # Synthesize a natural-language narrative paragraph (best practice for Gemini / Imagen / Nano Banana)
    angle_article = "an" if camera_angle[0].lower() in "aeiou" else "a"
    final_prompt = (
        f"{style['medium']} ({style['style_keywords']}), formatted in {plat_spec['aspect_ratio']} aspect ratio. "
        f"Camera & Composition: {shot_type}, captured from {angle_article} {camera_angle}, using {framing}. "
        f"Subject: {dna['character_core']}, wearing {costume}. "
        f"Co-Star: {costar['name']} ({costar['visual_dna']}). "
        f"Action & Story: {action_and_pose} {expression} "
        f"Environment: Set inside a {environment}, packed with crudely drawn storytelling props and background animal doodle characters "
        f"({dna['supporting_cast_rule']}). "
        f"Lighting & Color: {lighting_style}, colored in {color_palette}. "
        f"Strict Avoid: {', '.join(negative_constraints)}."
    )

    relatable_hook = random.choice(themes.get("relatable_caption_angles", ["My last two brain cells on Monday morning."]))

    return {
        "slot": slot,
        "platform": platform,
        "format_type": "single_panel",
        "split_2x2_carousel": False,
        "cast": ["Badgeroff (Honey Badger)", costar["name"]],
        "seed_hash": spin["hash"],
        "world": world,
        "idea": {
            "premise": spin["premise"],
            "wildcard": spin["wildcard"],
            "mood": spin["mood"],
            "twist": f"Badgeroff {spin['twist']}",
        },
        "image_prompt_schema": prompt_schema,
        "final_prompt": final_prompt,
        "caption_direction": {
            "language": "English (100%)",
            "formula": "Deadpan Absurd Image (Vô tri) × Hyper-Relatable Real-Life Caption (Rất đời)",
            "relatable_hook_seed": relatable_hook,
            "platform_tone": plat_spec["caption_tone"],
            "rule": "NEVER narrate the picture literally! Pair the absurd deadpan image with a painfully relatable everyday-life English caption (adapt the 'relatable_hook_seed' or write a sharper one).",
            "alt_text_required": True,
        },
    }


def copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Spin non-repeating Badgeroff platform topics and output full JSON image prompts."
    )
    parser.add_argument("--batch", type=int, default=None, help="Number of posts to spin (default: 4 active CI/CD platforms, or 5 with --include-x)")
    parser.add_argument(
        "--mode",
        choices=["deadpan", "mix", "comic4", "single"],
        default="deadpan",
        help="Content format mode: deadpan (all 4 platforms = absurd text-free art × real-life relatable captions, works with Cloudflare Flux & Nano Banana), mix (IG & FB = 4-panel comic, Threads & Bluesky = single), comic4, or single. Default: deadpan",
    )
    parser.add_argument("--include-x", action="store_true", help="Include X (Twitter) even though CI/CD auto-publish is paused on X")
    parser.add_argument(
        "--from-trends",
        action="store_true",
        help="Use live trending topics from data/trends/latest.json (auto-pulls if missing) instead of random static premises",
    )
    parser.add_argument("--style", default="7", help="Visual style code 1-14 from STYLE_CATALOG.md (default: 7 = TRUE UGLY-CUTE)")
    parser.add_argument("--world", help="Force a specific world (e.g. anime_wibu, gangster_fighting, cinema_movies)")
    parser.add_argument("--format", choices=["json", "text"], default="json", help="Output format (default: json)")
    parser.add_argument("--out", help="Optional path to save output JSON/text file")
    parser.add_argument("--copy", action="store_true", help="Copy output directly to macOS clipboard via pbcopy")
    parser.add_argument("--save", action="store_true", help="Record spun hashes in data/topics/used_spins.json")
    parser.add_argument("--list-worlds", action="store_true", help="Show available worlds & corpora pool counts")
    parser.add_argument("--list-styles", action="store_true", help="Show all 14 visual style codes")
    args = parser.parse_args()

    themes = json.loads(THEMES_FILE.read_text(encoding="utf-8"))
    worlds: dict[str, list[str]] = themes["worlds"]
    twists: list[str] = themes["badgeroff_twists"]
    styles: dict[str, Any] = themes["styles"]
    corpora = load_corpora_pools()

    if args.list_worlds:
        print("=== Curated Worlds ===")
        for w, items in worlds.items():
            print(f"  - {w}: {len(items)} premises")
        print("\n=== Pulled dariusk/corpora Pools ===")
        total_items = 0
        for k, vals in corpora.items():
            print(f"  - {k}: {len(vals)} items")
            total_items += len(vals)
        print(f"\nTotal corpora elements: {total_items:,} (millions of unique combinations)")
        return 0

    if args.list_styles:
        print("=== Badgeroff 14 Visual Styles ===")
        for sid, sdata in sorted(styles.items(), key=lambda kv: int(kv[0])):
            marker = "  <-- DEFAULT (UNIVERSE DNA #1)" if sid == "7" else ""
            print(f"  {sdata['code']}: {sdata['medium']}{marker}")
        return 0

    style_id = str(args.style)
    if style_id not in styles:
        print(f"Unknown style '{style_id}'. Use --list-styles (valid: 1-14).", file=sys.stderr)
        return 1

    if args.world and args.world not in worlds:
        print(f"Unknown world '{args.world}'. Available: {', '.join(worlds.keys())}", file=sys.stderr)
        return 1

    used = load_used()

    # Shuffle visual variety pools so every platform in the batch gets a distinct world, camera, angle, lighting & palette
    world_cycle = list(worlds.keys())
    shot_cycle = list(themes["camera_and_composition"]["shot_types"])
    angle_cycle = list(themes["camera_and_composition"]["camera_angles"])
    framing_cycle = list(themes["camera_and_composition"]["framings"])
    lighting_cycle = list(themes["lighting_and_atmosphere"]["lighting_styles"])
    palette_cycle = list(themes["lighting_and_atmosphere"]["color_palettes"])
    archetype_cycle = list(themes["comic_archetypes"])
    costar_cycle = list(themes["universe_dna"]["core_cast"].keys())

    for pool in (world_cycle, shot_cycle, angle_cycle, framing_cycle, lighting_cycle, palette_cycle, archetype_cycle, costar_cycle):
        random.shuffle(pool)

    raw_spins: list[dict[str, str]] = []
    prompt_posts: list[dict[str, Any]] = []

    active_platforms = ALL_PLATFORMS if args.include_x else PLATFORMS
    batch_size = args.batch if args.batch is not None else len(active_platforms)
    comic_idx = 0

    trend_pool: list[dict[str, Any]] = []
    if args.from_trends:
        if not TRENDS_FILE.is_file():
            from pull_trends import pull_all_trends
            pull_all_trends()
        trend_data = json.loads(TRENDS_FILE.read_text(encoding="utf-8"))
        trend_pool = [t for t in trend_data.get("trends", []) if t.get("id") not in used]
        if len(trend_pool) < batch_size:
            trend_pool = trend_data.get("trends", [])

    for i in range(batch_size):
        chosen_world = args.world or world_cycle[i % len(world_cycle)]
        platform = active_platforms[i % len(active_platforms)]
        costar_key = costar_cycle[i % len(costar_cycle)]
        if args.from_trends and trend_pool:
            t_item = trend_pool[i % len(trend_pool)]
            chosen_world = args.world or t_item.get("world_hint", chosen_world)
            if chosen_world not in worlds:
                chosen_world = "everyday_chaos"
            spin = {
                "hash": t_item["id"],
                "world": chosen_world,
                "premise": t_item["title"],
                "wildcard": f"live trend from {t_item['source']} (score: {t_item.get('score', 0)})",
                "wildcard_clean": t_item["title"],
                "mood": random.choice(corpora.get("humans_moods", ["unbothered", "exhausted", "stubborn"])),
                "twist": random.choice(twists),
            }
        else:
            spin = spin_one(worlds, twists, corpora, used, world_filter=chosen_world)
        used.add(spin["hash"])
        raw_spins.append({**spin, "platform": platform, "costar": costar_key})

        use_comic = (args.mode == "comic4") or (args.mode == "mix" and platform in {"instagram", "facebook"})
        if use_comic:
            entry = build_comic_4panel_entry(
                slot=i + 1,
                platform=platform,
                spin=spin,
                themes=themes,
                style_id=style_id,
                archetype=archetype_cycle[comic_idx % len(archetype_cycle)],
                costar_key=costar_key,
                lighting_style=lighting_cycle[i % len(lighting_cycle)],
                color_palette=palette_cycle[i % len(palette_cycle)],
            )
            comic_idx += 1
        else:
            entry = build_post_prompt_entry(
                slot=i + 1,
                platform=platform,
                spin=spin,
                themes=themes,
                style_id=style_id,
                costar_key=costar_key,
                shot_type=shot_cycle[i % len(shot_cycle)],
                camera_angle=angle_cycle[i % len(angle_cycle)],
                framing=framing_cycle[i % len(framing_cycle)],
                lighting_style=lighting_cycle[i % len(lighting_cycle)],
                color_palette=palette_cycle[i % len(palette_cycle)],
            )
        prompt_posts.append(entry)

    ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    batch_payload = {
        "batch_meta": {
            "brand": "Badgeroff (@badgeroff)",
            "generated_at_utc": ts,
            "mode": args.mode,
            "style_code": styles[style_id]["code"],
            "total_posts": len(prompt_posts),
            "ai_execution_instructions": [
                "Generate each post strictly ONE AT A TIME sequentially (NEVER parallel).",
                "100% Text-to-Image fresh from scratch using each post's 'final_prompt' — NEVER pass any existing image as input/reference.",
                "Stop immediately on 429 RESOURCE_EXHAUSTED (do not retry).",
                "Save each artwork into posts/images/NNN-slug/images/ with status='draft' and 'split_2x2_carousel': false (always 1 single 2x2 grid image, NO carousel slicing), run scripts/prepare_media.py for @badgeroff corner watermark, update docs/IDEA_LEDGER.md, and WAIT for explicit user confirmation before publishing."
            ],
        },
        "posts": prompt_posts,
    }

    if args.format == "json":
        output_text = json.dumps(batch_payload, indent=2, ensure_ascii=False)
    else:
        lines = [f"🎰 BADGEROFF TOPIC ROULETTE — {len(prompt_posts)} FRESH PROMPTS (mode={args.mode}, {styles[style_id]['code']})\n"]
        for p in prompt_posts:
            ratio = "1:1 (2x2 comic)" if p["format_type"] == "comic_4panel" else p["image_prompt_schema"]["image_metadata"]["aspect_ratio"]
            lines.append(f"{p['slot']}. [{p['platform'].upper()} | {p['format_type']}] World: {p['world']} (seed: {p['seed_hash']})")
            lines.append(f"   • Ratio  : {ratio}")
            lines.append(f"   • Idea   : {p['idea']['premise']} | Wildcard: {p['idea']['wildcard']}")
            lines.append(f"   • Prompt : {p['final_prompt']}\n")
        output_text = "\n".join(lines)

    if args.out:
        out_path = Path(args.out)
        out_path.write_text(output_text + "\n", encoding="utf-8")
        print(f"Saved batch to {out_path}", file=sys.stderr)

    if args.copy:
        ok = copy_to_clipboard(output_text)
        msg = "Copied JSON batch to macOS clipboard (Cmd+V to paste)!" if ok else "Warning: pbcopy unavailable."
        print(msg, file=sys.stderr)

    if args.save:
        save_used(used, [{**r, "spun_at": ts} for r in raw_spins])
        print(f"Recorded {len(raw_spins)} spin(s) in {USED_FILE.relative_to(ROOT)}.", file=sys.stderr)

    print(output_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
