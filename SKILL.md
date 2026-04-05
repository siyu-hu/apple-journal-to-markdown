# Skill: apple-journal-sync

Sync Apple Journal HTML exports to Obsidian-compatible Markdown.

## When to use

User says something like "sync journal", "sync apple journal", or "convert journal entries".

## Steps

1. Run from the vault root:

```bash
python3 .claude/scripts/apple-journal-to-markdown.py
```

Or with explicit paths:

```bash
python3 .claude/scripts/apple-journal-to-markdown.py \
  --export-dir raw/journal/AppleJournalEntries \
  --output-dir raw/journal
```

2. Report back: new files created, skipped count, any conversion failures.

## What the script does

- Converts each `.html` entry in `Entries/` to a `.md` file in `--output-dir`
- Detects and converts HEIC-disguised images (Apple Journal exports all photos as HEIC regardless of extension)
- Normalizes uppercase file extensions for Obsidian compatibility
- Skips entries that already have a corresponding `.md` (incremental)
