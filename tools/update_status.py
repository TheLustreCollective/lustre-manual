#!/usr/bin/env python3
"""Update content status indicators based on upstream manual changes.

Workflow:
  1. Update the manual/ submodule to pull upstream changes
  2. Run convert_docbook.py to regenerate content
  3. Run this script to mark changed pages with new/updated status

This script compares content/ against a baseline commit (roughly 6 months
ago, no earlier than 2026-03-01) to determine which pages were added or
modified, then updates their TOML frontmatter with appropriate status
indicators and section-level change markers.

Comparisons ignore formatting-only differences (indentation, blank lines,
shortcode vs. component syntax, status frontmatter), so regenerating content
with a new converter or Zola syntax does not mark every page as updated.

Usage:
  # After converting, mark all changed content pages:
  python tools/update_status.py

  # Compare against a specific ref (tag, SHA, branch):
  python tools/update_status.py --since v2.13.0

  # Clear all status indicators (e.g. after a release):
  python tools/update_status.py --clear

  # Dry-run to preview changes:
  python tools/update_status.py --dry-run
"""

import argparse
import difflib
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

CONTENT_DIR = Path(__file__).resolve().parent.parent / "content"
REPO_ROOT = Path(__file__).resolve().parent.parent

# Floor date: never compare earlier than this
FLOOR_DATE = date(2026, 3, 1)

# Matches a heading with an explicit anchor: ## Title {#anchor-id}
HEADING_RE = re.compile(r"^(#{2,6})\s+.+?\{#([^}]+)\}\s*$")


def git(*args):
    """Run a git command and return stdout."""
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT)] + list(args),
        capture_output=True, text=True, check=True,
    )
    return result.stdout


def find_baseline_commit():
    """Find the closest commit to 6 months ago, but not before FLOOR_DATE.

    Returns a commit SHA to use as the comparison baseline.
    """
    six_months_ago = date.today() - timedelta(days=182)
    baseline_date = max(six_months_ago, FLOOR_DATE)

    # Find the closest commit on or after baseline_date
    # Note: rev-list applies -n before --reverse, so take the first line
    # of the reversed list rather than using -1.
    try:
        commits = git(
            "rev-list", f"--after={baseline_date.isoformat()}",
            "--reverse", "HEAD", "--", "content/",
        ).split()
        sha = commits[0] if commits else ""
    except subprocess.CalledProcessError:
        sha = ""

    if sha:
        # We want the commit just before this one as our baseline
        try:
            parent = git("rev-parse", f"{sha}~1").strip()
            return parent
        except subprocess.CalledProcessError:
            return sha

    # Fallback: find the latest commit before baseline_date
    try:
        sha = git(
            "rev-list", "-1", f"--before={baseline_date.isoformat()}",
            "HEAD", "--", "content/",
        ).strip()
    except subprocess.CalledProcessError:
        sha = ""

    if sha:
        return sha

    # Last resort: use the very first commit
    try:
        return git("rev-list", "--max-parents=0", "HEAD").strip().splitlines()[0]
    except (subprocess.CalledProcessError, IndexError):
        print("ERROR: could not determine baseline commit", file=sys.stderr)
        sys.exit(1)


# Old shortcode and new component syntax for the same thing, anywhere in text.
FIGURE_RE = re.compile(r"\{\{\s*<?figure\b(.*?)/?>?\s*\}\}", re.S)
COMPONENT_OPEN_RE = re.compile(
    r"\{%\s*(?:(\w+)\((.*?)\)|<(\w+)\b(.*?)>)\s*%\}", re.S)
COMPONENT_CLOSE_RE = re.compile(r"\{%\s*(?:end|</\w+>)\s*%\}")
KWARG_RE = re.compile(r'(\w+)="([^"]*)"', re.S)


def _kwargs(s):
    return {k: " ".join(v.split()) for k, v in KWARG_RE.findall(s or "")}


def _keep_newlines(m, token):
    """Replace a match with token, preserving its line count."""
    return token + "\n" * m.group(0).count("\n")


def _norm_figure(m):
    kw = _kwargs(m.group(1))
    return _keep_newlines(m, f"<figure {kw.get('src', '')} {kw.get('caption', '')}>")


def _norm_open(m):
    name = m.group(1) or m.group(3)
    kw = _kwargs(m.group(2) if m.group(1) else m.group(4))
    args = "".join(f" {k}={v}" for k, v in sorted(kw.items()))
    return _keep_newlines(m, f"<{name}{args}>")


def normalize_text(text):
    """Map shortcode/component syntax to one canonical form, keeping lines."""
    text = FIGURE_RE.sub(_norm_figure, text)
    text = COMPONENT_CLOSE_RE.sub(lambda m: _keep_newlines(m, "</component>"), text)
    return COMPONENT_OPEN_RE.sub(_norm_open, text)


def normalized_lines(text):
    """Return [(normalized_line, lineno)] for a content file.

    Frontmatter is reduced to its title, since status fields are managed
    by this script and other keys are not visible content.
    """
    out = []
    in_fm = False
    for lineno, line in enumerate(normalize_text(text).splitlines(), 1):
        if line.strip() == "+++" and (lineno == 1 or in_fm):
            in_fm = not in_fm
            continue
        if in_fm:
            if line.strip().startswith("title"):
                out.append((line.strip(), lineno))
            continue
        norm = line.strip()
        if norm:
            out.append((norm, lineno))
    return out


def git_show(ref, path):
    """Return file contents at ref, or None if it does not exist there."""
    try:
        return git("show", f"{ref}:{path}")
    except subprocess.CalledProcessError:
        return None


def content_differs(old_text, new_text):
    old = [n for n, _ in normalized_lines(old_text)]
    new = [n for n, _ in normalized_lines(new_text)]
    return old != new


def get_changed_files(since):
    """Return dict of {filepath: (status, old_path)} for changed .md files.

    Status is 'A' for added, 'M' for modified, 'D' for deleted. Modified
    (or renamed) files whose content differs only in formatting are omitted.
    """
    diff_output = git("diff", "--name-status", since, "--", "content/")

    changes = {}
    for line in diff_output.strip().splitlines():
        if not line:
            continue
        parts = line.split("\t")
        status = parts[0][0]  # First char handles R100 etc.
        old_path, filepath = parts[1], parts[-1]
        if status == "R":
            status = "M"
        # contents.md is generated from all chapters; badging it is noise.
        if (not filepath.endswith(".md") or filepath.endswith("_index.md")
                or filepath == "content/contents.md"):
            continue
        if status == "M":
            old_text = git_show(since, old_path) or ""
            new_text = (REPO_ROOT / filepath).read_text()
            if not content_differs(old_text, new_text):
                continue
        changes[filepath] = (status, old_path)
    return changes


def get_commit_date(filepath, since):
    """Date of the most recent real (non-formatting) change to this file.

    Uncommitted changes count as today.
    """
    head_text = git_show("HEAD", filepath)
    work_text = (REPO_ROOT / filepath).read_text()
    if head_text is None or content_differs(head_text, work_text):
        return date.today()
    try:
        log = git("log", "--follow", "--format=%H %cs", f"{since}..HEAD",
                  "--", filepath)
    except subprocess.CalledProcessError:
        return date.today()
    for entry in log.splitlines():
        sha, day = entry.split()
        after = git_show(sha, filepath)
        before = git_show(f"{sha}~1", filepath)
        if after is None or before is None or content_differs(before, after):
            return date.fromisoformat(day)
    return date.today()


def get_changed_sections(filepath, old_path, since):
    """Find section IDs whose content changed since the baseline.

    Diffs the normalized old and new text (ignoring formatting-only changes)
    and maps changed lines back to their nearest parent heading with an
    explicit {#id} anchor.
    """
    full_path = REPO_ROOT / filepath
    if not full_path.exists():
        return []
    text = full_path.read_text()
    old = [n for n, _ in normalized_lines(git_show(since, old_path) or "")]
    new = normalized_lines(text)

    line_to_section = {}
    current_section = None
    for i, line in enumerate(text.splitlines(), 1):
        m = HEADING_RE.match(line)
        if m:
            current_section = m.group(2)
        if current_section:
            line_to_section[i] = current_section

    affected = set()
    matcher = difflib.SequenceMatcher(None, old, [n for n, _ in new],
                                      autojunk=False)
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if j1 == j2:
            # Pure deletion: attribute it to the line before the gap.
            linenos = [new[j1 - 1][1]] if j1 > 0 else []
        else:
            linenos = [lineno for _, lineno in new[j1:j2]]
        for lineno in linenos:
            if lineno in line_to_section:
                affected.add(line_to_section[lineno])

    return sorted(affected)


def parse_frontmatter(text):
    """Parse a file into (frontmatter_str, body_str).

    Frontmatter is delimited by +++ lines.
    """
    if not text.startswith("+++"):
        return None, text
    end = text.index("+++", 3)
    fm = text[3:end].strip()
    body = text[end + 3:]
    return fm, body


def update_frontmatter(fm_str, status, changed_date, section_ids):
    """Update TOML frontmatter string with status fields."""
    lines = fm_str.splitlines()
    new_lines = []
    has_extra = "[extra]" in fm_str

    # Remove existing status-related fields
    skip_keys = {"date", "updated", "status", "updated_sections", "new_sections"}

    for line in lines:
        stripped = line.strip()

        if stripped == "[extra]":
            new_lines.append(line)
            continue

        # Check if this line sets a key we want to manage
        key_match = re.match(r"^(\w+)\s*=", stripped)
        if key_match and key_match.group(1) in skip_keys:
            continue

        new_lines.append(line)

    # Build the status fields
    date_str = changed_date.isoformat()

    # Insert date/updated at the top level (after title/weight)
    insert_idx = 0
    for i, line in enumerate(new_lines):
        stripped = line.strip()
        if stripped.startswith("title") or stripped.startswith("weight"):
            insert_idx = i + 1
        if stripped == "[extra]":
            break

    if status == "new":
        date_fields = [f"date = {date_str}"]
    else:
        date_fields = [f"updated = {date_str}"]

    for field in reversed(date_fields):
        new_lines.insert(insert_idx, field)

    # Insert [extra] section fields
    if not has_extra:
        new_lines.append("")
        new_lines.append("[extra]")

    # Find the [extra] line and insert after it
    extra_idx = None
    for i, line in enumerate(new_lines):
        if line.strip() == "[extra]":
            extra_idx = i
            break

    extra_fields = [f'status = "{status}"']
    section_key = "new_sections" if status == "new" else "updated_sections"
    if section_ids:
        ids_str = ", ".join(f'"{sid}"' for sid in section_ids)
        extra_fields.append(f"{section_key} = [{ids_str}]")

    for j, field in enumerate(extra_fields):
        new_lines.insert(extra_idx + 1 + j, field)

    return "\n".join(new_lines)


def clear_status(fm_str):
    """Remove all status-related fields from frontmatter."""
    lines = fm_str.splitlines()
    new_lines = []
    skip_keys = {"date", "updated", "status", "updated_sections", "new_sections"}

    for line in lines:
        stripped = line.strip()
        key_match = re.match(r"^(\w+)\s*=", stripped)
        if key_match and key_match.group(1) in skip_keys:
            continue
        new_lines.append(line)

    # Check if [extra] section is now empty and remove it
    result = []
    i = 0
    while i < len(new_lines):
        if new_lines[i].strip() == "[extra]":
            # Check if the next non-blank lines have any content
            j = i + 1
            while j < len(new_lines) and not new_lines[j].strip():
                j += 1
            if j >= len(new_lines):
                # [extra] was at the end with nothing after it — skip it
                # Also skip preceding blank line
                if result and not result[-1].strip():
                    result.pop()
                break
            else:
                result.append(new_lines[i])
        else:
            result.append(new_lines[i])
        i += 1

    return "\n".join(result)


def process_file(filepath, status, old_path, since, dry_run=False):
    """Process a single content file."""
    full_path = REPO_ROOT / filepath
    text = full_path.read_text()
    fm_str, body = parse_frontmatter(text)

    if fm_str is None:
        print(f"  SKIP {filepath}: no frontmatter")
        return

    content_status = "new" if status == "A" else "updated"
    changed_date = get_commit_date(filepath, since)
    section_ids = []
    if content_status == "updated":
        section_ids = get_changed_sections(filepath, old_path, since)

    new_fm = update_frontmatter(fm_str, content_status, changed_date, section_ids)

    label = content_status.upper()
    sections_info = f" sections={section_ids}" if section_ids else ""
    print(f"  {label} {filepath} ({changed_date}){sections_info}")

    if not dry_run:
        full_path.write_text(f"+++\n{new_fm}\n+++{body}")


def clear_all(dry_run=False):
    """Remove status indicators from all content files."""
    count = 0
    for md_file in CONTENT_DIR.rglob("*.md"):
        if md_file.name == "_index.md":
            continue
        text = md_file.read_text()
        fm_str, body = parse_frontmatter(text)
        if fm_str is None:
            continue
        if "status" not in fm_str:
            continue

        new_fm = clear_status(fm_str)
        rel = md_file.relative_to(REPO_ROOT)
        print(f"  CLEAR {rel}")
        count += 1

        if not dry_run:
            md_file.write_text(f"+++\n{new_fm}\n+++{body}")

    print(f"\nCleared {count} file(s)")


def main():
    parser = argparse.ArgumentParser(
        description="Update content status indicators from upstream manual changes."
    )
    parser.add_argument(
        "--since",
        help="Git ref to compare against (commit, tag, branch). "
             "Default: closest commit to 6 months ago, no earlier than "
             f"{FLOOR_DATE.isoformat()}.",
    )
    parser.add_argument(
        "--clear", action="store_true",
        help="Remove all status indicators from content files.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would change without modifying files.",
    )
    args = parser.parse_args()

    if args.clear:
        print("Clearing all status indicators...")
        clear_all(dry_run=args.dry_run)
        return

    since = args.since
    if not since:
        since = find_baseline_commit()
        print(f"Baseline commit: {since[:12]}")

    changes = get_changed_files(since)
    if not changes:
        print("No content changes detected.")
        return

    print(f"Found {len(changes)} changed content file(s):\n")
    for filepath, (status, old_path) in sorted(changes.items()):
        if status == "D":
            print(f"  DELETED {filepath} (skipped)")
            continue
        process_file(filepath, status, old_path, since, dry_run=args.dry_run)

    if args.dry_run:
        print("\n(dry-run: no files were modified)")


if __name__ == "__main__":
    main()
