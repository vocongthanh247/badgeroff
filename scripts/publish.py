#!/usr/bin/env python3
"""Multi-platform publisher for Badgeroff posts (Instagram, Facebook Page, TikTok Drafts, X)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = ROOT / "posts"

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def format_caption(data: dict[str, Any]) -> str:
    caption = str(data.get("caption", "")).strip()
    tags = [f"#{tag.lstrip('#')}" for tag in data.get("hashtags", []) if str(tag).strip()]
    if not tags:
        return caption
    return f"{caption}\n\n{' '.join(tags)}"


def is_due(data: dict[str, Any], force: bool) -> bool:
    if data.get("status") != "ready":
        return False
    if force:
        return True
    scheduled = datetime.fromisoformat(str(data["scheduled_at"]).replace("Z", "+00:00"))
    return scheduled <= datetime.now(timezone.utc)


def build_public_image_url(post_id: str, filename: str) -> str:
    base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("PUBLIC_MEDIA_BASE_URL is not set.")
    return f"{base}/posts/{post_id}/images/{filename}"


def publish_facebook(data: dict[str, Any], caption: str, dry_run: bool) -> None:
    page_id = os.getenv("META_PAGE_ID", "")
    token = os.getenv("META_ACCESS_TOKEN", "")
    image_url = build_public_image_url(data["id"], data["images"][0]) if not dry_run else f"<url>/{data['images'][0]}"

    if dry_run:
        print(f"  [DRY-RUN][facebook] POST /{page_id or '<META_PAGE_ID>'}/photos url={image_url}")
        return

    if not page_id or not token:
        raise RuntimeError("META_PAGE_ID and META_ACCESS_TOKEN are required for Facebook publishing.")

    import requests

    api_ver = os.getenv("META_API_VERSION", "v27.0")
    resp = requests.post(
        f"https://graph.facebook.com/{api_ver}/{page_id}/photos",
        data={"url": image_url, "message": caption, "access_token": token},
        timeout=30,
    )
    resp.raise_for_status()
    print(f"  [OK][facebook] Published id={resp.json().get('id')}")


def publish_instagram(data: dict[str, Any], caption: str, dry_run: bool) -> None:
    ig_user_id = os.getenv("META_IG_USER_ID", "")
    token = os.getenv("META_ACCESS_TOKEN", "")
    images = data["images"]

    if dry_run:
        mode = "carousel" if len(images) > 1 else "single-image"
        print(f"  [DRY-RUN][instagram] Publish {mode} ({len(images)} img) to {ig_user_id or '<META_IG_USER_ID>'}")
        return

    if not ig_user_id or not token:
        raise RuntimeError("META_IG_USER_ID and META_ACCESS_TOKEN are required for Instagram publishing.")

    import requests

    api_ver = os.getenv("META_API_VERSION", "v27.0")
    base_api = f"https://graph.facebook.com/{api_ver}/{ig_user_id}"
    if len(images) == 1:
        media_resp = requests.post(
            f"{base_api}/media",
            data={
                "image_url": build_public_image_url(data["id"], images[0]),
                "caption": caption,
                "access_token": token,
            },
            timeout=30,
        )
        media_resp.raise_for_status()
        creation_id = media_resp.json()["id"]
    else:
        child_ids = []
        for img in images:
            child_resp = requests.post(
                f"{base_api}/media",
                data={
                    "image_url": build_public_image_url(data["id"], img),
                    "is_carousel_item": "true",
                    "access_token": token,
                },
                timeout=30,
            )
            child_resp.raise_for_status()
            child_ids.append(child_resp.json()["id"])

        carousel_resp = requests.post(
            f"{base_api}/media",
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(child_ids),
                "caption": caption,
                "access_token": token,
            },
            timeout=30,
        )
        carousel_resp.raise_for_status()
        creation_id = carousel_resp.json()["id"]

    pub_resp = requests.post(
        f"{base_api}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    pub_resp.raise_for_status()
    print(f"  [OK][instagram] Published id={pub_resp.json().get('id')}")


def publish_tiktok_draft(data: dict[str, Any], caption: str, dry_run: bool) -> None:
    token = os.getenv("TIKTOK_ACCESS_TOKEN", "")
    if dry_run:
        print(f"  [DRY-RUN][tiktok] Push {len(data['images'])} photo(s) to TikTok Inbox Drafts")
        return
    if not token:
        print("  [SKIP][tiktok] TIKTOK_ACCESS_TOKEN not configured.")
        return

    import requests

    photo_urls = [build_public_image_url(data["id"], img) for img in data["images"]]
    payload = {
        "post_info": {"title": data.get("title", ""), "description": caption},
        "source_info": {"source": "PULL_FROM_URL", "photo_cover_index": 0, "photo_images": photo_urls},
        "post_mode": "MEDIA_UPLOAD",
        "media_type": "PHOTO",
    }
    resp = requests.post(
        "https://open.tiktokapis.com/v2/post/publish/content/init/",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"},
        json=payload,
        timeout=30,
    )
    resp.raise_for_status()
    print(f"  [OK][tiktok] Draft uploaded publish_id={resp.json().get('data', {}).get('publish_id')}")


ADAPTERS = {
    "facebook": publish_facebook,
    "instagram": publish_instagram,
    "tiktok": publish_tiktok_draft,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish due Badgeroff posts.")
    parser.add_argument("--dry-run", action="store_true", help="Print actions without calling external APIs")
    parser.add_argument("--force", action="store_true", help="Ignore scheduled_at timestamp for 'ready' posts")
    parser.add_argument("--post", help="Publish a specific post folder only")
    args = parser.parse_args()

    if args.post:
        post_files = [Path(args.post).resolve() / "post.json"]
    else:
        post_files = sorted(POSTS_DIR.glob("*/post.json"))

    processed = 0
    for post_file in post_files:
        data = json.loads(post_file.read_text(encoding="utf-8"))
        if not is_due(data, force=args.force):
            print(f"SKIP: {data['id']} (status={data.get('status')}, scheduled_at={data.get('scheduled_at')})")
            continue

        caption = format_caption(data)
        print(f"PUBLISHING: {data['id']} -> {data['platforms']}")
        for platform in data["platforms"]:
            adapter = ADAPTERS.get(platform)
            if not adapter:
                print(f"  [SKIP][{platform}] No adapter implemented yet.")
                continue
            adapter(data, caption, dry_run=args.dry_run)
        processed += 1

    print(f"\nFinished. Processed {processed} post(s) (dry_run={args.dry_run}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
