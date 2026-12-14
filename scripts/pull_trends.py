#!/usr/bin/env python3
"""Badgeroff Live Trend Puller — pulls free, zero-API-key viral English relatable & meme topics from:
  1. Reddit RSS (old.reddit.com: r/Showerthoughts, r/AskReddit)
  2. Meme-API (r/memes, r/comics, r/wholesomememes — with real upvote scores)
  3. Bluesky Public Discover ("What's Hot" live viral English posts)
  4. Google Trends US RSS (pop-culture / tech / entertainment — sports & heavy news filtered out)

Saves clean, filtered trends to data/trends/latest.json.

Usage:
  python3 scripts/pull_trends.py              # Pull fresh trends & print top 15
  python3 scripts/pull_trends.py --limit 30   # Keep top 30 filtered trends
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

# Filter out heavy news, politics, violence, tragedies, sports rosters, or Reddit meta posts
BLOCKLIST_RE = re.compile(
    r"\b("
    r"trump|biden|obama|putin|election|senate|congress|parliament|president|democrat|republican|gaza|israel|ukraine|russia|"
    r"murder|killed|killing|shooting|shooter|dead|dies|died|death|suicide|assault|rape|abuse|arrested|prisoner|war|missile|"
    r"nsfw|porn|sex|nude|onlyfans|epstein|lawsuit|indicted|protest|riot|terror|earthquake|crash|fatal|sin vida|"
    r"nfl|nba|mlb|nhl|liga mx|fútbol|futbol|packers|bills|inactives|quarterback|touchdown|playoffs|chivas|toluca|"
    r"upvote|downvote|moderator|subreddit|repost|megathread|weekly thread"
    r")\b",
    re.IGNORECASE,
)


def is_clean_english_topic(title: str) -> bool:
    t = re.sub(r"\s+", " ", title).strip()
    if len(t) < 12 or len(t) > 160:
        return False
    if t.lower() in {"me_irl", "me irl", "meirl", "hmm", "title", "real", "true", "literally me"}:
        return False
    if BLOCKLIST_RE.search(t):
        return False
    # Basic ASCII-dominant check to keep international English feed focused
    ascii_ratio = sum(1 for c in t if ord(c) < 128) / max(1, len(t))
    if ascii_ratio < 0.85:
        return False
    return True


def make_id(source: str, title: str) -> str:
    return hashlib.sha1(f"{source}|{title.lower()}".encode()).hexdigest()[:12]


def fetch_reddit_rss(sub: str, default_world: str, per_sub: int = 12) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    url = f"https://old.reddit.com/r/{sub}/top/.rss?t=day"
    try:
        resp = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=12)
        if resp.status_code != 200:
            return items
        root = ET.fromstring(resp.text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for rank, entry in enumerate(root.findall("atom:entry", ns)[:per_sub], 1):
            title_el = entry.find("atom:title", ns)
            link_el = entry.find("atom:link", ns)
            title = html.unescape((title_el.text or "").strip()) if title_el is not None else ""
            if not is_clean_english_topic(title):
                continue
            items.append({
                "id": make_id(f"reddit/{sub}", title),
                "source": f"reddit/r/{sub}",
                "world_hint": default_world,
                "title": title,
                "score": max(500, 5000 - rank * 300),
                "url": link_el.attrib.get("href", "") if link_el is not None else "",
            })
    except Exception:
        pass
    return items


def fetch_meme_api(sub: str, default_world: str, count: int = 8) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    url = f"https://meme-api.com/gimme/{sub}/{count}"
    try:
        resp = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=12)
        if resp.status_code != 200:
            return items
        for m in resp.json().get("memes", []):
            if m.get("nsfw") or m.get("spoiler"):
                continue
            title = html.unescape(str(m.get("title", "")).strip())
            if not is_clean_english_topic(title):
                continue
            items.append({
                "id": make_id(f"reddit/{sub}", title),
                "source": f"reddit/r/{sub}",
                "world_hint": default_world,
                "title": title,
                "score": int(m.get("ups", 0)),
                "url": m.get("postLink", ""),
            })
    except Exception:
        pass
    return items


def fetch_bluesky_hot(limit: int = 20) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    url = "https://public.api.bsky.app/xrpc/app.bsky.feed.getFeed"
    params = {
        "feed": "at://did:plc:z72i7hdynmk6r22z27h6tvur/app.bsky.feed.generator/whats-hot",
        "limit": limit,
    }
    try:
        resp = requests.get(url, params=params, headers={"User-Agent": BROWSER_UA}, timeout=12)
        if resp.status_code != 200:
            return items
        for entry in resp.json().get("feed", []):
            post = entry.get("post", {})
            rec = post.get("record", {})
            langs = rec.get("langs") or []
            if langs and not any(l.startswith("en") for l in langs):
                continue
            text = re.sub(r"https?://\S+", "", str(rec.get("text", ""))).strip()
            text = re.sub(r"\s+", " ", text)
            if not is_clean_english_topic(text):
                continue
            likes = int(post.get("likeCount", 0))
            reposts = int(post.get("repostCount", 0))
            items.append({
                "id": make_id("bluesky/hot", text),
                "source": "bluesky/whats-hot",
                "world_hint": "everyday_chaos",
                "title": text,
                "score": likes + reposts * 3,
                "url": "",
            })
    except Exception:
        pass
    return items


def fetch_google_trends_us(limit: int = 10) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    url = "https://trends.google.com/trending/rss?geo=US"
    try:
        resp = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=12)
        if resp.status_code != 200:
            return items
        root = ET.fromstring(resp.text)
        ns = {"ht": "https://trends.google.com/trending/rss"}
        for rank, item in enumerate(root.findall(".//item")[:limit], 1):
            title = html.unescape((item.findtext("title") or "").strip())
            news_title = html.unescape(
                item.findtext("ht:news_item/ht:news_item_title", default="", namespaces=ns).strip()
            )
            display = f"{title} — {news_title}" if news_title and len(news_title) <= 95 else title
            if not is_clean_english_topic(display):
                continue
            traffic_raw = item.findtext("ht:approx_traffic", default="", namespaces=ns)
            traffic_num = int(re.sub(r"[^\d]", "", traffic_raw) or "0")
            items.append({
                "id": make_id("google_trends_us", title),
                "source": "google_trends/US",
                "world_hint": "cinema_movies",
                "title": display,
                "score": traffic_num or max(500, 2000 - rank * 100),
                "url": item.findtext("link") or "",
            })
    except Exception:
        pass
    return items


def pull_all_trends(limit: int = 30) -> dict[str, Any]:
    all_items: list[dict[str, Any]] = []
    source_counts: dict[str, int] = {}

    for sub, world in [("Showerthoughts", "everyday_chaos"), ("AskReddit", "everyday_chaos")]:
        fetched = fetch_reddit_rss(sub, world)
        source_counts[f"reddit/r/{sub}"] = len(fetched)
        all_items.extend(fetched)

    for sub, world in [("wholesomememes", "everyday_chaos"), ("comics", "everyday_chaos"), ("memes", "cinema_movies")]:
        fetched = fetch_meme_api(sub, world)
        source_counts[f"reddit/r/{sub}"] = len(fetched)
        all_items.extend(fetched)

    bsky = fetch_bluesky_hot()
    source_counts["bluesky/whats-hot"] = len(bsky)
    all_items.extend(bsky)

    gt = fetch_google_trends_us()
    source_counts["google_trends/US"] = len(gt)
    all_items.extend(gt)

    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in sorted(all_items, key=lambda x: x.get("score", 0), reverse=True):
        if item["id"] not in seen:
            seen.add(item["id"])
            deduped.append(item)

    payload = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_counts": source_counts,
        "total_items": len(deduped[:limit]),
        "trends": deduped[:limit],
    }

    TRENDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    TRENDS_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Pull live free trending relatable/meme topics for Badgeroff.")
    parser.add_argument("--limit", type=int, default=30, help="Max trends to keep (default: 30)")
    args = parser.parse_args()

    payload = pull_all_trends(limit=args.limit)
    print(f"🔥 PULLED {payload['total_items']} CLEAN LIVE TRENDS -> {TRENDS_FILE.relative_to(ROOT)}")
    print("Sources:", ", ".join(f"{k}={v}" for k, v in payload["source_counts"].items()))
    print()
    for idx, t in enumerate(payload["trends"][:15], 1):
        print(f"{idx:2d}. [{t['source']}] (score: {t['score']:,}) {t['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
