# Upstream Rules, Skills & Patterns

All content creation, review, and ideation rules in this repository are sourced directly from vetted open-source repositories — not invented ad-hoc.

| Local Path | Upstream Repository | License | Purpose |
|---|---|---|---|
| `.agents/skills/brand-review/SKILL.md` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) (`marketing/skills/brand-review`) | Apache-2.0 | Brand voice & visual consistency gate before publishing |
| `.agents/skills/content-creation/SKILL.md` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) (`marketing/skills/content-creation`) | Apache-2.0 | Structured multi-channel content drafting workflow |
| `.agents/skills/social/SKILL.md` | [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) (`skills/social`) | MIT | Native social content hooks, anti-AI-cliché rules |
| `.agents/skills/image/SKILL.md` | [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) (`skills/image`) | MIT | Consistent visual/image generation guidelines |
| `.agents/skills/content-strategy/SKILL.md` | [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) (`skills/content-strategy`) | MIT | Long-term pillar planning & scaling strategy |
| `prompts/fabric/create_idea_compass/system.md` | [danielmiessler/fabric](https://github.com/danielmiessler/fabric) (`data/patterns/create_idea_compass`) | MIT | Expand ideas into fresh non-overlapping angles (N/S/E/W) |
| `prompts/fabric/rate_content/system.md` | [danielmiessler/fabric](https://github.com/danielmiessler/fabric) (`data/patterns/rate_content`) | MIT | Score content novelty & quality before shipping |
| `data/topics/corpora/*.json` (16 datasets) | [dariusk/corpora](https://github.com/dariusk/corpora) | CC0-1.0 | Public-domain topic seeds (movies, music, wrestling, games, moods, occupations, foods, venues, monsters) powering `scripts/spin_topics.py` |
| `scripts/render_video.py` (architecture reference) | [harry0703/MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) | MIT | Edge-TTS neural voice + FFmpeg vertical 1080x1920 H.264/AAC rendering & subtitle pipeline |
