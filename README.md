# Badgeroff — Content-as-Code & Multi-Platform Social CI/CD

> **Zero fear. Mildly annoyed. Only scared of Mom.**

Repository managing brand assets, character sheets, content posts, and automated multi-platform publishing (Instagram, Facebook Page, TikTok Drafts, X) for the **Badgeroff** character IP.

## Architecture

```text
badgeroff/
├── .github/workflows/
│   ├── validate-content.yml   # PR/Push check: validates post.json schema & media files
│   └── publish-posts.yml      # Scheduled & manual dispatch: resizes & publishes due posts
├── assets/
│   ├── brand/                 # Final avatar, cover banner, logo
│   ├── character/             # Locked character sheets & reusable pose library
│   └── concepts/              # Exploration concept art
├── docs/
│   ├── BRAND_BIBLE.md         # Character lore, visual rules, handles, bio, prompt templates
│   └── SETUP_SECRETS.md       # How to obtain & configure platform API tokens
├── posts/
│   └── 001-intro-badgeroff/
│       ├── post.json          # Post metadata, caption, hashtags, target platforms, status
│       └── images/            # Source artwork for this post
├── scripts/
│   ├── validate.py            # Schema & asset integrity validator
│   ├── prepare_media.py       # Auto-pad/resize images per platform aspect ratio
│   └── publish.py             # Multi-platform publisher (supports --dry-run)
├── .env.example
├── requirements.txt
└── README.md
```

## Quick Start (Local)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 1. Validate all posts & assets
python3 scripts/validate.py

# 2. Test media preparation (outputs to build/media/)
python3 scripts/prepare_media.py --post posts/001-intro-badgeroff

# 3. Dry-run publish (no real API calls)
python3 scripts/publish.py --dry-run
```

## Content Workflow

1. Create a new folder under `posts/NNN-slug/` with `post.json` and `images/`.
2. Open a Pull Request (or push to a branch) -> **`validate-content.yml`** automatically checks JSON schema, character limits, and image presence.
3. Merge to `main` -> **`publish-posts.yml`** publishes posts whose `status` is `"ready"` and `scheduled_at` is due (or trigger manually via GitHub Actions `workflow_dispatch`).
4. See [docs/SETUP_SECRETS.md](docs/SETUP_SECRETS.md) to connect Meta (IG + FB), TikTok, and X APIs.
