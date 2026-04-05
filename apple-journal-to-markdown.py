#!/usr/bin/env python3
"""
Apple Journal → Markdown sync script.

Converts HTML exports from Apple Journal (Entries/) to .md files in raw/journal/.
- Incremental: skips entries that already have a corresponding .md file
- HEIC → JPG conversion via macOS sips (same directory, same name, .jpg extension)
- Image/video wikilinks point to original Resources/ location
- Runs `obsidian reload` at the end to reindex new files

Usage:
    python3 apple-journal-sync.py [--vault /path/to/vault]

Defaults assume script is run from the vault root.
"""

import argparse
import os
import re
import subprocess
import sys
from html.parser import HTMLParser


# ── Paths ──────────────────────────────────────────────────────────────────────

def resolve_paths(vault_root):
    return {
        "entries":   os.path.join(vault_root, "raw/journal/AppleJournalEntries/Entries"),
        "resources": os.path.join(vault_root, "raw/journal/AppleJournalEntries/Resources"),
        "output":    os.path.join(vault_root, "raw/journal"),
    }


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


def convert_heic(heic_path, jpg_path):
    """Convert a HEIC file to JPEG using macOS sips. Returns True on success."""
    result = subprocess.run(
        ["sips", "-s", "format", "jpeg", heic_path, "--out", jpg_path],
        capture_output=True,
    )
    return result.returncode == 0 and os.path.exists(jpg_path)


def heic_to_jpg_name(fname):
    """'UUID.HEIC' or 'UUID.heic' → 'UUID.jpg'"""
    return re.sub(r"\.heic$", ".jpg", fname, flags=re.IGNORECASE)


def normalize_ext(fname):
    """Lowercase the extension."""
    base, ext = os.path.splitext(fname)
    return base + ext.lower()


def rename_uppercase_extensions(resources_dir):
    """
    Rename files with uppercase extensions to lowercase (.JPG→.jpg, .MP4→.mp4 etc.)
    On macOS (case-insensitive FS) we use a two-step rename via a temp name to
    avoid the OS treating src and dst as the same file.
    Returns count of files renamed.
    """
    renamed = 0
    # Use exact listing to get actual on-disk names
    for fname in os.listdir(resources_dir):
        base, ext = os.path.splitext(fname)
        if not ext or ext == ext.lower():
            continue
        new_name = base + ext.lower()
        src = os.path.join(resources_dir, fname)
        dst = os.path.join(resources_dir, new_name)
        # Two-step via temp name (required on case-insensitive macOS)
        tmp = src + ".__tmp__"
        os.rename(src, tmp)
        os.rename(tmp, dst)
        renamed += 1
    return renamed


def convert_all_fake_images(resources_dir):
    """
    Scan ALL image files in resources_dir. Any file whose real format is
    not JPEG (typically HEIC disguised as .jpg/.jpeg/.png) gets converted
    to real JPEG in-place via a temp file.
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
        r = subprocess.run(
            ["sips", "-g", "format", fpath],
            capture_output=True, text=True,
        )
        fmt = ""
        for line in r.stdout.splitlines():
            if "format:" in line:
                fmt = line.split("format:")[-1].strip()
        if fmt == "jpeg":
            continue

        # Convert to real JPEG, target is always .jpg
        base = os.path.splitext(fname)[0]
        jpg_name = base + ".jpg"
        jpg_path = os.path.join(resources_dir, jpg_name)
        tmp_path = jpg_path + ".__converting__.jpg"
        if convert_heic(fpath, tmp_path):
            os.replace(tmp_path, jpg_path)
            # Remove the original if it has a different name (e.g. .png, .jpeg)
            if fname != jpg_name and os.path.exists(fpath):
                os.remove(fpath)
            converted += 1
        else:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            failed += 1
    return converted, failed


# ── Core sync ──────────────────────────────────────────────────────────────────

def sync(vault_root):
    paths = resolve_paths(vault_root)

    for key, p in paths.items():
        if not os.path.isdir(p):
            sys.exit(f"Directory not found: {p}")

    # Normalize all uppercase extensions in Resources (.JPG→.jpg, .MP4→.mp4, etc.)
    renamed = rename_uppercase_extensions(paths["resources"])
    if renamed:
        print(f"  扩展名大写→小写: {renamed} 个文件")

    # Convert ALL fake images (HEIC disguised as .jpg/.jpeg/.png) to real JPEG
    cvt, cvt_fail = convert_all_fake_images(paths["resources"])
    if cvt or cvt_fail:
        print(f"  格式修正: {cvt} 个成功", end="")
        if cvt_fail:
            print(f"，{cvt_fail} 个失败", end="")
        print()

    html_files   = sorted(f for f in os.listdir(paths["entries"]) if f.endswith(".html"))
    existing_mds = set(os.listdir(paths["output"]))

    stats = {
        "total":      len(html_files),
        "new":        [],
        "skipped":    0,
        "heic_ok":    0,
        "heic_fail":  [],
    }

    for html_fname in html_files:

        # ── Parse ──────────────────────────────────────────────────────────────
        html_path = os.path.join(paths["entries"], html_fname)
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

        # ── Convert non-JPEG images to real JPEG ──────────────────────────────
        # Apple Journal exports HEIC files with ALL kinds of extensions
        # (.heic, .jpg, .jpeg, .png). We use sips to check actual format
        # and convert anything that isn't real JPEG.
        for img in parser.images:
            n = normalize_ext(img)
            fpath = os.path.join(paths["resources"], n)
            if not os.path.exists(fpath):
                fpath = os.path.join(paths["resources"], img)
            if not os.path.exists(fpath):
                # May have already been converted by convert_all_fake_images()
                jpg_fname = re.sub(r"\.[^.]+$", ".jpg", normalize_ext(img))
                jpg_path  = os.path.join(paths["resources"], jpg_fname)
                if os.path.exists(jpg_path):
                    stats["heic_ok"] += 1
                else:
                    stats["heic_fail"].append(img)
                continue

            # Check actual format with sips
            r = subprocess.run(
                ["sips", "-g", "format", fpath],
                capture_output=True, text=True,
            )
            fmt = ""
            for line in r.stdout.splitlines():
                if "format:" in line:
                    fmt = line.split("format:")[-1].strip()
            if fmt == "jpeg":
                continue  # already a real JPEG

            # Target .jpg name
            jpg_fname = re.sub(r"\.[^.]+$", ".jpg", n)
            jpg_path  = os.path.join(paths["resources"], jpg_fname)

            # If source == target (e.g. a .jpg that is actually HEIC),
            # convert via a temp file then replace in-place.
            if os.path.abspath(fpath) == os.path.abspath(jpg_path):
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
                    # Target already exists; check if it's real JPEG
                    r2 = subprocess.run(
                        ["sips", "-g", "format", jpg_path],
                        capture_output=True, text=True,
                    )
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

        # Relative path from raw/journal/ to Resources/
        rel_prefix = "AppleJournalEntries/Resources"

        IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif"}
        VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".webm"}

        def add_media(fname):
            if fname in seen:
                return
            seen.add(fname)
            n = normalize_ext(fname)
            _, ext = os.path.splitext(n)
            if ext in IMAGE_EXTS:
                # Use .jpg version if a converted file exists
                jpg = re.sub(r"\.[^.]+$", ".jpg", n)
                if jpg != n and os.path.exists(os.path.join(paths["resources"], jpg)):
                    media_lines.append(f"![{jpg}]({rel_prefix}/{jpg})")
                elif os.path.exists(os.path.join(paths["resources"], n)):
                    media_lines.append(f"![{n}]({rel_prefix}/{n})")
                else:
                    media_lines.append(f"![{n}]({rel_prefix}/{n})<!-- 文件不存在 -->")
            elif ext in VIDEO_EXTS:
                media_lines.append(f"![[{n}]]")
            else:
                media_lines.append(f"![[{n}]]")

        for img in parser.images:
            add_media(img)
        for vid in parser.videos:
            add_media(vid)

        # ── Frontmatter ────────────────────────────────────────────────────────
        location_line = f"location: {parser.locations[0]}" if parser.locations else "location:"
        frontmatter = (
            f"---\n"
            f"date: {date}\n"
            f"tags:\n"
            f"  - journal\n"
            f"  - apple-journal\n"
            f"{location_line}\n"
            f"source:\n"
            f'  - "[[raw/journal/AppleJournalEntries/Entries/{html_fname}]]"\n'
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

        out_path = os.path.join(paths["output"], md_name)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(md_content)

        stats["new"].append(md_name)
        existing_mds.add(md_name)

    return stats


# ── Report ─────────────────────────────────────────────────────────────────────

def print_report(stats):
    print("\nApple Journal 同步完成")
    print(f"  扫描 HTML   : {stats['total']} 篇")
    print(f"  新增 MD     : {len(stats['new'])} 篇")
    for name in stats["new"]:
        print(f"    ✓ {name}")
    print(f"  跳过（已有）: {stats['skipped']} 篇")
    print(f"  HEIC 转换   : {stats['heic_ok']} 张成功", end="")
    if stats["heic_fail"]:
        print(f"，{len(stats['heic_fail'])} 张失败")
        for f in stats["heic_fail"]:
            print(f"    ✗ {f}")
    else:
        print()


# ── Entry point ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Sync Apple Journal HTML exports to Markdown.")
    parser.add_argument(
        "--vault",
        default=os.getcwd(),
        help="Vault root directory (default: current working directory)",
    )
    args = parser.parse_args()

    stats = sync(os.path.abspath(args.vault))
    print_report(stats)

    if stats["new"]:
        print("\n  Reloading Obsidian to index new files...")
        subprocess.run(["obsidian", "reload"], capture_output=True)
        print("  Done.")


if __name__ == "__main__":
    main()
