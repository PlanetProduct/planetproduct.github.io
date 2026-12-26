# planetproduct.github.io

AI tools, prompts, skills and resources curated by [Planet Product](https://www.planetproduct.org/).

The master list is five Markdown files, one in each section's folder. Edit those and every page updates; there is no build step.

| List | Page |
|---|---|
| [`ai/tools/README.md`](ai/tools/README.md) | `/ai/tools/`: short curated list |
| [`ai/prompts/README.md`](ai/prompts/README.md) | `/ai/prompts/` |
| [`ai/skills/README.md`](ai/skills/README.md) | `/ai/skills/` |
| [`ai/resources/README.md`](ai/resources/README.md) | `/ai/resources/`: talks, papers, podcasts, courses |
| [`ai/landscape/README.md`](ai/landscape/README.md) | `/ai/landscape/`: everything else |

Supporting files for an item (images, attachments, demos) go in a subfolder of its section, e.g. `ai/skills/some-skill/`.

Headings become tree nodes. Text under a heading shows only in the list view.
Put copyable text, such as a prompt, in a ``` block under its heading: it gets a Copy button, and its tree node links to it.
Maps are rendered with [markmap](https://github.com/markmap/markmap).

## Updating the lists

`.claude/skills/ai-essentials-update/` is a [Claude Code](https://claude.com/claude-code) skill that adds, removes, moves, reorders and rechecks entries: give it a link
and a list, and it proposes the wording and category, then publishes once approved. `lists.py` in that folder also works on its own.
Publishing needs write access to this repo.

## Look and feel

The design matches planetproduct.org. Colours and fonts are set in the theme block at the top of `assets/site.css`; the logo, climate stripes,
focus-areas graphic and Manrope font files are in `assets/`. The two sites aren't linked: if planetproduct.org is restyled, update these to match.
Manrope is used under the SIL Open Font License (`assets/manrope-LICENSE.txt`).
Icons are from [Lucide](https://lucide.dev/) (ISC License).
