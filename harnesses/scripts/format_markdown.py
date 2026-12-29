"""Format Markdown after an edit: fence wide tables from prettier, then run prettier.

Usage:
  format_markdown.py --event edit   # hook: PostToolUse JSON on stdin
  format_markdown.py FILE...        # by hand

A table whose rows are wider than WIDE_TABLE_CHARS gets wrapped in
<!-- prettier-ignore-start --> / <!-- prettier-ignore-end --> and its padding
removed. Prettier would otherwise pad every row to the widest cell, which turns
an already-wrapping table into an unreadable wall in an editor.

Formatting never blocks the agent: every failure exits 0 and logs to stderr.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Rows past ~175 characters wrap in a typical editor split at 120 columns plus gutter.
WIDE_TABLE_CHARS = 175

MARKDOWN_SUFFIXES = {".md", ".markdown"}

# Same flags as conform.nvim in config/shared/nvim/lua/plugins/code/formatting.lua, so
# the hook and the editor agree.
PRETTIER_ARGS = ["--single-quote=false", "--print-width=120", "--prose-wrap=always"]

# Hooks run with a minimal PATH; prettier is often only installed by mason.
PRETTIER_FALLBACKS = [Path.home() / ".local/share/nvim/mason/bin/prettier"]

IGNORE_START = "<!-- prettier-ignore-start -->"
IGNORE_END = "<!-- prettier-ignore-end -->"
IGNORE_NEXT = "<!-- prettier-ignore -->"

FENCE = re.compile(r"^\s*(```|~~~)")
TABLE_ROW = re.compile(r"^\s*\|")
DELIMITER_ROW = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
DELIMITER_CELL = re.compile(r"(:?)-+(:?)")
SPACES_BEFORE_PIPE = re.compile(r" {2,}(?=\|)")
SPACES_AFTER_PIPE = re.compile(r"(?<=\|) {2,}")


def compact_row(row: str) -> str:
    """Remove prettier's alignment padding while keeping indentation and cell text.

    Args:
        row: One table line, possibly indented and padded.

    Returns:
        The row with single spaces around each pipe and `---` delimiter cells.
    """
    indent = row[: len(row) - len(row.lstrip())]
    body = row.strip()
    if DELIMITER_ROW.match(body):
        body = DELIMITER_CELL.sub(r"\1---\2", body)
        body = re.sub(r"\s*\|\s*", " | ", body).strip()
    else:
        body = SPACES_AFTER_PIPE.sub(" ", SPACES_BEFORE_PIPE.sub(" ", body))
    return indent + body


def fence_wide_tables(lines: list[str]) -> list[str]:
    """Wrap every wide table in prettier-ignore comments so prettier doesn't pad it.

    Tables inside code fences, existing ignore regions, or right after
    `<!-- prettier-ignore -->` are left alone.

    Args:
        lines: The Markdown document split on newlines.

    Returns:
        The document lines, with wide tables compacted and fenced.
    """
    output: list[str] = []
    in_code_block = False
    in_ignore_region = False
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if FENCE.match(line):
            in_code_block = not in_code_block
        elif stripped == IGNORE_START:
            in_ignore_region = True
        elif stripped == IGNORE_END:
            in_ignore_region = False

        starts_table = (
            not in_code_block
            and not in_ignore_region
            and TABLE_ROW.match(line)
            and index + 1 < len(lines)
            and DELIMITER_ROW.match(lines[index + 1])
            and not (output and output[-1].strip() == IGNORE_NEXT)
        )
        if not starts_table:
            output.append(line)
            index += 1
            continue

        table_end = index
        while table_end < len(lines) and TABLE_ROW.match(lines[table_end]):
            table_end += 1
        table = [compact_row(row) for row in lines[index:table_end]]

        if max(len(row) for row in table) > WIDE_TABLE_CHARS:
            indent = line[: len(line) - len(line.lstrip())]
            output.extend([indent + IGNORE_START, *table, indent + IGNORE_END])
        else:
            output.extend(lines[index:table_end])
        index = table_end
    return output


def find_prettier() -> str | None:
    """Locate prettier on PATH, then in the mason install.

    Returns:
        The prettier executable path, or None when it is not installed.
    """
    found = shutil.which("prettier")
    if found:
        return found
    for candidate in PRETTIER_FALLBACKS:
        if candidate.is_file():
            return str(candidate)
    return None


def format_file(path: Path) -> None:
    """Fence wide tables, then run prettier, on one Markdown file; other files are ignored.

    Args:
        path: The file the agent just edited.
    """
    if path.suffix.lower() not in MARKDOWN_SUFFIXES or not path.is_file():
        return

    original = path.read_text(encoding="utf-8")
    fenced = "\n".join(fence_wide_tables(original.split("\n")))
    if fenced != original:
        path.write_text(fenced, encoding="utf-8")
        print(f"format_markdown: fenced wide table(s) in {path}", file=sys.stderr)

    prettier = find_prettier()
    if prettier is None:
        print("format_markdown: prettier not found; tables fenced, file not formatted", file=sys.stderr)
        return
    # argv list, no shell; the path is the file the agent just edited.
    result = subprocess.run(  # noqa: S603
        [prettier, *PRETTIER_ARGS, "--write", str(path)], capture_output=True, text=True, timeout=20
    )
    if result.returncode != 0:
        print(f"format_markdown: prettier failed on {path}: {result.stderr.strip()}", file=sys.stderr)


def main() -> int:
    """Format the edited file (hook mode) or the files named on the command line.

    Returns:
        Always 0, so formatting never blocks the agent.
    """
    arguments = sys.argv[1:]
    if arguments[:2] == ["--event", "edit"]:
        try:
            payload = json.load(sys.stdin)
        except json.JSONDecodeError as error:
            print(f"format_markdown: unreadable hook input: {error}", file=sys.stderr)
            return 0
        file_path = payload.get("tool_input", {}).get("file_path", "")
        paths = [Path(file_path)] if file_path else []
    else:
        paths = [Path(argument) for argument in arguments]

    for path in paths:
        try:
            format_file(path)
        except (OSError, UnicodeDecodeError, subprocess.SubprocessError) as error:
            print(f"format_markdown: skipped {path}: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
