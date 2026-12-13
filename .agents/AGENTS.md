# Badgeroff Workspace Agent Instructions

When generating, reviewing, or scheduling content for **Badgeroff** using any Cloud AI agent:

1. **Context first:** Read `docs/BRAND_BIBLE.md` and `docs/IDEA_LEDGER.md`.
2. **Never duplicate ideas:** Check every existing row in `docs/IDEA_LEDGER.md` and `posts/*/post.json` before proposing a new concept. Use `prompts/fabric/create_idea_compass/system.md` to branch into fresh angles and `prompts/fabric/rate_content/system.md` to filter out weak or repetitive ideas.
3. **Follow upstream skills in `.agents/skills/`:**
   - Creating social posts -> `.agents/skills/social/SKILL.md` + `.agents/skills/content-creation/SKILL.md`
   - Generating character/post visuals -> `.agents/skills/image/SKILL.md`
   - Pre-publish review -> `.agents/skills/brand-review/SKILL.md`
   - Long-term planning -> `.agents/skills/content-strategy/SKILL.md`
4. **Keep ledger synced:** Whenever a new `posts/NNN-slug/post.json` is added, append its 1-line premise to `docs/IDEA_LEDGER.md` in the same commit.
