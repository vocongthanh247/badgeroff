#!/usr/bin/env python3
"""Multi-platform publisher for Badgeroff posts (FB, IG, Threads, Bluesky, X, TikTok Drafts).

Features:
- Fault isolation per platform (one platform failure never crashes others)
- Meta container polling (wait_for_container) for carousels & Reels/videos
- Uses watermarked ready/<platform>/*.jpg media when present
- Idempotent status tracking: marks post.json status='published' + published_at on success
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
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


def resolve_image_relpath(post_dir: Path, platform: str, filename: str) -> str:
    ready_path = post_dir / "ready" / platform / f"{Path(filename).stem}.jpg"
    if ready_path.is_file():
        return ready_path.relative_to(ROOT).as_posix()
    return (post_dir / "images" / filename).relative_to(ROOT).as_posix()


def build_public_url(rel_path: str) -> str:
    base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("PUBLIC_MEDIA_BASE_URL is not set.")
    return f"{base}/{rel_path.lstrip('/')}"


def resolve_platform_image_relpaths(post_dir: Path, data: dict[str, Any], platform: str) -> list[str]:
    if data.get("split_2x2_carousel") and platform == "instagram":
        sliced = sorted((post_dir / "ready" / platform).glob("*_panel*.jpg"))
        if sliced:
            return [p.relative_to(ROOT).as_posix() for p in sliced]
    return [resolve_image_relpath(post_dir, platform, img) for img in data.get("images", [])]


def local_image_paths(post_dir: Path, data: dict[str, Any], platform: str) -> list[Path]:
    return [ROOT / rel for rel in resolve_platform_image_relpaths(post_dir, data, platform)]


def wait_for_container(base_url: str, container_id: str, token: str, timeout_s: int = 60) -> None:
    import requests

    fields = "status" if "threads.net" in base_url else "status_code"
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        resp = requests.get(
            f"{base_url}/{container_id}",
            params={"fields": fields, "access_token": token},
            timeout=20,
        )
        if resp.ok:
            body = resp.json()
            code = body.get("status_code") or body.get("status")
            if code in ("FINISHED", "PUBLISHED", None):
                return
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Container {container_id} failed: {body}")
        time.sleep(3)
    raise TimeoutError(f"Timed out waiting for container {container_id} to finish processing.")


def publish_facebook(post_dir: Path, data: dict[str, Any], caption: str, dry_run: bool) -> str | None:
    page_id = os.getenv("META_PAGE_ID", "")
    token = os.getenv("META_ACCESS_TOKEN", "")
    media_type = data.get("media_type", "image")

    if media_type == "video":
        rel = (post_dir / "videos" / data["video"]).relative_to(ROOT).as_posix()
        url = build_public_url(rel) if not dry_run else f"<url>/{rel}"
        if dry_run:
            print(f"  [DRY-RUN][facebook] POST /{page_id or '<META_PAGE_ID>'}/videos file_url={url}")
            return "dry-run"
        if not page_id or not token:
            raise RuntimeError("META_PAGE_ID / META_ACCESS_TOKEN not configured.")
        import requests

        api_ver = os.getenv("META_API_VERSION", "v27.0")
        resp = requests.post(
            f"https://graph.facebook.com/{api_ver}/{page_id}/videos",
            data={"file_url": url, "description": caption, "access_token": token},
            timeout=60,
        )
        resp.raise_for_status()
        post_id = str(resp.json().get("id"))
        print(f"  [OK][facebook] Published video id={post_id}")
        return post_id

    rel = resolve_image_relpath(post_dir, "facebook", data["images"][0])
    image_url = build_public_url(rel) if not dry_run else f"<url>/{rel}"
    if dry_run:
        print(f"  [DRY-RUN][facebook] POST /{page_id or '<META_PAGE_ID>'}/photos url={image_url}")
        return "dry-run"
    if not page_id or not token:
        raise RuntimeError("META_PAGE_ID / META_ACCESS_TOKEN not configured.")

    import requests

    api_ver = os.getenv("META_API_VERSION", "v27.0")
    # 2-step upload (unpublished photo -> /feed with attached_media) ensures posts
    # appear prominently on the New Pages Experience main Feed ("Tất cả"), not just the Photos tab.
    photo_resp = requests.post(
        f"https://graph.facebook.com/{api_ver}/{page_id}/photos",
        data={"url": image_url, "published": "false", "access_token": token},
        timeout=30,
    )
    photo_resp.raise_for_status()
    photo_id = str(photo_resp.json().get("id"))

    feed_resp = requests.post(
        f"https://graph.facebook.com/{api_ver}/{page_id}/feed",
        data={
            "message": caption,
            "attached_media[0]": json.dumps({"media_fbid": photo_id}),
            "access_token": token,
        },
        timeout=30,
    )
    feed_resp.raise_for_status()
    post_id = str(feed_resp.json().get("id"))
    print(f"  [OK][facebook] Published feed post id={post_id} (photo={photo_id})")
    first_comment = str(data.get("first_comment") or "").strip()
    if first_comment and post_id:
        try:
            c_resp = requests.post(
                f"https://graph.facebook.com/{api_ver}/{post_id}/comments",
                data={"message": first_comment, "access_token": token},
                timeout=20,
            )
            if c_resp.ok:
                print(f"  [OK][facebook] Posted first_comment on {post_id}")
            else:
                print(f"  [WARN][facebook] first_comment skipped ({c_resp.status_code})")
        except Exception as exc:
            print(f"  [WARN][facebook] first_comment skipped: {exc}")
    return post_id


def publish_instagram(post_dir: Path, data: dict[str, Any], caption: str, dry_run: bool) -> str | None:
    ig_user_id = os.getenv("META_IG_USER_ID", "")
    token = os.getenv("META_ACCESS_TOKEN", "")
    media_type = data.get("media_type", "image")
    alt_text = str(data.get("alt_text", "")).strip()

    if dry_run:
        if media_type == "video":
            print(f"  [DRY-RUN][instagram] Publish REELS video ({data.get('video')}) to {ig_user_id or '<META_IG_USER_ID>'}")
        else:
            rels = resolve_platform_image_relpaths(post_dir, data, "instagram")
            mode = "carousel" if len(rels) > 1 else "single-image"
            print(f"  [DRY-RUN][instagram] Publish {mode} ({len(rels)} img) to {ig_user_id or '<META_IG_USER_ID>'}")
        return "dry-run"

    if not ig_user_id or not token:
        raise RuntimeError("META_IG_USER_ID / META_ACCESS_TOKEN not configured.")

    import requests

    api_ver = os.getenv("META_API_VERSION", "v27.0")
    graph_root = f"https://graph.facebook.com/{api_ver}"
    base_api = f"{graph_root}/{ig_user_id}"

    if media_type == "video":
        video_url = build_public_url((post_dir / "videos" / data["video"]).relative_to(ROOT).as_posix())
        media_resp = requests.post(
            f"{base_api}/media",
            data={"media_type": "REELS", "video_url": video_url, "caption": caption, "access_token": token},
            timeout=30,
        )
        media_resp.raise_for_status()
        creation_id = media_resp.json()["id"]
        wait_for_container(graph_root, creation_id, token, timeout_s=90)
    else:
        rels = resolve_platform_image_relpaths(post_dir, data, "instagram")
        if len(rels) == 1:
            img_url = build_public_url(rels[0])
            payload = {"image_url": img_url, "caption": caption, "access_token": token}
            if alt_text:
                payload["alt_text"] = alt_text
            media_resp = requests.post(f"{base_api}/media", data=payload, timeout=30)
            media_resp.raise_for_status()
            creation_id = media_resp.json()["id"]
            wait_for_container(graph_root, creation_id, token, timeout_s=60)
        else:
            child_ids = []
            for rel in rels:
                img_url = build_public_url(rel)
                child_payload = {"image_url": img_url, "is_carousel_item": "true", "access_token": token}
                if alt_text:
                    child_payload["alt_text"] = alt_text
                child_resp = requests.post(f"{base_api}/media", data=child_payload, timeout=30)
                child_resp.raise_for_status()
                cid = child_resp.json()["id"]
                wait_for_container(graph_root, cid, token, timeout_s=60)
                child_ids.append(cid)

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
            wait_for_container(graph_root, creation_id, token, timeout_s=60)

    pub_resp = requests.post(
        f"{base_api}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    pub_resp.raise_for_status()
    post_id = str(pub_resp.json().get("id"))
    print(f"  [OK][instagram] Published id={post_id}")
    first_comment = str(data.get("first_comment") or "").strip()
    if first_comment and post_id:
        try:
            c_resp = requests.post(
                f"{graph_root}/{post_id}/comments",
                data={"message": first_comment, "access_token": token},
                timeout=20,
            )
            if c_resp.ok:
                print(f"  [OK][instagram] Posted first_comment on {post_id}")
            else:
                print(f"  [WARN][instagram] first_comment skipped ({c_resp.status_code})")
        except Exception as exc:
            print(f"  [WARN][instagram] first_comment skipped: {exc}")
    return post_id


def publish_threads(post_dir: Path, data: dict[str, Any], caption: str, dry_run: bool) -> str | None:
    user_id = os.getenv("THREADS_USER_ID", "")
    token = os.getenv("THREADS_ACCESS_TOKEN", "")
    media_type = data.get("media_type", "image")
    text = format_caption(data, max_len=500)

    if dry_run:
        print(f"  [DRY-RUN][threads] Publish {media_type} to {user_id or '<THREADS_USER_ID>'}")
        return "dry-run"
    if not user_id or not token:
        raise RuntimeError("THREADS_USER_ID / THREADS_ACCESS_TOKEN not configured.")

    import requests

    graph_root = "https://graph.threads.net/v1.0"
    base_api = f"{graph_root}/{user_id}"

    if media_type == "video":
        video_url = build_public_url((post_dir / "videos" / data["video"]).relative_to(ROOT).as_posix())
        create_resp = requests.post(
            f"{base_api}/threads",
            data={"media_type": "VIDEO", "video_url": video_url, "text": text, "access_token": token},
            timeout=30,
        )
        create_resp.raise_for_status()
        creation_id = create_resp.json()["id"]
        wait_for_container(graph_root, creation_id, token, timeout_s=90)
    else:
        images = data["images"]
        if len(images) == 1:
            img_url = build_public_url(resolve_image_relpath(post_dir, "threads", images[0]))
            create_resp = requests.post(
                f"{base_api}/threads",
                data={"media_type": "IMAGE", "image_url": img_url, "text": text, "access_token": token},
                timeout=30,
            )
            create_resp.raise_for_status()
            creation_id = create_resp.json()["id"]
            wait_for_container(graph_root, creation_id, token, timeout_s=60)
        else:
            child_ids = []
            for img in images:
                img_url = build_public_url(resolve_image_relpath(post_dir, "threads", img))
                c_resp = requests.post(
                    f"{base_api}/threads",
                    data={
                        "media_type": "IMAGE",
                        "image_url": img_url,
                        "is_carousel_item": "true",
                        "access_token": token,
                    },
                    timeout=30,
                )
                c_resp.raise_for_status()
                cid = c_resp.json()["id"]
                wait_for_container(graph_root, cid, token, timeout_s=60)
                child_ids.append(cid)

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
            wait_for_container(graph_root, creation_id, token, timeout_s=60)

    pub_resp = requests.post(
        f"{base_api}/threads_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    pub_resp.raise_for_status()
    post_id = str(pub_resp.json().get("id"))
    print(f"  [OK][threads] Published id={post_id}")
    first_comment = str(data.get("first_comment") or "").strip()
    if first_comment and post_id:
        try:
            rc_resp = requests.post(
                f"{base_api}/threads",
                data={
                    "media_type": "TEXT",
                    "text": first_comment,
                    "reply_to_id": post_id,
                    "access_token": token,
                },
                timeout=20,
            )
            if rc_resp.ok:
                rc_id = rc_resp.json().get("id")
                wait_for_container(graph_root, rc_id, token, timeout_s=30)
                rp_resp = requests.post(
                    f"{base_api}/threads_publish",
                    data={"creation_id": rc_id, "access_token": token},
                    timeout=20,
                )
                if rp_resp.ok:
                    print(f"  [OK][threads] Posted first_comment on {post_id}")
                else:
                    print(f"  [WARN][threads] first_comment publish skipped ({rp_resp.status_code})")
            else:
                print(f"  [WARN][threads] first_comment container skipped ({rc_resp.status_code})")
        except Exception as exc:
            print(f"  [WARN][threads] first_comment skipped: {exc}")
    return post_id


def publish_bluesky(post_dir: Path, data: dict[str, Any], caption: str, dry_run: bool) -> str | None:
    handle = os.getenv("BLUESKY_HANDLE", "")
    app_password = os.getenv("BLUESKY_APP_PASSWORD", "")
    text = format_caption(data, max_len=300)
    alt_text = str(data.get("alt_text") or data.get("title") or "Badgeroff")
    img_paths = local_image_paths(post_dir, data, "bluesky")[:4]

    if dry_run:
        print(f"  [DRY-RUN][bluesky] Post {len(img_paths)} img to {handle or '<BLUESKY_HANDLE>'}")
        return "dry-run"
    if not handle or not app_password:
        raise RuntimeError("BLUESKY_HANDLE / BLUESKY_APP_PASSWORD not configured.")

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
        embed_images.append({"alt": alt_text, "image": blob_resp.json()["blob"]})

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
    post_json = post_resp.json()
    uri = str(post_json.get("uri"))
    cid = str(post_json.get("cid", ""))
    print(f"  [OK][bluesky] Published uri={uri}")
    first_comment = str(data.get("first_comment") or "").strip()
    if first_comment and uri and cid:
        try:
            r_resp = requests.post(
                f"{pds}/com.atproto.repo.createRecord",
                headers=headers,
                json={
                    "repo": session["did"],
                    "collection": "app.bsky.feed.post",
                    "record": {
                        "$type": "app.bsky.feed.post",
                        "text": first_comment[:300],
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
            if r_resp.ok:
                print(f"  [OK][bluesky] Posted first_comment on {uri}")
            else:
                print(f"  [WARN][bluesky] first_comment skipped ({r_resp.status_code})")
        except Exception as exc:
            print(f"  [WARN][bluesky] first_comment skipped: {exc}")
    return uri


def publish_x(post_dir: Path, data: dict[str, Any], caption: str, dry_run: bool) -> str | None:
    client_id = os.getenv("X_CLIENT_ID", "")
    client_secret = os.getenv("X_CLIENT_SECRET", "")
    access_token = os.getenv("X_ACCESS_TOKEN", "")
    refresh_token = os.getenv("X_REFRESH_TOKEN", "")
    text = format_caption(data, max_len=280)
    img_paths = local_image_paths(post_dir, data, "x")[:4]

    if dry_run:
        print(f"  [DRY-RUN][x] Tweet v2 OAuth2 ({len(text)} chars, {len(img_paths)} img)")
        return "dry-run"
    if not access_token and not (refresh_token and client_id):
        raise RuntimeError("X OAuth 2.0 credentials not configured.")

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
    tid = str(resp.json().get("data", {}).get("id"))
    print(f"  [OK][x] Published tweet id={tid}")
    return tid


def publish_tiktok_draft(post_dir: Path, data: dict[str, Any], caption: str, dry_run: bool) -> str | None:
    token = os.getenv("TIKTOK_ACCESS_TOKEN", "")
    if dry_run:
        print(f"  [DRY-RUN][tiktok] Push {len(data.get('images', []))} photo(s) to TikTok Inbox Drafts")
        return "dry-run"
    if not token:
        raise RuntimeError("TIKTOK_ACCESS_TOKEN not configured.")

    import requests

    photo_urls = [build_public_url(resolve_image_relpath(post_dir, "tiktok", img)) for img in data["images"]]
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
    pid = str(resp.json().get("data", {}).get("publish_id"))
    print(f"  [OK][tiktok] Draft uploaded publish_id={pid}")
    return pid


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
        post_files = sorted(POSTS_DIR.rglob("post.json"))

    processed = 0
    had_failures = False

    for post_file in post_files:
        data = json.loads(post_file.read_text(encoding="utf-8"))
        if not is_due(data, force=args.force):
            print(f"SKIP: {data['id']} (status={data.get('status')}, scheduled_at={data.get('scheduled_at')})")
            continue

        caption = format_caption(data)
        print(f"PUBLISHING: {data['id']} -> {data['platforms']}")
        published_ids: dict[str, str] = dict(data.get("published_ids", {}))
        all_ok = True

        for platform in data["platforms"]:
            adapter = ADAPTERS.get(platform)
            if not adapter:
                print(f"  [SKIP][{platform}] No adapter implemented.")
                all_ok = False
                continue
            last_exc: Exception | None = None
            attempts = 1 if args.dry_run else 2
            for attempt in range(1, attempts + 1):
                try:
                    result_id = adapter(post_file.parent, data, caption, dry_run=args.dry_run)
                    if result_id and not args.dry_run:
                        published_ids[platform] = result_id
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    if attempt < attempts:
                        print(f"  [RETRY][{platform}] Attempt {attempt} failed ({exc}); retrying in 12s...", file=sys.stderr)
                        time.sleep(12)
            if last_exc is not None:
                all_ok = False
                had_failures = True
                print(f"  [FAILED][{platform}] {last_exc}", file=sys.stderr)

        if all_ok and not args.dry_run:
            data["status"] = "published"
            data["published_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            data["published_ids"] = published_ids
            post_file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"  [STATE] Marked {data['id']} as 'published'")

        processed += 1

    print(f"\nFinished. Processed {processed} post(s) (dry_run={args.dry_run}).")
    return 1 if had_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
