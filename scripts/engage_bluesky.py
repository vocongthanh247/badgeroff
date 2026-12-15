#!/usr/bin/env python3
"""
Badgeroff — Safe Daily Automated Bluesky Community Engagement.

Runs automatically via GitHub Actions (or manually) using the official Bluesky
AT Protocol API. Designed to grow organic webcomic reach safely with ZERO spam:
  - Targets ONLY English image-based webcomic / doodle art posts (#webcomics, etc.)
  - Strictly filters out politics, news, grief, NSFW, crypto, and text rants
  - Low, human-like daily cap: max 5 likes, 2 creator follows, 2 warm replies
  - Zero self-promotion ("check my page" is forbidden); pure artist-to-artist banter
  - Deduplicates posts & authors in data/metrics/engaged_bluesky.json (14-day author cooldown)
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = ROOT / "data" / "metrics" / "engaged_bluesky.json"
PDS = "https://bsky.social/xrpc"

SEARCH_QUERIES = [
    "#webcomic",
    "#webcomics",
    "#comicsky",
    "#indiecomics",
    "#comics",
    "#doodle",
    "#comicstrip",
]

# Strict safety blocklist — NEVER engage with sensitive, political, sad, or spam posts
BLOCKLIST_WORDS = {
    "politics", "political", "trump", "biden", "election", "democrat", "republican",
    "gaza", "israel", "ukraine", "russia", "war", "genocide", "protest", "police",
    "rip", "passed away", "died", "death", "funeral", "grief", "mourning", "cancer",
    "hospital", "depressed", "depression", "suicide", "self harm", "trauma", "abuse",
    "nsfw", "18+", "lewd", "hentai", "porn", "onlyfans", "gore", "blood",
    "crypto", "nft", "bitcoin", "solana", "airdrop", "giveaway", "retweet to win",
    "gofundme", "emergency", "eviction", "homeless", "rent due",
}

# 100% Sassy, sharp-tongued, playfully savage-but-friendly replies (zero self-promo, pure Badgeroff attitude)
SAFE_COMIC_REPLIES = [
    "annoyingly good art style. respect.",
    "rude of you to drop something this good on my feed.",
    "disrespectfully good linework, keep it up.",
    "I hate how good the character expressions are here.",
    "who gave you permission to be this talented.",
    "unreasonably charming art style. 10/10.",
    "the sheer audacity of this art style being this good.",
    "okay fine, this actually got a laugh out of me.",
    "this panel layout has no business hitting this hard.",
    "jealous of the personality in this linework, honestly.",
    "the vibe here is aggressively good.",
    "not me actually enjoying something on the internet today.",
]


def load_state() -> dict[str, Any]:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "liked_uris": {},
        "replied_uris": {},
        "replied_authors": {},
        "followed_dids": {},
        "runs": [],
    }


def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Prune entries older than 60 days to keep file compact
    cutoff = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    for key in ("liked_uris", "replied_uris", "replied_authors"):
        state[key] = {k: v for k, v in state.get(key, {}).items() if v >= cutoff}
    state["runs"] = state.get("runs", [])[-30:]
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def create_session(handle: str, app_password: str) -> dict[str, Any]:
    resp = requests.post(
        f"{PDS}/com.atproto.server.createSession",
        json={"identifier": handle, "password": app_password},
        timeout=25,
    )
    resp.raise_for_status()
    return resp.json()


def is_safe_comic_post(
    post: dict[str, Any],
    own_did: str,
    state: dict[str, Any],
) -> bool:
    uri = post.get("uri", "")
    author = post.get("author") or {}
    did = author.get("did", "")
    record = post.get("record") or {}
    text = str(record.get("text") or "")
    text_lower = text.lower()

    if not uri or not did or did == own_did:
        return False
    if uri in state.get("liked_uris", {}) or uri in state.get("replied_uris", {}):
        return False
    # Skip replies/fragments — only top-level posts
    if record.get("reply"):
        return False
    # Must have an image embed (ensures it is visual comic/art, not a text rant)
    embed = post.get("embed") or {}
    embed_type = str(embed.get("$type") or "")
    if "images" not in embed_type:
        return False
    # Check language: English or unspecified Latin text
    langs = record.get("langs") or []
    if langs and not any(str(l).lower().startswith("en") for l in langs):
        return False
    # Filter non-Latin scripts if langs wasn't set
    if not langs and re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\u0400-\u04ff]", text):
        return False
    # Engagement sweet spot: real indie creators (2..4000 likes)
    likes = int(post.get("likeCount") or 0)
    if likes < 2 or likes > 4000:
        return False
    # Skip if labeled sensitive/nsfw by Bluesky
    labels = post.get("labels") or []
    for lbl in labels:
        val = str(lbl.get("val") or "").lower()
        if val in {"porn", "sexual", "nudity", "graphic-media", "gore", "spam"}:
            return False
    # Strict keyword safety blocklist
    for bad in BLOCKLIST_WORDS:
        if bad in text_lower:
            return False
    # Also check alt text for sensitive words
    for img in embed.get("images") or []:
        alt_lower = str(img.get("alt") or "").lower()
        for bad in BLOCKLIST_WORDS:
            if bad in alt_lower:
                return False

    return True


def author_on_cooldown(did: str, state: dict[str, Any], days: int = 14) -> bool:
    ts = state.get("replied_authors", {}).get(did)
    if not ts:
        return False
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - dt) < timedelta(days=days)
    except Exception:
        return False


def search_candidates(headers: dict[str, str], own_did: str, state: dict[str, Any]) -> list[dict[str, Any]]:
    queries = random.sample(SEARCH_QUERIES, k=min(4, len(SEARCH_QUERIES)))
    seen_uris: set[str] = set()
    candidates: list[dict[str, Any]] = []

    for q in queries:
        try:
            resp = requests.get(
                f"{PDS}/app.bsky.feed.searchPosts",
                headers=headers,
                params={"q": q, "limit": 25, "sort": "latest"},
                timeout=20,
            )
            if not resp.ok:
                continue
            for post in resp.json().get("posts", []):
                uri = post.get("uri", "")
                if uri in seen_uris:
                    continue
                seen_uris.add(uri)
                if is_safe_comic_post(post, own_did, state):
                    candidates.append(post)
        except Exception as exc:
            print(f"  [WARN] Search '{q}' failed: {exc}")

    # Shuffle slightly among quality candidates so we diversify artists
    random.shuffle(candidates)
    return candidates


def create_like(headers: dict[str, str], repo_did: str, uri: str, cid: str) -> None:
    resp = requests.post(
        f"{PDS}/com.atproto.repo.createRecord",
        headers=headers,
        json={
            "repo": repo_did,
            "collection": "app.bsky.feed.like",
            "record": {
                "$type": "app.bsky.feed.like",
                "subject": {"uri": uri, "cid": cid},
                "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            },
        },
        timeout=20,
    )
    resp.raise_for_status()


def create_follow(headers: dict[str, str], repo_did: str, target_did: str) -> None:
    resp = requests.post(
        f"{PDS}/com.atproto.repo.createRecord",
        headers=headers,
        json={
            "repo": repo_did,
            "collection": "app.bsky.graph.follow",
            "record": {
                "$type": "app.bsky.graph.follow",
                "subject": target_did,
                "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            },
        },
        timeout=20,
    )
    resp.raise_for_status()


def create_reply(
    headers: dict[str, str],
    repo_did: str,
    uri: str,
    cid: str,
    reply_text: str,
) -> str:
    resp = requests.post(
        f"{PDS}/com.atproto.repo.createRecord",
        headers=headers,
        json={
            "repo": repo_did,
            "collection": "app.bsky.feed.post",
            "record": {
                "$type": "app.bsky.feed.post",
                "text": reply_text,
                "langs": ["en"],
                "reply": {
                    "root": {"uri": uri, "cid": cid},
                    "parent": {"uri": uri, "cid": cid},
                },
                "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            },
        },
        timeout=20,
    )
    resp.raise_for_status()
    return str(resp.json().get("uri", ""))


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe daily Bluesky webcomic community engagement.")
    parser.add_argument("--dry-run", action="store_true", help="Preview targets without posting")
    parser.add_argument("--max-likes", type=int, default=5, help="Max likes per run (default: 5)")
    parser.add_argument("--max-follows", type=int, default=2, help="Max indie creator follows per run (default: 2)")
    parser.add_argument("--max-replies", type=int, default=2, help="Max warm artist replies per run (default: 2)")
    args = parser.parse_args()

    handle = os.getenv("BLUESKY_HANDLE", "").strip()
    app_password = os.getenv("BLUESKY_APP_PASSWORD", "").strip()
    if not handle or not app_password:
        print("[ERROR] BLUESKY_HANDLE or BLUESKY_APP_PASSWORD is not set.")
        return 1

    state = load_state()
    session = create_session(handle, app_password)
    own_did = session["did"]
    headers = {"Authorization": f"Bearer {session['accessJwt']}"}

    candidates = search_candidates(headers, own_did, state)
    print(f"Found {len(candidates)} safe English comic/art candidate(s) on Bluesky.")

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    likes_done = 0
    follows_done = 0
    replies_done = 0
    used_authors_this_run: set[str] = set()
    reply_pool = random.sample(SAFE_COMIC_REPLIES, k=len(SAFE_COMIC_REPLIES))

    for post in candidates:
        if likes_done >= args.max_likes and follows_done >= args.max_follows and replies_done >= args.max_replies:
            break

        uri = post["uri"]
        cid = post["cid"]
        author = post.get("author") or {}
        did = author.get("did", "")
        author_handle = author.get("handle", did)
        snippet = str((post.get("record") or {}).get("text") or "").replace("\n", " ")[:75]
        like_count = int(post.get("likeCount") or 0)

        if did in used_authors_this_run:
            continue
        used_authors_this_run.add(did)

        # 1. Like
        if likes_done < args.max_likes:
            if args.dry_run:
                print(f"  [DRY-RUN][LIKE] @{author_handle} ({like_count} likes): {snippet!r}")
            else:
                create_like(headers, own_did, uri, cid)
                state.setdefault("liked_uris", {})[uri] = now_iso
                print(f"  [OK][LIKE] @{author_handle} ({like_count} likes): {snippet!r}")
                time.sleep(random.uniform(6, 14))
            likes_done += 1

        # 2. Follow indie comic artist (not already followed)
        if follows_done < args.max_follows and did not in state.get("followed_dids", {}):
            if args.dry_run:
                print(f"  [DRY-RUN][FOLLOW] @{author_handle}")
            else:
                create_follow(headers, own_did, did)
                state.setdefault("followed_dids", {})[did] = now_iso
                print(f"  [OK][FOLLOW] @{author_handle}")
                time.sleep(random.uniform(6, 14))
            follows_done += 1

        # 3. Warm reply (respecting 14-day author cooldown)
        if replies_done < args.max_replies and not author_on_cooldown(did, state, days=14):
            reply_text = reply_pool[replies_done % len(reply_pool)]
            if args.dry_run:
                print(f"  [DRY-RUN][REPLY] @{author_handle} -> {reply_text!r}")
            else:
                reply_uri = create_reply(headers, own_did, uri, cid, reply_text)
                state.setdefault("replied_uris", {})[uri] = now_iso
                state.setdefault("replied_authors", {})[did] = now_iso
                print(f"  [OK][REPLY] @{author_handle} -> {reply_text!r} ({reply_uri})")
                time.sleep(random.uniform(10, 20))
            replies_done += 1

    if not args.dry_run:
        state.setdefault("runs", []).append({
            "timestamp_utc": now_iso,
            "likes": likes_done,
            "follows": follows_done,
            "replies": replies_done,
        })
        save_state(state)

    print(
        f"Done (dry_run={args.dry_run}): "
        f"likes={likes_done}, follows={follows_done}, replies={replies_done}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
