# Badgeroff Workspace Agent Instructions

When generating, reviewing, or scheduling content for **Badgeroff** using any Cloud AI agent:

1. **Context first:** Read `docs/BRAND_BIBLE.md` and `docs/IDEA_LEDGER.md`.
2. **Never duplicate ideas or cross-post:**
   - Check every existing row in `docs/IDEA_LEDGER.md` and `posts/*/post.json` before proposing a new concept.
   - **1 post = 1 platform strictly** (enforced by CI in `scripts/validate.py`). Rotate across `instagram` -> `threads` -> `bluesky` -> `x` -> `facebook` so users following multiple channels never see the same post twice.
   - Use `prompts/fabric/create_idea_compass/system.md` to branch into fresh angles and `prompts/fabric/rate_content/system.md` to filter out weak or repetitive ideas.
3. **Flexible visual style & image generation rule:**
   - Keep Badgeroff's core identity (charcoal body, messy slicked-back white top fur, sleepy heavy-lidded eyes, loose crooked dark-red necktie, no piercings), while staying flexible across moods so the feed stays fresh.
   - **NEVER invoke multiple `image-generator` subagents in parallel:** generate images **strictly 1 at a time (sequentially)** to avoid hitting Nano Banana per-minute `429 RESOURCE_EXHAUSTED` rate limits. Always pass `assets/brand/avatar_1x1.jpg` as the character reference.
4. **Follow upstream skills in `.agents/skills/`:**
   - Creating social posts -> `.agents/skills/social/SKILL.md` + `.agents/skills/content-creation/SKILL.md`
   - Generating character/post visuals -> `.agents/skills/image/SKILL.md`
   - Pre-publish review -> `.agents/skills/brand-review/SKILL.md`
   - Long-term planning -> `.agents/skills/content-strategy/SKILL.md`
5. **Keep ledger synced:** Whenever a new `posts/NNN-slug/post.json` is added, append its row (including assigned `Platform`) to `docs/IDEA_LEDGER.md` in the same commit.
