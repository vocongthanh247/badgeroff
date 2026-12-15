#!/usr/bin/env python3
"""Badgeroff Multi-Platform Analytics Monitor (Instagram, Facebook, Threads, Bluesky).

Pulls live follower counts, views/reach, and per-post engagement across all 4 active channels,
records historical snapshots in data/metrics/history.json, and writes a clean dashboard to docs/ANALYTICS.md.

Usage:
  python3 scripts/monitor_metrics.py            # Print live metrics summary to terminal
  python3 scripts/monitor_metrics.py --write    # Also save snapshot to history.json & update docs/ANALYTICS.md
"""

from __future__ import annotations

import argparse
import json
import os
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore", message=".*urllib3 v2 only supports OpenSSL.*")
import requests

ROOT = Path(__file__).resolve().parent.parent
HISTORY_FILE = ROOT / "data" / "metrics" / "history.json"
DASHBOARD_FILE = ROOT / "docs" / "ANALYTICS.md"
ICT = timezone(timedelta(hours=7))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def safe_get(url: str, params: dict[str, Any] | None = None, timeout: int = 20) -> dict[str, Any]:
    try:
        r = requests.get(url, params=params, timeout=timeout)
        if r.ok:
            return r.json()
        return {"_error": f"HTTP {r.status_code}: {r.text[:160]}"}
    except Exception as exc:
        return {"_error": str(exc)}


def fetch_instagram() -> dict[str, Any]:
    ig_id = os.getenv("META_IG_USER_ID", "").strip()
    token = os.getenv("META_ACCESS_TOKEN", "").strip()
    ver = os.getenv("META_API_VERSION", "v27.0")
    if not ig_id or not token:
        return {"platform": "instagram", "status": "unconfigured"}

    base = f"https://graph.facebook.com/{ver}"
    prof = safe_get(f"{base}/{ig_id}", {"fields": "username,followers_count,media_count", "access_token": token})
    if "_error" in prof:
        return {"platform": "instagram", "status": "error", "error": prof["_error"]}

    media_res = safe_get(
        f"{base}/{ig_id}/media",
        {"fields": "id,caption,timestamp,like_count,comments_count,permalink", "limit": 10, "access_token": token},
    )
    posts: list[dict[str, Any]] = []
    total_views = 0
    total_likes = 0
    total_comments = 0

    for m in media_res.get("data", []):
        mid = m["id"]
        views = 0
        reach = 0
        # Try Instagram v22+ 'views' + 'reach' insights
        ins = safe_get(f"{base}/{mid}/insights", {"metric": "views,reach", "access_token": token})
        if "_error" in ins:
            ins = safe_get(f"{base}/{mid}/insights", {"metric": "reach", "access_token": token})
        for metric in ins.get("data", []):
            val = (metric.get("values") or [{}])[0].get("value", 0)
            if metric.get("name") == "views":
                views = int(val)
            elif metric.get("name") == "reach":
                reach = int(val)

        likes = int(m.get("like_count", 0))
        comments = int(m.get("comments_count", 0))
        total_views += views or reach
        total_likes += likes
        total_comments += comments
        posts.append({
            "platform": "instagram",
            "id": mid,
            "caption": (m.get("caption") or "").splitlines()[0][:65],
            "timestamp": m.get("timestamp", ""),
            "views": views or reach,
            "likes": likes,
            "comments": comments,
            "shares": 0,
            "url": m.get("permalink", ""),
        })

    return {
        "platform": "instagram",
        "status": "ok",
        "handle": f"@{prof.get('username', 'badgeroff')}",
        "followers": int(prof.get("followers_count", 0)),
        "posts_count": int(prof.get("media_count", len(posts))),
        "total_views": total_views,
        "total_likes": total_likes,
        "total_comments": total_comments,
        "total_shares": 0,
        "posts": posts,
    }


def fetch_facebook() -> dict[str, Any]:
    page_id = os.getenv("META_PAGE_ID", "").strip()
    token = os.getenv("META_ACCESS_TOKEN", "").strip()
    ver = os.getenv("META_API_VERSION", "v27.0")
    if not page_id or not token:
        return {"platform": "facebook", "status": "unconfigured"}

    base = f"https://graph.facebook.com/{ver}"
    prof = safe_get(f"{base}/{page_id}", {"fields": "name,followers_count,fan_count", "access_token": token})
    if "_error" in prof:
        return {"platform": "facebook", "status": "error", "error": prof["_error"]}

    feed = safe_get(
        f"{base}/{page_id}/published_posts",
        {
            "fields": "id,message,created_time,permalink_url,shares,likes.summary(true),comments.summary(true)",
            "limit": 10,
            "access_token": token,
        },
    )
    raw_items = feed.get("data", [])
    if "_error" in feed or not any((p.get("message") or "").strip() for p in raw_items):
        photos = safe_get(
            f"{base}/{page_id}/photos",
            {"type": "uploaded", "fields": "id,name,created_time,link", "limit": 10, "access_token": token},
        )
        raw_items = [
            {
                "id": ph["id"],
                "message": ph.get("name", ""),
                "created_time": ph.get("created_time", ""),
                "permalink_url": ph.get("link", ""),
            }
            for ph in photos.get("data", [])
            if (ph.get("name") or "").strip()
        ]

    posts: list[dict[str, Any]] = []
    total_views = 0
    total_likes = 0
    total_comments = 0
    total_shares = 0

    for p in raw_items:
        msg = (p.get("message") or "").strip()
        if not msg:
            continue  # Skip empty avatar/cover system updates
        pid = p["id"]
        views = 0
        ins = safe_get(f"{base}/{pid}/insights", {"metric": "post_impressions_unique", "access_token": token})
        for metric in ins.get("data", []):
            vals = metric.get("values") or []
            if vals:
                views = int(vals[0].get("value", 0))

        likes = int((p.get("likes") or {}).get("summary", {}).get("total_count", 0))
        comments = int((p.get("comments") or {}).get("summary", {}).get("total_count", 0))
        shares = int((p.get("shares") or {}).get("count", 0))
        total_views += views
        total_likes += likes
        total_comments += comments
        total_shares += shares
        posts.append({
            "platform": "facebook",
            "id": pid,
            "caption": msg.splitlines()[0][:65],
            "timestamp": p.get("created_time", ""),
            "views": views,
            "likes": likes,
            "comments": comments,
            "shares": shares,
            "url": p.get("permalink_url", ""),
        })

    return {
        "platform": "facebook",
        "status": "ok",
        "handle": prof.get("name", "Badgeroff"),
        "followers": int(prof.get("followers_count") or prof.get("fan_count") or 0),
        "posts_count": len(posts),
        "total_views": total_views,
        "total_likes": total_likes,
        "total_comments": total_comments,
        "total_shares": total_shares,
        "posts": posts,
    }


def fetch_threads() -> dict[str, Any]:
    uid = os.getenv("THREADS_USER_ID", "").strip()
    token = os.getenv("THREADS_ACCESS_TOKEN", "").strip()
    if not uid or not token:
        return {"platform": "threads", "status": "unconfigured"}

    base = "https://graph.threads.net/v1.0"
    prof = safe_get(f"{base}/{uid}", {"fields": "username", "access_token": token})
    # Threads user-level insights (followers_count)
    user_ins = safe_get(f"{base}/{uid}/threads_insights", {"metric": "followers_count", "access_token": token})
    followers = 0
    for m in user_ins.get("data", []):
        if m.get("name") == "followers_count":
            followers = int((m.get("total_value") or {}).get("value", 0))

    media_res = safe_get(
        f"{base}/{uid}/threads",
        {"fields": "id,text,timestamp,permalink", "limit": 10, "access_token": token},
    )
    posts: list[dict[str, Any]] = []
    total_views = 0
    total_likes = 0
    total_comments = 0
    total_shares = 0

    for m in media_res.get("data", []):
        mid = m["id"]
        ins = safe_get(f"{base}/{mid}/insights", {"metric": "views,likes,replies,reposts,quotes", "access_token": token})
        metrics = {d.get("name"): int((d.get("values") or [{}])[0].get("value", 0)) for d in ins.get("data", [])}
        views = metrics.get("views", 0)
        likes = metrics.get("likes", 0)
        replies = metrics.get("replies", 0)
        shares = metrics.get("reposts", 0) + metrics.get("quotes", 0)
        total_views += views
        total_likes += likes
        total_comments += replies
        total_shares += shares
        posts.append({
            "platform": "threads",
            "id": mid,
            "caption": (m.get("text") or "").splitlines()[0][:65],
            "timestamp": m.get("timestamp", ""),
            "views": views,
            "likes": likes,
            "comments": replies,
            "shares": shares,
            "url": m.get("permalink", ""),
        })

    return {
        "platform": "threads",
        "status": "ok",
        "handle": f"@{prof.get('username', 'badgeroff.hq')}",
        "followers": followers,
        "posts_count": len(posts),
        "total_views": total_views,
        "total_likes": total_likes,
        "total_comments": total_comments,
        "total_shares": total_shares,
        "posts": posts,
    }


def fetch_bluesky() -> dict[str, Any]:
    handle = os.getenv("BLUESKY_HANDLE", "").strip()
    if not handle:
        return {"platform": "bluesky", "status": "unconfigured"}

    prof = safe_get("https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile", {"actor": handle})
    if "_error" in prof:
        return {"platform": "bluesky", "status": "error", "error": prof["_error"]}

    feed = safe_get("https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed", {"actor": handle, "limit": 10})
    posts: list[dict[str, Any]] = []
    total_likes = 0
    total_comments = 0
    total_shares = 0

    for item in feed.get("feed", []):
        p = item.get("post", {})
        rec = p.get("record", {})
        likes = int(p.get("likeCount", 0))
        replies = int(p.get("replyCount", 0))
        shares = int(p.get("repostCount", 0)) + int(p.get("quoteCount", 0))
        rkey = str(p.get("uri", "")).split("/")[-1]
        total_likes += likes
        total_comments += replies
        total_shares += shares
        posts.append({
            "platform": "bluesky",
            "id": rkey,
            "caption": (rec.get("text") or "").splitlines()[0][:65],
            "timestamp": rec.get("createdAt", ""),
            "views": None,  # Bluesky API does not expose public view counts
            "likes": likes,
            "comments": replies,
            "shares": shares,
            "url": f"https://bsky.app/profile/{handle}/post/{rkey}" if rkey else "",
        })

    return {
        "platform": "bluesky",
        "status": "ok",
        "handle": f"@{handle}",
        "followers": int(prof.get("followersCount", 0)),
        "posts_count": int(prof.get("postsCount", len(posts))),
        "total_views": None,
        "total_likes": total_likes,
        "total_comments": total_comments,
        "total_shares": total_shares,
        "posts": posts,
    }


def load_previous_snapshot() -> dict[str, Any]:
    if not HISTORY_FILE.is_file():
        return {}
    try:
        hist = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        snaps = hist.get("snapshots", [])
        return snaps[-1] if snaps else {}
    except json.JSONDecodeError:
        return {}


def fmt_delta(cur: int | None, prev: int | None) -> str:
    if cur is None:
        return "N/A"
    if prev is None:
        return f"{cur:,}"
    diff = cur - prev
    if diff > 0:
        return f"{cur:,} (+{diff:,})"
    if diff < 0:
        return f"{cur:,} ({diff:,})"
    return f"{cur:,}"


def render_markdown(channels: list[dict[str, Any]], prev_snap: dict[str, Any], now_ict: str) -> str:
    prev_map = {c["platform"]: c for c in prev_snap.get("channels", [])}
    total_followers = sum(c.get("followers", 0) or 0 for c in channels if c.get("status") == "ok")
    total_views = sum(c.get("total_views", 0) or 0 for c in channels if c.get("status") == "ok")
    total_posts = sum(c.get("posts_count", 0) or 0 for c in channels if c.get("status") == "ok")

    lines = [
        "# Badgeroff — Live Analytics Monitor",
        "",
        f"> Auto-generated by `python3 scripts/monitor_metrics.py --write` (updated: `{now_ict}`)",
        "",
        f"**Totals Across 4 Channels:** 👥 Followers: **{total_followers:,}** | 👁️ Views/Reach: **{total_views:,}** | 📝 Live Posts: **{total_posts:,}**",
        "",
        "## 1. Channel Overview",
        "",
        "| Platform | Account | Status | Followers | Views / Reach | Likes | Comments | Shares / Reposts | Posts |",
        "|---|---|---|---|---|---|---|---|---|",
    ]

    all_posts: list[dict[str, Any]] = []
    for c in channels:
        plat = c["platform"].upper()
        if c.get("status") != "ok":
            lines.append(f"| **{plat}** | — | ⚠️ {c.get('status')} | — | — | — | — | — | — |")
            continue
        prev = prev_map.get(c["platform"], {})
        fol = fmt_delta(c.get("followers"), prev.get("followers"))
        views = "N/A *(API)*" if c.get("total_views") is None else fmt_delta(c.get("total_views"), prev.get("total_views"))
        lines.append(
            f"| **{plat}** | `{c.get('handle')}` | 🟢 OK | **{fol}** | {views} | {c.get('total_likes', 0):,} | {c.get('total_comments', 0):,} | {c.get('total_shares', 0):,} | {c.get('posts_count', 0)} |"
        )
        all_posts.extend(c.get("posts", []))

    lines += [
        "",
        "## 2. Recent Posts Performance",
        "",
        "| Platform | Views / Reach | Likes | Comments | Shares | Caption | Link |",
        "|---|---|---|---|---|---|---|",
    ]

    all_posts.sort(key=lambda x: ((x.get("views") or 0), x.get("likes", 0)), reverse=True)
    if not all_posts:
        lines.append("| — | — | — | — | — | *No live posts yet* | — |")
    else:
        for p in all_posts:
            v_str = "N/A" if p.get("views") is None else f"{p['views']:,}"
            cap = (p.get("caption") or "(no caption)").replace("|", "\\|")
            link = f"[Open]({p['url']})" if p.get("url") else "—"
            lines.append(
                f"| `{p['platform']}` | **{v_str}** | {p.get('likes', 0):,} | {p.get('comments', 0):,} | {p.get('shares', 0):,} | {cap} | {link} |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Monitor followers, views, and engagement across Badgeroff channels.")
    parser.add_argument("--write", action="store_true", help="Save snapshot to data/metrics/history.json & write docs/ANALYTICS.md")
    args = parser.parse_args()

    now_utc = datetime.now(timezone.utc)
    now_ict = now_utc.astimezone(ICT).strftime("%Y-%m-%d %H:%M ICT")
    prev_snap = load_previous_snapshot()

    channels = [
        fetch_instagram(),
        fetch_facebook(),
        fetch_threads(),
        fetch_bluesky(),
    ]

    md = render_markdown(channels, prev_snap, now_ict)
    print(md)

    if args.write:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        existing: list[dict[str, Any]] = []
        if HISTORY_FILE.is_file():
            try:
                existing = json.loads(HISTORY_FILE.read_text(encoding="utf-8")).get("snapshots", [])
            except json.JSONDecodeError:
                pass
        snapshot = {
            "timestamp_utc": now_utc.isoformat().replace("+00:00", "Z"),
            "timestamp_ict": now_ict,
            "channels": [
                {k: v for k, v in c.items() if k != "posts"}
                for c in channels
            ],
        }
        HISTORY_FILE.write_text(
            json.dumps({"snapshots": (existing + [snapshot])[-365:]}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        DASHBOARD_FILE.write_text(md, encoding="utf-8")
        print(f"Saved snapshot -> {HISTORY_FILE.relative_to(ROOT)} & dashboard -> {DASHBOARD_FILE.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
