#!/usr/bin/env python3
"""Multi-platform publisher for Badgeroff posts (FB, IG, Threads, Bluesky, X, TikTok Drafts)."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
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


def format_caption(data: dict[str, Any], max_len: int | None = None) -> str:
    caption = str(data.get("caption", "")).strip()
    tags = [f"#{tag.lstrip('#')}" for tag in data.get("hashtags", []) if str(tag).strip()]
    full = f"{caption}\n\n{' '.join(tags)}" if tags else caption
    if max_len and len(full) > max_len:
        return caption[:max_len]
    return full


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


def local_image_paths(data: dict[str, Any]) -> list[Path]:
    return [POSTS_DIR / data["id"] / "images" / img for img in data["images"]]


def publish_facebook(data: dict[str, Any], caption: str, dry_run: bool) -> None:
    page_id = os.getenv("META_PAGE_ID", "")
    token = os.getenv("META_ACCESS_TOKEN", "")
    image_url = build_public_image_url(data["id"], data["images"][0]) if not dry_run else f"<url>/{data['images'][0]}"

    if dry_run:
        print(f"  [DRY-RUN][facebook] POST /{page_id or '<META_PAGE_ID>'}/photos url={image_url}")
        return

    if not page_id or not token:
        print("  [SKIP][facebook] META_PAGE_ID / META_ACCESS_TOKEN not configured.")
        return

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
        print("  [SKIP][instagram] META_IG_USER_ID / META_ACCESS_TOKEN not configured.")
        return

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


def publish_threads(data: dict[str, Any], caption: str, dry_run: bool) -> None:
    user_id = os.getenv("THREADS_USER_ID", "")
    token = os.getenv("THREADS_ACCESS_TOKEN", "")
    images = data["images"]
    text = format_caption(data, max_len=500)

    if dry_run:
        print(f"  [DRY-RUN][threads] Publish {len(images)} img to {user_id or '<THREADS_USER_ID>'}")
        return

    if not user_id or not token:
        print("  [SKIP][threads] THREADS_USER_ID / THREADS_ACCESS_TOKEN not configured.")
        return

    import requests

    base_api = f"https://graph.threads.net/v1.0/{user_id}"
    if len(images) == 1:
        create_resp = requests.post(
            f"{base_api}/threads",
            data={
                "media_type": "IMAGE",
                "image_url": build_public_image_url(data["id"], images[0]),
                "text": text,
                "access_token": token,
            },
            timeout=30,
        )
        create_resp.raise_for_status()
        creation_id = create_resp.json()["id"]
    else:
        child_ids = []
        for img in images:
            c_resp = requests.post(
                f"{base_api}/threads",
                data={
                    "media_type": "IMAGE",
                    "image_url": build_public_image_url(data["id"], img),
                    "is_carousel_item": "true",
                    "access_token": token,
                },
                timeout=30,
            )
            c_resp.raise_for_status()
            child_ids.append(c_resp.json()["id"])

        carousel_resp = requests.post(
            f"{base_api}/threads",
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(child_ids),
                "text": text,
                "access_token": token,
            },
            timeout=30,
        )
        carousel_resp.raise_for_status()
        creation_id = carousel_resp.json()["id"]

    pub_resp = requests.post(
        f"{base_api}/threads_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    pub_resp.raise_for_status()
    print(f"  [OK][threads] Published id={pub_resp.json().get('id')}")


def publish_bluesky(data: dict[str, Any], caption: str, dry_run: bool) -> None:
    handle = os.getenv("BLUESKY_HANDLE", "")
    app_password = os.getenv("BLUESKY_APP_PASSWORD", "")
    text = format_caption(data, max_len=300)
    img_paths = local_image_paths(data)[:4]

    if dry_run:
        print(f"  [DRY-RUN][bluesky] Post {len(img_paths)} img to {handle or '<BLUESKY_HANDLE>'}")
        return

    if not handle or not app_password:
        print("  [SKIP][bluesky] BLUESKY_HANDLE / BLUESKY_APP_PASSWORD not configured.")
        return

    import requests

    pds = "https://bsky.social/xrpc"
    sess_resp = requests.post(
        f"{pds}/com.atproto.server.createSession",
        json={"identifier": handle, "password": app_password},
        timeout=30,
    )
    sess_resp.raise_for_status()
    session = sess_resp.json()
    headers = {"Authorization": f"Bearer {session['accessJwt']}"}

    embed_images = []
    for img_path in img_paths:
        mime_type = mimetypes.guess_type(img_path.name)[0] or "image/jpeg"
        blob_resp = requests.post(
            f"{pds}/com.atproto.repo.uploadBlob",
            headers={**headers, "Content-Type": mime_type},
            data=img_path.read_bytes(),
            timeout=30,
        )
        blob_resp.raise_for_status()
        embed_images.append({"alt": data.get("title", "Badgeroff"), "image": blob_resp.json()["blob"]})

    record: dict[str, Any] = {
        "$type": "app.bsky.feed.post",
        "text": text,
        "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    if embed_images:
        record["embed"] = {"$type": "app.bsky.embed.images", "images": embed_images}

    post_resp = requests.post(
        f"{pds}/com.atproto.repo.createRecord",
        headers=headers,
        json={"repo": session["did"], "collection": "app.bsky.feed.post", "record": record},
        timeout=30,
    )
    post_resp.raise_for_status()
    print(f"  [OK][bluesky] Published uri={post_resp.json().get('uri')}")


def publish_x(data: dict[str, Any], caption: str, dry_run: bool) -> None:
    client_id = os.getenv("X_CLIENT_ID", "")
    client_secret = os.getenv("X_CLIENT_SECRET", "")
    access_token = os.getenv("X_ACCESS_TOKEN", "")
    refresh_token = os.getenv("X_REFRESH_TOKEN", "")
    text = format_caption(data, max_len=280)
    img_paths = local_image_paths(data)[:4]

    if dry_run:
        print(f"  [DRY-RUN][x] Tweet v2 OAuth2 ({len(text)} chars, {len(img_paths)} img)")
        return

    if not access_token and not (refresh_token and client_id):
        print("  [SKIP][x] X OAuth 2.0 credentials not configured.")
        return

    import requests

    token = access_token
    if refresh_token and client_id and client_secret:
        ref_resp = requests.post(
            "https://api.x.com/2/oauth2/token",
            auth=(client_id, client_secret),
            data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            timeout=30,
        )
        if ref_resp.ok:
            token = ref_resp.json().get("access_token", token)

    headers = {"Authorization": f"Bearer {token}"}
    media_ids: list[str] = []
    for p in img_paths:
        mime_type = mimetypes.guess_type(p.name)[0] or "image/jpeg"
        up_resp = requests.post(
            "https://api.x.com/2/media/upload",
            headers=headers,
            files={"media": (p.name, p.read_bytes(), mime_type)},
            data={"media_category": "tweet_image"},
            timeout=30,
        )
        if up_resp.ok:
            mid = up_resp.json().get("data", {}).get("id") or up_resp.json().get("media_id_string")
            if mid:
                media_ids.append(str(mid))

    payload: dict[str, Any] = {"text": text}
    if media_ids:
        payload["media"] = {"media_ids": media_ids}

    resp = requests.post(
        "https://api.x.com/2/tweets",
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    resp.raise_for_status()
    print(f"  [OK][x] Published tweet id={resp.json().get('data', {}).get('id')}")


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
    "threads": publish_threads,
    "bluesky": publish_bluesky,
    "x": publish_x,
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
