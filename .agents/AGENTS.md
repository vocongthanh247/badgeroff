# Badgeroff Workspace Agent Instructions

When generating, reviewing, or scheduling content for **Badgeroff** using any Cloud AI agent:

1. **Context first:** Read `docs/BRAND_BIBLE.md` and `docs/IDEA_LEDGER.md`.
2. **Never duplicate ideas or cross-post:**
   - Check every existing row in `docs/IDEA_LEDGER.md` and `posts/*/post.json` before proposing a new concept.
   - **1 post = 1 platform strictly** (enforced by CI in `scripts/validate.py`). Rotate across the **4 active CI/CD platforms** (`instagram` -> `threads` -> `bluesky` -> `facebook`) so users following multiple channels never see the same post twice.
   - **Skip X (Twitter) by default:** Do NOT generate image posts for `x` unless explicitly requested by the user (X API requires Pay-Per-Use credits and returns `402` in CI/CD — save image quota for the 4 active platforms).
   - **4-Panel Comics = 1 Single 2×2 Grid Image (NO Carousel Slicing):** Always publish 4-panel comics as **1 single 2×2 grid image** on ALL platforms (including Instagram) so viewers read all 4 panels in one glance without having to swipe (`split_2x2_carousel: false`).
   - **Deadpan Art × Real-Life Caption Rule (CORE VIRAL FORMULA):**
     - **Image (Vô tri / Absurd Deadpan):** Keep the artwork hilariously deadpan, absurd, and **text-free** (1–2 core animals: Badgeroff, Giraffe, Crocodile, Snake in a bizarre or unbothered pose/situation). No text inside the image = 100% compatible with both Cloudflare Flux (`scripts/generate_image_free.py`) and Nano Banana!
     - **Caption (Rất đời / Hyper-Relatable):** NEVER describe or narrate the picture literally! Pair the absurd deadpan image with a painfully relatable everyday-life English caption (work exhaustion, pretending to listen on calls, 2 AM overthinking, broke-but-buying-coffee, canceling plans, introvert energy) so readers laugh and tag friends.
   - **STRICT PUBLISH GATE — Explicit User Confirmation Required:** NEVER publish live (`scripts/publish.py`) or flip `status` to `"ready"` until the user explicitly reviews and confirms the final image, caption, and format!
   - **NO Code-Generated Video Hacks (HARD BAN):** NEVER propose, promise, or build procedural Python/FFmpeg/OpenCV video animations from static images (they cap out at low quality and waste the user's time). Stick strictly to high-quality 2D static comics/images unless the user brings a real AI video tool/clip themselves.
   - Use `prompts/fabric/create_idea_compass/system.md` to branch into fresh angles and `prompts/fabric/rate_content/system.md` to filter out weak or repetitive ideas.
3. **Universe DNA #1 — TRUE UGLY-CUTE + World-Matched Costume Rule (CRITICAL):**
   - **Mandatory Universe Visual DNA & 4-Character Core Cast (CRITICAL):**
     - **TRUE UGLY-CUTE DOODLE** (master reference: `assets/concepts/concept_05_true_ugly_master.jpg`, style `7. WEBCOMIC_DOODLE` in `docs/STYLE_CATALOG.md`) is the **#1 default visual DNA** unless the user explicitly specifies another style code (`1`–`14`).
     - **Core Cast (Stories MUST revolve around these 4 characters):**
       1. **Badgeroff (Honey Badger):** Lumpy charcoal-black potato-blob, messy off-white dorsal fur, vacant `• _ •` dot eyes.
       2. **Giraffe:** Absurdly tall wobbly noodle-necked yellow blob with scribbled brown spots, constantly bonking head/panicking.
       3. **Crocodile:** Lumpy dark-green sausage-blob with crooked zigzag teeth and stubby legs, fake-tough boss energy.
       4. **Snake:** Crooked wiggly green noodle-scribble with derpy dot eyes, sneaky/dramatic instigator.
     - Every character in the universe must be drawn intentionally crude, lumpy, and hilariously ugly-cute: asymmetrical potato-blob proportions, tiny wide-set vacant black dot eyes (`• _ •`) or derpy cross-eyes, stubby noodle/stick limbs, uneven wobbly amateur marker/MS-Paint black outlines, scribbly imperfect flat matte fills, ZERO shading, ZERO gradients, ZERO polished TV-cartoon or 3D CGI anatomy.
   - **Badgeroff Core Identity:** Lumpy potato-blob charcoal-black honey badger, scribbly messy white dorsal fur patch, vacant `• _ •` unbothered face.
   - **World-Matched Costume & Props (MUST change per topic):** Never force the red office necktie or office cubicle onto non-office topics! Transform outfits & settings 100% for each spun world (`anime_wibu`, `gangster_fighting`, `cinema_movies`, `music_singing`, `everyday_chaos`, holidays, etc.).
   - **ABSOLUTE BAN — Zero Image Recycling / Fresh From Scratch Only (NON-NEGOTIABLE):**
     - **STRICTLY FORBIDDEN:** NEVER pass any existing image (avatar, cover, concept art, or another post's artwork) as an input/edit/reference image to generate new posts. NEVER take 1 image and edit, repaint, or regenerate variations from it!
     - **100% Text-to-Image From Scratch:** Every single post MUST be generated **completely fresh from scratch** using text-only prompts describing the Universe DNA + the newly spun topic (`scripts/spin_topics.py` / user brief).
     - **Anti-Paper-Doll & Variety Check:** NEVER generate a stiff standing/arms-crossed character on a blank white void with a prop slapped on top. Every new illustration MUST introduce **all 3**: (1) a fresh **camera angle**, (2) a genuinely new **body pose/action**, and (3) a **crudely drawn storytelling environment/background**!
   - **Sequential Image Generation & 429 Stop Rule (CRITICAL):**
     - NEVER invoke multiple `image-generator` subagents in parallel; generate strictly **1 image at a time** sequentially.
     - On `429 RESOURCE_EXHAUSTED`, **STOP calling `image-generator` immediately** (do NOT retry or switch chat models expecting a reset — `generate_image` has its own separate ~4-hour quota window). Report the exact reset countdown and write `post.json` + `art_brief` drafts so artwork can be generated cleanly after the reset.
4. **Follow upstream skills in `.agents/skills/`:**
   - Creating social posts -> `.agents/skills/social/SKILL.md` + `.agents/skills/content-creation/SKILL.md`
   - Generating character/post visuals -> `.agents/skills/image/SKILL.md`
   - Pre-publish review -> `.agents/skills/brand-review/SKILL.md`
   - Long-term planning -> `.agents/skills/content-strategy/SKILL.md`
5. **Keep ledger synced:** Whenever a new `posts/NNN-slug/post.json` is added, append its row (including assigned `Platform`) to `docs/IDEA_LEDGER.md` in the same commit.
6. **Voice & Caption Tone — Sassy, Sharp-Tongued Honey Badger ("Đanh đá"):** Every English caption, comic speech bubble, and `first_comment` MUST carry Badgeroff's unapologetic, sharp-tongued, sarcastic honey-badger attitude — blunt, petty, zero people-pleasing, playfully savage (never generic/polite corporate fluff, never crossing into hate speech).
7. **Fan Comments — Notify Only (NEVER Auto-Reply Fans):** Do NOT auto-reply to comments left on Badgeroff's own posts (`scripts/watch_comments.py` only triggers a GitHub Issue notification so the human owner replies in context). Automated community engagement (`scripts/engage_bluesky.py`) is strictly for outbound discovery on Bluesky.
