#!/usr/bin/env python3
"""Badgeroff REAL Global Trend Puller — pulls unmistakable, recognizable global trends (ZERO API keys):
  1. Imgflip Top 100 Viral Meme Formats (iconic meme templates everyone recognizes in 1 second)
  2. AniList Live Trending Anime (GraphQL TRENDING_DESC — hottest anime being watched right now)
  3. IGN Entertainment & Gaming RSS (hottest new movies, TV shows & video games right now)
  4. Apple Music US Top 10 Most-Played Songs (hottest pop/rap songs right now)
  5. Google Trends US RSS (live US search spikes, filtered to remove sports rosters & heavy news)

Saves clean, ready-to-parody trends to data/trends/latest.json.

Usage:
  python3 scripts/pull_trends.py              # Pull fresh real trends & print top picks
  python3 scripts/pull_trends.py --limit 30   # Keep top 30 trends
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
TRENDS_FILE = ROOT / "data" / "trends" / "latest.json"

BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

BLOCKLIST_RE = re.compile(
    r"\b("
    r"trump|biden|obama|putin|election|senate|congress|parliament|president|democrat|republican|gaza|israel|ukraine|russia|"
    r"murder|killed|killing|shooting|shooter|dead|dies|died|death|suicide|assault|rape|abuse|arrested|war|missile|"
    r"nsfw|porn|sex|nude|onlyfans|epstein|lawsuit|indicted|protest|riot|terror|earthquake|crash|fatal|sin vida|"
    r"nfl|nba|mlb|nhl|liga mx|fútbol|futbol|packers|bills|inactives|quarterback|touchdown|playoffs|chivas|toluca|"
    r"deal|deals|discount|sale|price drop|best buy|amazon prime|review:|daily deals"
    r")\b",
    re.IGNORECASE,
)


def is_clean(text: str) -> bool:
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) < 4 or len(t) > 140:
        return False
    if BLOCKLIST_RE.search(t):
        return False
    ascii_ratio = sum(1 for c in t if ord(c) < 128) / max(1, len(t))
    return ascii_ratio >= 0.85


def make_id(source: str, title: str) -> str:
    return hashlib.sha1(f"{source}|{title.lower()}".encode()).hexdigest()[:12]


def fetch_imgflip_memes(limit: int = 12) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        r = requests.get("https://api.imgflip.com/get_memes", headers={"User-Agent": BROWSER_UA}, timeout=12)
        if r.status_code != 200:
            return items
        memes = r.json().get("data", {}).get("memes", [])[:limit]
        for rank, m in enumerate(memes, 1):
            name = str(m.get("name", "")).strip()
            if not is_clean(name):
                continue
            items.append({
                "id": make_id("imgflip", name),
                "source": "meme_format/imgflip",
                "world_hint": "everyday_chaos",
                "title": f"Recreating the viral '{name}' meme format with Badgeroff, Giraffe, Crocodile & Snake",
                "trend_name": name,
                "score": 10000 - rank * 250,
                "url": m.get("url", ""),
            })
    except Exception:
        pass
    return items


def fetch_anilist_trending(limit: int = 8) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    query = """
    query ($perPage: Int) {
      Page(page: 1, perPage: $perPage) {
        media(sort: TRENDING_DESC, type: ANIME, isAdult: false) {
          title { english romaji }
          trending
          siteUrl
        }
      }
    }
    """
    try:
        r = requests.post(
            "https://graphql.anilist.co",
            json={"query": query, "variables": {"perPage": limit}},
            headers={"User-Agent": BROWSER_UA},
            timeout=12,
        )
        if r.status_code != 200:
            return items
        media = r.json().get("data", {}).get("Page", {}).get("media", [])
        for m in media:
            title_obj = m.get("title") or {}
            name = (title_obj.get("english") or title_obj.get("romaji") or "").strip()
            if not is_clean(name):
                continue
            items.append({
                "id": make_id("anilist", name),
                "source": "anime_trending/anilist",
                "world_hint": "anime_wibu",
                "title": f"Trending Anime Parody: '{name}' — Badgeroff & friends cosplay and ruin the dramatic scene",
                "trend_name": name,
                "score": int(m.get("trending", 0)) * 40 + 4000,
                "url": m.get("siteUrl", ""),
            })
    except Exception:
        pass
    return items


def fetch_ign_entertainment(limit: int = 8) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        r = requests.get("https://feeds.feedburner.com/ign/all", headers={"User-Agent": BROWSER_UA}, timeout=12)
        if r.status_code != 200:
            return items
        root = ET.fromstring(r.text)
        count = 0
        for item in root.findall(".//item"):
            if count >= limit:
                break
            title = html.unescape((item.findtext("title") or "").strip())
            if not is_clean(title):
                continue
            count += 1
            items.append({
                "id": make_id("ign", title),
                "source": "movies_games/ign",
                "world_hint": "cinema_movies",
                "title": f"Pop-Culture / Gaming Trend: {title}",
                "trend_name": title,
                "score": 6500 - count * 200,
                "url": item.findtext("link") or "",
            })
    except Exception:
        pass
    return items


def fetch_apple_top_songs(limit: int = 6) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        r = requests.get(
            "https://rss.applemarketingtools.com/api/v2/us/music/most-played/10/songs.json",
            headers={"User-Agent": BROWSER_UA},
            timeout=12,
        )
        if r.status_code != 200:
            return items
        results = r.json().get("feed", {}).get("results", [])[:limit]
        for rank, s in enumerate(results, 1):
            song = str(s.get("name", "")).strip()
            artist = str(s.get("artistName", "")).strip()
            label = f"{song} by {artist}"
            if not is_clean(label):
                continue
            items.append({
                "id": make_id("apple_music", label),
                "source": "music_chart/apple_us",
                "world_hint": "music_singing",
                "title": f"US #1 Hit Song Parody: '{song}' ({artist}) — Badgeroff & friends singing it terribly at 2 AM",
                "trend_name": label,
                "score": 6000 - rank * 250,
                "url": s.get("url", ""),
            })
    except Exception:
        pass
    return items


def fetch_google_trends_us(limit: int = 6) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        r = requests.get("https://trends.google.com/trending/rss?geo=US", headers={"User-Agent": BROWSER_UA}, timeout=12)
        if r.status_code != 200:
            return items
        root = ET.fromstring(r.text)
        ns = {"ht": "https://trends.google.com/trending/rss"}
        count = 0
        for item in root.findall(".//item"):
            if count >= limit:
                break
            title = html.unescape((item.findtext("title") or "").strip())
            news_title = html.unescape(
                item.findtext("ht:news_item/ht:news_item_title", default="", namespaces=ns).strip()
            )
            display = f"{title} — {news_title}" if news_title and len(news_title) <= 95 else title
            if not is_clean(display):
                continue
            count += 1
            traffic_raw = item.findtext("ht:approx_traffic", default="", namespaces=ns)
            traffic_num = int(re.sub(r"[^\d]", "", traffic_raw) or "0")
            items.append({
                "id": make_id("google_trends_us", title),
                "source": "google_trends/US",
                "world_hint": "cinema_movies",
                "title": f"Google US Search Trend: {display}",
                "trend_name": title,
                "score": traffic_num or (5000 - count * 200),
                "url": item.findtext("link") or "",
            })
    except Exception:
        pass
    return items


def pull_all_trends(limit: int = 32) -> dict[str, Any]:
    buckets = [
        ("meme_format/imgflip", fetch_imgflip_memes(10)),
        ("anime_trending/anilist", fetch_anilist_trending(8)),
        ("movies_games/ign", fetch_ign_entertainment(8)),
        ("music_chart/apple_us", fetch_apple_top_songs(6)),
        ("google_trends/US", fetch_google_trends_us(6)),
    ]

    source_counts = {name: len(items) for name, items in buckets}

    # Interleave across all 5 categories so top picks always have a balanced mix of Meme, Anime, Gaming/Movies, Music & Search!
    interleaved: list[dict[str, Any]] = []
    seen: set[str] = set()
    max_len = max((len(items) for _, items in buckets), default=0)
    for idx in range(max_len):
        for _, items in buckets:
            if idx < len(items):
                it = items[idx]
                if it["id"] not in seen:
                    seen.add(it["id"])
                    interleaved.append(it)

    payload = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_counts": source_counts,
        "total_items": len(interleaved[:limit]),
        "trends": interleaved[:limit],
    }

    TRENDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    TRENDS_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Pull real global Meme, Anime, Gaming/Movie, Music & Search trends.")
    parser.add_argument("--limit", type=int, default=32, help="Max trends to keep (default: 32)")
    args = parser.parse_args()

    payload = pull_all_trends(limit=args.limit)
    print(f"🔥 PULLED {payload['total_items']} REAL GLOBAL TRENDS -> {TRENDS_FILE.relative_to(ROOT)}")
    print("Sources:", ", ".join(f"{k}={v}" for k, v in payload["source_counts"].items()))
    print()
    for idx, t in enumerate(payload["trends"][:15], 1):
        print(f"{idx:2d}. [{t['source']}] {t['trend_name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
