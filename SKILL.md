# Skill: apple-journal-sync

Incremental sync of Apple Journal HTML exports to Obsidian Markdown.

## Trigger

User says: "同步 Apple Journal" or "sync apple journal"

## Steps

1. Run the sync script from the vault root:

```bash
python3 .claude/scripts/apple-journal-sync.py --vault .
```

2. Report the output to the user (new files created, skipped, conversion stats).

3. If there are failures, show the filenames and suggest checking that the Resources/ directory contains those files.

## Notes

- The script is incremental — it skips `.md` files that already exist in `raw/journal/`
- All HEIC images (regardless of disguised extension) are converted to real JPEG using macOS `sips`
- Uppercase extensions (`.JPG`, `.MP4`) are automatically normalized to lowercase
- Run from the vault root or pass `--vault /path/to/vault`
