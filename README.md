# apple-journal-to-markdown

Incremental sync script that converts Apple Journal HTML exports into Obsidian-compatible Markdown files.

## Features

- **Incremental**: skips entries that already have a corresponding `.md` file
- **HEIC detection**: uses `sips -g format` to detect the *actual* image format regardless of file extension — Apple Journal exports HEIC files disguised as `.jpg`, `.jpeg`, `.png`, etc.
- **HEIC → JPEG conversion**: converts all non-JPEG images to real JPEG in-place via a temp file, then cleans up the originals
- **Uppercase extension normalization**: renames `.JPG`, `.MP4`, `.MOV`, etc. to lowercase (required for Obsidian on macOS)
- **Standard Markdown image links**: uses `![name](relative/path)` syntax for images; wikilinks `![[name]]` for videos
- **Frontmatter**: date, tags, location (from Journal's overlay), and source link
- **Obsidian reload** at the end to reindex new files

## Requirements

- macOS (uses `sips` for image format detection and conversion)
- Python 3.9+
- Obsidian vault with Apple Journal exports placed at:
  ```
  raw/journal/AppleJournalEntries/Entries/   ← HTML files
  raw/journal/AppleJournalEntries/Resources/ ← images and videos
  ```

## Usage

```bash
# From vault root
python3 apple-journal-to-markdown.py

# Or specify vault path
python3 apple-journal-to-markdown.py --vault /path/to/vault
```

Output `.md` files are written to `raw/journal/`.

## Output format

```markdown
---
date: 2025-07-04
tags:
  - journal
  - apple-journal
location: Nicolson Street, Edinburgh
source:
  - "[[raw/journal/AppleJournalEntries/Entries/2025-07-04_Title.html]]"
created: 2025-07-04
---

![UUID.jpg](AppleJournalEntries/Resources/UUID.jpg)

Journal text here...
```

## As a Claude Code skill

Copy `SKILL.md` into your vault's `.claude/skills/apple-journal-sync/SKILL.md` and the script to `.claude/scripts/apple-journal-sync.py`. Then tell Claude: "同步 Apple Journal" (or add the shortcut to your `CLAUDE.md`).
