#!/usr/bin/env python3
"""Validate all posts under posts/*/post.json before merging or publishing."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = ROOT / "posts"

VALID_STATUSES = {"draft", "ready", "published"}
VALID_PLATFORMS = {"instagram", "facebook", "threads", "bluesky", "x", "tiktok"}
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def validate_post(post_file: Path) -> list[str]:
    errors: list[str] = []
    post_dir = post_file.parent

    try:
        data = json.loads(post_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{post_file}: invalid JSON ({exc})"]

    required = ["id", "title", "status", "scheduled_at", "caption", "hashtags", "platforms", "images"]
    for field in required:
        if field not in data:
            errors.append(f"{post_file}: missing required field '{field}'")

    if errors:
        return errors

    if data["id"] != post_dir.name:
        errors.append(f"{post_file}: 'id' ({data['id']}) must match folder name ({post_dir.name})")

    status = data["status"]
    if status not in VALID_STATUSES:
        errors.append(f"{post_file}: invalid status '{status}' (allowed: {sorted(VALID_STATUSES)})")

    try:
        datetime.fromisoformat(str(data["scheduled_at"]).replace("Z", "+00:00"))
    except ValueError:
        errors.append(f"{post_file}: invalid ISO-8601 'scheduled_at' ({data['scheduled_at']})")

    platforms = data["platforms"]
    if not isinstance(platforms, list) or len(platforms) != 1:
        errors.append(
            f"{post_file}: 'platforms' must contain exactly 1 platform (no cross-posting duplicates; got {platforms})"
        )
    else:
        unknown = set(platforms) - VALID_PLATFORMS
        if unknown:
            errors.append(f"{post_file}: unknown platforms {sorted(unknown)}")

    caption = str(data["caption"])
    if len(caption) > 2200:
        errors.append(f"{post_file}: caption exceeds Instagram 2200-char limit ({len(caption)})")
    if "x" in platforms and len(caption) > 280:
        errors.append(f"{post_file}: caption exceeds X 280-char limit ({len(caption)})")

    images = data["images"]
    if not isinstance(images, list):
        errors.append(f"{post_file}: 'images' must be a list")
    else:
        if status == "ready" and not images:
            errors.append(f"{post_file}: status is 'ready' but 'images' is empty")
        for img_name in images:
            img_path = post_dir / "images" / img_name
            if not img_path.is_file():
                errors.append(f"{post_file}: missing image file '{img_path.relative_to(ROOT)}'")
            elif img_path.suffix.lower() not in ALLOWED_EXTENSIONS:
                errors.append(f"{post_file}: unsupported image extension '{img_name}'")

    return errors


def main() -> int:
    if not POSTS_DIR.is_dir():
        print(f"ERROR: posts directory not found at {POSTS_DIR}", file=sys.stderr)
        return 1

    post_files = sorted(POSTS_DIR.glob("*/post.json"))
    if not post_files:
        print("WARN: no posts found under posts/*/post.json")
        return 0

    all_errors: list[str] = []
    for post_file in post_files:
        errs = validate_post(post_file)
        if errs:
            all_errors.extend(errs)
        else:
            print(f"OK: {post_file.relative_to(ROOT)}")

    if all_errors:
        print("\nValidation failed:", file=sys.stderr)
        for err in all_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"\nValidated {len(post_files)} post(s) with 0 errors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
