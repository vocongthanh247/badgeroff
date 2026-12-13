# Setting Up API Secrets for Multi-Platform CI/CD

Configure these secrets in GitHub under **Settings -> Secrets and variables -> Actions -> New repository secret** (or locally in `.env`, which is gitignored).

## 1. Meta (Instagram + Facebook Page)
Instagram Business/Creator accounts linked to a Facebook Page share the **Meta Graph API**.

- `META_PAGE_ID`: Your Facebook Page ID (`Badgeroff`).
- `META_IG_USER_ID`: Your Instagram Professional Account ID (obtained via `GET /{META_PAGE_ID}?fields=instagram_business_account`).
- `META_ACCESS_TOKEN`: Long-lived Page Access Token with permissions:
  - `pages_manage_posts`
  - `pages_read_engagement`
  - `instagram_basic`
  - `instagram_content_publish`
- `PUBLIC_MEDIA_BASE_URL`: Public HTTPS base URL where Instagram can fetch images (Instagram Graph API requires a public image URL — e.g. `https://raw.githubusercontent.com/<user>/badgeroff/main` or an S3/Cloudflare R2 bucket).

## 2. TikTok (Draft Upload — Recommended)
Using TikTok's **Content Posting API** to push images into your TikTok **Inbox/Drafts** lets you add trending audio manually in 15 seconds before hitting Post (avoids unaudited-app restrictions and maximizes reach).

- `TIKTOK_ACCESS_TOKEN`: OAuth2 user access token with `video.upload` scope.

## 3. X (Twitter) — Optional
- `X_API_KEY`
- `X_API_SECRET`
- `X_ACCESS_TOKEN`
- `X_ACCESS_SECRET`

## Security Notes
- Never commit `.env` or real tokens into Git.
- Rotate long-lived Meta tokens before expiry (every ~60 days, or use a System User token in Meta Business Manager that does not expire).
