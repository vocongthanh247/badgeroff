#!/usr/bin/env python3
"""Badgeroff Topic Roulette — spins fresh, non-repeating content ideas from dariusk/corpora + multi-genre theme banks.

Usage:
  python3 scripts/spin_topics.py --batch 5            # Spin 5 unique ideas for all 5 platforms (preview only)
  python3 scripts/spin_topics.py --batch 5 --save     # Spin & record used seeds in data/topics/used_spins.json
  python3 scripts/spin_topics.py --world anime_wibu   # Spin 1 idea from a specific world
  python3 scripts/spin_topics.py --list-worlds        # List all available worlds/categories
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOPICS_DIR = ROOT / "data" / "topics"
CORPORA_DIR = TOPICS_DIR / "corpora"
THEMES_FILE = TOPICS_DIR / "themes.json"
USED_FILE = TOPICS_DIR / "used_spins.json"

PLATFORMS = ["instagram", "threads", "bluesky", "x", "facebook"]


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

    # Map worlds to favorite corpora flavor pools (with random wildcard fallback!)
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

        # Pick 1 corpora wildcard element (70% matching world flavor, 30% pure wild cross-over!)
        flavor_pool = [k for k in preferred_corpora.get(world, []) if k in corpora]
        if corpora_keys:
            pool_name = random.choice(flavor_pool) if (flavor_pool and random.random() < 0.7) else random.choice(corpora_keys)
            wildcard = f"{random.choice(corpora[pool_name])} ({pool_name})"
        else:
            wildcard = "none"

        mood = random.choice(corpora.get("humans_moods", ["unbothered", "exhausted", "stubborn"]))
        sig = hashlib.sha1(f"{world}|{premise}|{wildcard}".encode()).hexdigest()[:12]
        if sig not in used:
            return {
                "hash": sig,
                "world": world,
                "premise": premise,
                "wildcard": wildcard,
                "mood": mood,
                "twist": twist,
            }

    raise RuntimeError("Could not find an unused spin combination after 200 attempts.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Spin random non-repeating Badgeroff content topics.")
    parser.add_argument("--batch", type=int, default=5, help="Number of unique ideas to spin (default: 5)")
    parser.add_argument("--world", help="Force a specific world (e.g. anime_wibu, gangster_fighting, cinema_movies)")
    parser.add_argument("--save", action="store_true", help="Record spun hashes in data/topics/used_spins.json")
    parser.add_argument("--list-worlds", action="store_true", help="Show available worlds & corpora pool counts")
    args = parser.parse_args()

    themes = json.loads(THEMES_FILE.read_text(encoding="utf-8"))
    worlds: dict[str, list[str]] = themes["worlds"]
    twists: list[str] = themes["badgeroff_twists"]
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

    if args.world and args.world not in worlds:
        print(f"Unknown world '{args.world}'. Available: {', '.join(worlds.keys())}")
        return 1

    used = load_used()
    results = []
    # Rotate across distinct worlds when spinning a batch so all 5 platforms feel wildly different!
    world_cycle = list(worlds.keys())
    random.shuffle(world_cycle)

    for i in range(args.batch):
        chosen_world = args.world or world_cycle[i % len(world_cycle)]
        item = spin_one(worlds, twists, corpora, used, world_filter=chosen_world)
        item["platform"] = PLATFORMS[i % len(PLATFORMS)]
        used.add(item["hash"])
        results.append(item)

    print(f"🎰 BADGEROFF TOPIC ROULETTE — {len(results)} FRESH IDEAS (0 duplicates)\n")
    for idx, r in enumerate(results, 1):
        print(f"{idx}. [{r['platform'].upper()}] World: {r['world']}  (seed: {r['hash']})")
        print(f"   • Premise  : {r['premise']}")
        print(f"   • Wildcard : {r['wildcard']}")
        print(f"   • Mood     : {r['mood']}")
        print(f"   • Twist    : Badgeroff {r['twist']}\n")

    if args.save:
        ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        save_used(used, [{**r, "spun_at": ts} for r in results])
        print(f"Saved {len(results)} spin(s) to {USED_FILE.relative_to(ROOT)}.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
