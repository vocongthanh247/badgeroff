# Badgeroff Workspace Agent Instructions

When generating, reviewing, or scheduling content for **Badgeroff** using any Cloud AI agent:

1. **Context first:** Read `docs/BRAND_BIBLE.md` and `docs/IDEA_LEDGER.md`.
2. **Never duplicate ideas or cross-post:**
   - Check every existing row in `docs/IDEA_LEDGER.md` and `posts/*/post.json` before proposing a new concept.
   - **1 post = 1 platform strictly** (enforced by CI in `scripts/validate.py`). Rotate across `instagram` -> `threads` -> `bluesky` -> `x` -> `facebook` so users following multiple channels never see the same post twice.
   - Use `prompts/fabric/create_idea_compass/system.md` to branch into fresh angles and `prompts/fabric/rate_content/system.md` to filter out weak or repetitive ideas.
3. **World-Matched Costume & Visual Chameleon Rule (CRITICAL):**
   - **Core DNA (never changes):** Chubby honey badger silhouette, messy white dorsal/top fur, sleepy heavy-lidded unbothered eyes, indie ugly-cute marker doodle style.
   - **World-Matched Costume & Props (MUST change per topic):** Badgeroff is an actor/cosplayer who dresses 100% for the story's world—never force the red office necktie or office cubicle onto non-office topics!
     - *Anime / Wibu* -> full anime cosplay (e.g., Gojo blindfold + Jujutsu collar, shonen gi, mecha suit).
     - *Gangster / Fighting* -> leather jacket, Yakuza open shirt, gold chain, toothpick, dark alley.
     - *Music / Singing* -> rockstar jacket, karaoke mic, electric guitar, stage lights.
     - *Cinema / Movies* -> noir trench coat, Matrix shades, heist suit, etc.
     - *Office* -> ONLY then wear the crooked dark-red office necktie.
   - **No Recycled Pose / Anti-Paper-Doll Rule (CRITICAL):**
     - NEVER generate a stiff standing/arms-crossed Badgeroff on a blank white void with a prop slapped on top (no lazy "paper-doll dress-up" clones of `concept_02_ugly_cute.jpg` or `avatar_1x1.jpg`).
     - Every new illustration MUST introduce **all 3**: (1) a fresh **camera angle** (low-angle, top-down, over-the-shoulder, dynamic dutch tilt, wide cinematic), (2) a genuinely new **body pose/action** (dodging, climbing, eating, driving, burrowing, sprawling), and (3) a **storytelling environment/background** — even when using `7. WEBCOMIC_DOODLE`!
     - When drawing a brand-new dynamic action pose, describe the style using `docs/STYLE_CATALOG.md` keywords instead of feeding a stiff standing reference image that locks the model into cloning the same pose.
   - **Sequential Image Generation & 429 Stop Rule (CRITICAL):**
     - NEVER invoke multiple `image-generator` subagents in parallel; generate strictly **1 image at a time** sequentially.
     - On `429 RESOURCE_EXHAUSTED`, **STOP calling `image-generator` immediately** (do NOT retry or switch chat models expecting a reset — `generate_image` has its own separate ~4-hour quota window). Report the exact reset countdown and write `post.json` + `art_brief` drafts so artwork can be generated cleanly after the reset.
4. **Follow upstream skills in `.agents/skills/`:**
   - Creating social posts -> `.agents/skills/social/SKILL.md` + `.agents/skills/content-creation/SKILL.md`
   - Generating character/post visuals -> `.agents/skills/image/SKILL.md`
   - Pre-publish review -> `.agents/skills/brand-review/SKILL.md`
   - Long-term planning -> `.agents/skills/content-strategy/SKILL.md`
5. **Keep ledger synced:** Whenever a new `posts/NNN-slug/post.json` is added, append its row (including assigned `Platform`) to `docs/IDEA_LEDGER.md` in the same commit.
