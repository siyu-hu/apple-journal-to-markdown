# apple-journal-to-markdown

A **Claude Code skill** (and standalone script) that converts Apple Journal HTML exports to Obsidian-compatible Markdown. Handles the HEIC-disguised-as-JPEG problem that Apple Journal silently creates.

![](apple_journal_to_md.png)

> **macOS only** — requires `sips`, which is built into macOS and not available on other platforms.

## The problem this solves

Apple Journal exports all photos as HEIC regardless of file extension — files named `.jpg`, `.jpeg`, or `.png` are actually HEIC internally. Obsidian cannot display them. This script detects the real format via `sips` and converts everything to genuine JPEG.

## Features

- **Incremental** — skips entries that already have a `.md` file
- **Format detection** — uses `sips -g format` to identify actual image format, not file extension
- **HEIC → JPEG** — converts all non-JPEG images in-place; cleans up originals
- **Uppercase extension fix** — renames `.JPG`, `.MP4`, `.MOV` etc. to lowercase (Obsidian on macOS requires this)
- **Standard Markdown image links** — `![name](relative/path)` for images; `![[name]]` for videos
- **Frontmatter** — date, tags, location, and a wikilink back to the original HTML

## Requirements

- macOS (uses `sips`, which ships with every Mac)
- Python 3.9+

## Export `AppleJournalEntries/` from your iPhone 

Open Journal app:

> Journal → ··· (top right) → Export All Entries

This creates an `AppleJournalEntries/` folder containing `Entries/` (HTML files) and `Resources/` (media).

Place it anywhere — for example, inside your **Obsidian** vault:

```
vault/
└── raw/journal/
    └── AppleJournalEntries/
        ├── Entries/
        └── Resources/
```


## Usage 1:  as a Claude Code skill 

1. Copy `apple-journal-to-markdown.py` to **`.claude/scripts/`** in your vault
2. Copy `SKILL.md` to **`.claude/skills/apple-journal-sync/SKILL.md`**
3. Add to one sentence your **`CLAUDE.md`**:
   ```
   **When I say "sync journal", read .claude/skills/apple-journal-sync/SKILL.md and run it.**
   ```


## Usage 2: as a standalone script

```bash
# Default layout (run from vault root, export at raw/journal/AppleJournalEntries/)
python3 apple-journal-to-markdown.py

# Custom paths
python3 apple-journal-to-markdown.py \
  --export-dir /path/to/AppleJournalEntries \
  --output-dir /path/to/output/markdown
```

Output `.md` files are written to `--output-dir` (default: `raw/journal/`).

## Output format

```markdown
---
date: 2025-07-04
tags:
  - journal
  - apple-journal
location: Nicolson Street, Edinburgh
source:
  - "[[AppleJournalEntries/Entries/2025-07-04_Title.html]]"
created: 2025-07-04
---

![UUID.jpg](AppleJournalEntries/Resources/UUID.jpg)

Journal text here...
```

## License

MIT
