#!/usr/bin/env python3
"""
Badgeroff — Fan Comment Watcher & Notification Trigger (Threads + Bluesky).

STRICTLY READ-ONLY on social APIs — NEVER auto-replies to fans!
Detects new fan comments/replies on Badgeroff's posts, saves them into:
  - data/metrics/comment_inbox.json (dedup history)
  - docs/COMMENT_INBOX.md (readable inbox table)
  - data/metrics/new_comments_alert.md (non-empty ONLY when brand-new comments arrive,
    so GitHub Actions can open a GitHub Issue notification for the human owner to reply in context).
"""

from __future__ import annotations

import json
import os
import warnings
from datetime import datetime, timezone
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
INBOX_JSON = ROOT / "data" / "metrics" / "comment_inbox.json"
INBOX_MD = ROOT / "docs" / "COMMENT_INBOX.md"
ALERT_MD = ROOT / "data" / "metrics" / "new_comments_alert.md"
BSKY_PDS = "https://bsky.social/xrpc"
THREADS_API = "https://graph.threads.net/v1.0"


def load_inbox() -> dict[str, Any]:
    if INBOX_JSON.exists():
        try:
            return json.loads(INBOX_JSON.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"seen_ids": [], "comments": []}


def save_inbox(inbox: dict[str, Any]) -> None:
    INBOX_JSON.parent.mkdir(parents=True, exist_ok=True)
    inbox["seen_ids"] = inbox.get("seen_ids", [])[-500:]
    inbox["comments"] = inbox.get("comments", [])[-100:]
    INBOX_JSON.write_text(json.dumps(inbox, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fetch_threads_comments(seen: set[str]) -> list[dict[str, str]]:
    user_id = os.getenv("THREADS_USER_ID", "").strip()
    token = os.getenv("THREADS_ACCESS_TOKEN", "").strip()
    if not user_id or not token:
        return []

    me_resp = requests.get(
        f"{THREADS_API}/me",
        params={"fields": "id,username", "access_token": token},
        timeout=20,
    )
    if not me_resp.ok:
        return []
    own_user = str(me_resp.json().get("username", "")).lower()

    posts_resp = requests.get(
        f"{THREADS_API}/{user_id}/threads",
        params={"fields": "id,text,permalink", "limit": 10, "access_token": token},
        timeout=20,
    )
    if not posts_resp.ok:
        return []

    found: list[dict[str, str]] = []
    for post in posts_resp.json().get("data", []):
        pid = str(post.get("id", ""))
        post_link = str(post.get("permalink", ""))
        rep_resp = requests.get(
            f"{THREADS_API}/{pid}/replies",
            params={"fields": "id,text,username,timestamp,permalink", "access_token": token},
            timeout=20,
        )
        if not rep_resp.ok:
            continue
        for rep in rep_resp.json().get("data", []):
            rid = f"threads:{rep.get('id', '')}"
            user = str(rep.get("username", ""))
            if not rep.get("id") or rid in seen or user.lower() == own_user:
                continue
            found.append({
                "id": rid,
                "platform": "threads",
                "author": f"@{user}",
                "text": str(rep.get("text", "")).strip(),
                "timestamp": str(rep.get("timestamp", "")),
                "url": str(rep.get("permalink") or post_link),
            })
    return found


def fetch_bluesky_comments(seen: set[str]) -> list[dict[str, str]]:
    handle = os.getenv("BLUESKY_HANDLE", "").strip()
    app_password = os.getenv("BLUESKY_APP_PASSWORD", "").strip()
    if not handle or not app_password:
        return []

    sess_resp = requests.post(
        f"{BSKY_PDS}/com.atproto.server.createSession",
        json={"identifier": handle, "password": app_password},
        timeout=20,
    )
    if not sess_resp.ok:
        return []
    session = sess_resp.json()
    own_did = session["did"]
    headers = {"Authorization": f"Bearer {session['accessJwt']}"}

    notif_resp = requests.get(
        f"{BSKY_PDS}/app.bsky.notification.listNotifications",
        headers=headers,
        params={"limit": 30},
        timeout=20,
    )
    if not notif_resp.ok:
        return []

    found: list[dict[str, str]] = []
    for n in notif_resp.json().get("notifications", []):
        if n.get("reason") not in {"reply", "mention"}:
            continue
        author = n.get("author") or {}
        if author.get("did") == own_did:
            continue
        uri = str(n.get("uri", ""))
        cid_key = f"bluesky:{uri}"
        if not uri or cid_key in seen:
            continue
        author_handle = str(author.get("handle", ""))
        rkey = uri.split("/")[-1] if "/" in uri else ""
        web_url = f"https://bsky.app/profile/{author_handle}/post/{rkey}" if author_handle and rkey else ""
        found.append({
            "id": cid_key,
            "platform": "bluesky",
            "author": f"@{author_handle}",
            "text": str((n.get("record") or {}).get("text", "")).strip(),
            "timestamp": str(n.get("indexedAt", "")),
            "url": web_url,
        })
    return found


def write_inbox_markdown(comments: list[dict[str, str]]) -> None:
    lines = [
        "# Badgeroff — Fan Comment Inbox",
        "",
        f"> Last checked (UTC): `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}`",
        "> Auto-reply is **OFF** by design. Reply manually in context with Badgeroff's sharp-tongued voice.",
        "",
        "| Platform | Author | Comment | Link | Time |",
        "|---|---|---|---|---|",
    ]
    if not comments:
        lines.append("| — | — | No fan comments yet | — | — |")
    else:
        for c in reversed(comments[-50:]):
            text_clean = c.get("text", "").replace("\n", " ").replace("|", "\\|")[:140]
            link = f"[Open]({c['url']})" if c.get("url") else "—"
            lines.append(
                f"| `{c.get('platform')}` | `{c.get('author')}` | {text_clean} | {link} | `{c.get('timestamp', '')[:16]}` |"
            )
    INBOX_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    inbox = load_inbox()
    seen = set(inbox.get("seen_ids", []))

    new_items = fetch_threads_comments(seen) + fetch_bluesky_comments(seen)

    for item in new_items:
        inbox.setdefault("seen_ids", []).append(item["id"])
        inbox.setdefault("comments", []).append(item)

    save_inbox(inbox)
    write_inbox_markdown(inbox.get("comments", []))

    if new_items:
        alert_lines = [
            f"Found **{len(new_items)} new fan comment(s)** on Badgeroff posts — jump in and reply in context:",
            "",
        ]
        for item in new_items:
            link_str = f" — [Open post]({item['url']})" if item.get("url") else ""
            alert_lines.append(f"- **[{item['platform']}] {item['author']}:** {item['text']}{link_str}")
        ALERT_MD.write_text("\n".join(alert_lines) + "\n", encoding="utf-8")
        print(f"NEW_COMMENTS={len(new_items)}")
    else:
        if ALERT_MD.exists():
            ALERT_MD.unlink()
        print("NEW_COMMENTS=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
