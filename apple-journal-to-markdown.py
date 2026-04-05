#!/usr/bin/env python3
"""
Apple Journal → Markdown sync script.

Converts Apple Journal HTML exports to Obsidian-compatible .md files.

- Incremental: skips entries that already have a corresponding .md file
- Detects real image format via sips (Apple Journal exports HEIC disguised
  as .jpg / .jpeg / .png — all are converted to real JPEG in-place)
- Normalizes uppercase extensions (.JPG → .jpg, .MP4 → .mp4) required by
  Obsidian on macOS case-insensitive filesystems
- Images use standard Markdown syntax; videos use Obsidian wikilinks
- Appends an Obsidian wikilink back to the original HTML in frontmatter

Usage:
    python3 apple-journal-to-markdown.py \\
        --export-dir /path/to/AppleJournalEntries \\
        --output-dir /path/to/output/journal

    # From vault root (default layout):
    python3 apple-journal-to-markdown.py

Requirements: macOS with sips (built-in since OS X 10.3)
"""

import argparse
import os
import re
import subprocess
import sys
from html.parser import HTMLParser

# Default paths relative to cwd (matches a common Obsidian vault layout where
# the Apple Journal export is placed at raw/journal/AppleJournalEntries/)
DEFAULT_EXPORT_DIR = "raw/journal/AppleJournalEntries"
DEFAULT_OUTPUT_DIR = "raw/journal"


# ── HTML parser ────────────────────────────────────────────────────────────────

class JournalParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self._in_page_header = False
        self._in_title       = False
        self._in_body_text   = False
        self._in_overlay     = False
        self._cur_para       = ""

        self.date_str   = ""
        self.title      = ""
        self.paragraphs = []
        self.images     = []   # filenames only, in order
        self.videos     = []
        self.locations  = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")

        if tag == "div":
            if "pageHeader" in cls:              self._in_page_header = True
            if "title" in cls.split():           self._in_title       = True
            if "bodyText" in cls:                self._in_body_text   = True
            if "gridItemOverlayFooter" in cls:   self._in_overlay     = True

        elif tag == "p" and self._in_body_text:
            self._cur_para = ""

        elif tag == "img":
            src = a.get("src", "")
            if "../Resources/" in src:
                self.images.append(src.replace("../Resources/", ""))

        elif tag == "source":
            src = a.get("src", "")
            if "../Resources/" in src:
                self.videos.append(src.replace("../Resources/", ""))

    def handle_endtag(self, tag):
        if tag == "div":
            self._in_page_header = False
            self._in_title       = False
            self._in_body_text   = False
            self._in_overlay     = False
        elif tag == "p":
            text = self._cur_para.strip()
            if text:
                self.paragraphs.append(text)
            self._cur_para = ""

    def handle_data(self, data):
        text = data.strip()
        if not text:
            return
        if self._in_page_header and not self.date_str:
            self.date_str = text
        elif self._in_title and not self.title:
            self.title = text
        elif self._in_body_text:
            self._cur_para += data          # preserve internal whitespace
        elif self._in_overlay:
            if text not in self.locations:
                self.locations.append(text)


# ── Helpers ────────────────────────────────────────────────────────────────────

def parse_date(date_str):
    """'Friday, August 1, 2025' → '2025-08-01'"""
    import datetime
    try:
        return datetime.datetime.strptime(date_str.strip(), "%A, %B %d, %Y").strftime("%Y-%m-%d")
    except ValueError:
        return ""


def sanitize_filename(name):
    """Replace characters that are invalid in filenames."""
    return (name
            .replace("/",  "／")   # fullwidth solidus
            .replace("\\", "＼")
            .replace(":",  "：")
            .replace("\0", "")
            .strip())


def derive_md_name(html_fname, html_title, date):
    """Derive the target .md filename from the HTML filename + parsed title."""
    base = html_fname[:-5]                          # strip .html
    title = re.sub(r"^\d{4}-\d{2}-\d{2}_", "", base).replace("_", " ").strip()

    if html_title:
        t = html_title.strip('"').strip()
        has_cjk = any("\u4e00" <= c <= "\u9fff" for c in t)
        if has_cjk or len(t) > 3:
            title = t

    return sanitize_filename(f"{date} {title}") + ".md"


def convert_heic(src_path, dst_path):
    """Convert any sips-readable image to JPEG. Returns True on success."""
    result = subprocess.run(
        ["sips", "-s", "format", "jpeg", src_path, "--out", dst_path],
        capture_output=True,
    )
    return result.returncode == 0 and os.path.exists(dst_path)


def normalize_ext(fname):
    """Lowercase the extension."""
    base, ext = os.path.splitext(fname)
    return base + ext.lower()


def rename_uppercase_extensions(resources_dir):
    """
    Rename files with uppercase extensions to lowercase (.JPG→.jpg, .MP4→.mp4, etc.)

    On macOS (case-insensitive filesystem) a direct rename is a no-op when only
    the case differs, so we go through a temp name.
    Returns count of files renamed.
    """
    renamed = 0
    for fname in os.listdir(resources_dir):
        base, ext = os.path.splitext(fname)
        if not ext or ext == ext.lower():
            continue
        src = os.path.join(resources_dir, fname)
        tmp = src + ".__tmp__"
        dst = os.path.join(resources_dir, base + ext.lower())
        os.rename(src, tmp)
        os.rename(tmp, dst)
        renamed += 1
    return renamed


def convert_all_fake_images(resources_dir):
    """
    Scan all image files in resources_dir. Files whose actual format is not
    JPEG (Apple Journal exports HEIC disguised as .jpg / .jpeg / .png) are
    converted to real JPEG in-place via a temp file.

    Returns (converted, failed) counts.
    """
    IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
    converted = 0
    failed = 0
    for fname in os.listdir(resources_dir):
        _, ext = os.path.splitext(fname)
        if ext.lower() not in IMAGE_SUFFIXES:
            continue
        fpath = os.path.join(resources_dir, fname)
        r = subprocess.run(["sips", "-g", "format", fpath], capture_output=True, text=True)
        fmt = next(
            (line.split("format:")[-1].strip() for line in r.stdout.splitlines() if "format:" in line),
            ""
        )
        if fmt == "jpeg":
            continue

        base     = os.path.splitext(fname)[0]
        jpg_name = base + ".jpg"
        jpg_path = os.path.join(resources_dir, jpg_name)
        tmp_path = jpg_path + ".__converting__.jpg"

        if convert_heic(fpath, tmp_path):
            os.replace(tmp_path, jpg_path)
            if fname != jpg_name and os.path.exists(fpath):
                os.remove(fpath)
            converted += 1
        else:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            failed += 1
    return converted, failed


# ── Core sync ──────────────────────────────────────────────────────────────────

def sync(export_dir, output_dir):
    entries_dir   = os.path.join(export_dir, "Entries")
    resources_dir = os.path.join(export_dir, "Resources")

    for label, p in [("Entries", entries_dir), ("Resources", resources_dir), ("output", output_dir)]:
        if not os.path.isdir(p):
            sys.exit(f"Directory not found ({label}): {p}")

    # Relative path from output_dir to resources_dir (used in Markdown links)
    rel_resources = os.path.relpath(resources_dir, output_dir)

    # Normalize uppercase extensions (.JPG → .jpg, etc.)
    renamed = rename_uppercase_extensions(resources_dir)
    if renamed:
        print(f"  Extensions lowercased : {renamed} file(s)")

    # Convert all disguised HEIC images to real JPEG
    cvt, cvt_fail = convert_all_fake_images(resources_dir)
    if cvt or cvt_fail:
        msg = f"  Format conversion     : {cvt} converted"
        if cvt_fail:
            msg += f", {cvt_fail} failed"
        print(msg)

    html_files   = sorted(f for f in os.listdir(entries_dir) if f.endswith(".html"))
    existing_mds = set(os.listdir(output_dir))

    stats = {
        "total":     len(html_files),
        "new":       [],
        "skipped":   0,
        "heic_ok":   0,
        "heic_fail": [],
    }

    IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif"}
    VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".webm"}

    for html_fname in html_files:

        # ── Parse ──────────────────────────────────────────────────────────────
        html_path = os.path.join(entries_dir, html_fname)
        with open(html_path, encoding="utf-8") as f:
            raw = f.read()

        parser = JournalParser()
        parser.feed(raw)

        date = parse_date(parser.date_str)
        if not date:
            m = re.match(r"(\d{4}-\d{2}-\d{2})", html_fname)
            date = m.group(1) if m else "0000-00-00"

        md_name = derive_md_name(html_fname, parser.title, date)

        # ── Skip if already exists ─────────────────────────────────────────────
        if md_name in existing_mds:
            stats["skipped"] += 1
            continue

        # ── Ensure images are real JPEG ────────────────────────────────────────
        # Apple Journal uses HEIC for all photos regardless of file extension.
        # convert_all_fake_images() above handles the bulk; this loop catches
        # any that were added between runs or missed the first pass.
        for img in parser.images:
            n     = normalize_ext(img)
            fpath = os.path.join(resources_dir, n)
            if not os.path.exists(fpath):
                fpath = os.path.join(resources_dir, img)
            if not os.path.exists(fpath):
                # Already converted by convert_all_fake_images() earlier
                jpg_fname = re.sub(r"\.[^.]+$", ".jpg", normalize_ext(img))
                if os.path.exists(os.path.join(resources_dir, jpg_fname)):
                    stats["heic_ok"] += 1
                else:
                    stats["heic_fail"].append(img)
                continue

            r = subprocess.run(["sips", "-g", "format", fpath], capture_output=True, text=True)
            fmt = next(
                (line.split("format:")[-1].strip() for line in r.stdout.splitlines() if "format:" in line),
                ""
            )
            if fmt == "jpeg":
                continue

            jpg_fname = re.sub(r"\.[^.]+$", ".jpg", n)
            jpg_path  = os.path.join(resources_dir, jpg_fname)

            if os.path.abspath(fpath) == os.path.abspath(jpg_path):
                # Source and target are the same file — convert via temp
                tmp_path = jpg_path + ".__converting__.jpg"
                if convert_heic(fpath, tmp_path):
                    os.replace(tmp_path, jpg_path)
                    stats["heic_ok"] += 1
                else:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                    stats["heic_fail"].append(img)
            else:
                if os.path.exists(jpg_path):
                    r2 = subprocess.run(["sips", "-g", "format", jpg_path], capture_output=True, text=True)
                    if "jpeg" in r2.stdout:
                        stats["heic_ok"] += 1
                        continue
                if convert_heic(fpath, jpg_path):
                    stats["heic_ok"] += 1
                else:
                    stats["heic_fail"].append(img)

        # ── Build media block ──────────────────────────────────────────────────
        media_lines = []
        seen = set()

        def add_media(fname):
            if fname in seen:
                return
            seen.add(fname)
            n = normalize_ext(fname)
            _, ext = os.path.splitext(n)
            if ext in IMAGE_EXTS:
                jpg = re.sub(r"\.[^.]+$", ".jpg", n)
                if jpg != n and os.path.exists(os.path.join(resources_dir, jpg)):
                    media_lines.append(f"![{jpg}]({rel_resources}/{jpg})")
                elif os.path.exists(os.path.join(resources_dir, n)):
                    media_lines.append(f"![{n}]({rel_resources}/{n})")
                else:
                    media_lines.append(f"![{n}]({rel_resources}/{n})<!-- file not found -->")
            else:
                media_lines.append(f"![[{n}]]")

        for img in parser.images:
            add_media(img)
        for vid in parser.videos:
            add_media(vid)

        # ── Frontmatter ────────────────────────────────────────────────────────
        # Source wikilink: relative path from output_dir to the HTML file
        rel_html = os.path.relpath(html_path, output_dir)
        location_line = f"location: {parser.locations[0]}" if parser.locations else "location:"
        frontmatter = (
            f"---\n"
            f"date: {date}\n"
            f"tags:\n"
            f"  - journal\n"
            f"  - apple-journal\n"
            f"{location_line}\n"
            f"source:\n"
            f'  - "[[{rel_html}]]"\n'
            f"created: {date}\n"
            f"---"
        )

        # ── Assemble ───────────────────────────────────────────────────────────
        parts = [frontmatter]
        if media_lines:
            parts.append("\n".join(media_lines))
        if parser.paragraphs:
            parts.append("\n\n".join(parser.paragraphs))

        md_content = "\n\n".join(parts) + "\n"

        out_path = os.path.join(output_dir, md_name)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(md_content)

        stats["new"].append(md_name)
        existing_mds.add(md_name)

    return stats


# ── Report ─────────────────────────────────────────────────────────────────────

def print_report(stats):
    print("\nApple Journal sync complete")
    print(f"  HTML entries scanned  : {stats['total']}")
    print(f"  New Markdown files    : {len(stats['new'])}")
    for name in stats["new"]:
        print(f"    + {name}")
    print(f"  Skipped (exist)       : {stats['skipped']}")
    print(f"  Images converted      : {stats['heic_ok']}", end="")
    if stats["heic_fail"]:
        print(f"  ({len(stats['heic_fail'])} failed)")
        for f in stats["heic_fail"]:
            print(f"    - {f}")
    else:
        print()


# ── Entry point ────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(
        description="Convert Apple Journal HTML exports to Obsidian-compatible Markdown."
    )
    p.add_argument(
        "--export-dir",
        default=os.path.join(os.getcwd(), DEFAULT_EXPORT_DIR),
        metavar="DIR",
        help=(
            "Path to the AppleJournalEntries/ folder produced by the Journal export "
            f"(default: <cwd>/{DEFAULT_EXPORT_DIR})"
        ),
    )
    p.add_argument(
        "--output-dir",
        default=os.path.join(os.getcwd(), DEFAULT_OUTPUT_DIR),
        metavar="DIR",
        help=(
            "Directory where .md files will be written "
            f"(default: <cwd>/{DEFAULT_OUTPUT_DIR})"
        ),
    )
    args = p.parse_args()

    stats = sync(os.path.abspath(args.export_dir), os.path.abspath(args.output_dir))
    print_report(stats)

    if stats["new"]:
        print("\nReloading Obsidian to index new files...")
        subprocess.run(["obsidian", "reload"], capture_output=True)


if __name__ == "__main__":
    main()
