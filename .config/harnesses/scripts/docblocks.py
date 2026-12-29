#!/usr/bin/env python3
"""Insert docstring skeletons from vim-doge-helper into functions that have none.

The helper (https://github.com/kkoomen/vim-doge/tree/master/helper) prints JSON:
    {"docblock": ["...", "..."], "line": N}
It never edits the file; this module does the insertion. Placeholders are left
for the agent to fill, and the todo rule in ast_rules.py fails until they're gone.
"""

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

DOGE_DOC_NAME = os.environ.get("STYLE_GATES_DOGE_DOC", "google")
DOGE_TIMEOUT_SECONDS = 10
PLACEHOLDER = "[TODO:"
CODING_COOKIE = re.compile(r"^[ \t\f]*#.*?coding[:=]")


def find_helper() -> str | None:
    """Locate vim-doge-helper in PATH or common install locations.

    Returns:
        str | None: Path to the helper, or None when it is not installed.
    """
    if helper := shutil.which("vim-doge-helper"):
        return helper
    candidates = [Path.home() / ".cargo/bin/vim-doge-helper", Path("/usr/local/bin/vim-doge-helper")]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def needs_docblock(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef]:
    """Defs without a docstring at any depth, nested ones included; `__init__` counts, other dunders don't.

    Args:
        tree: Parsed module to scan.

    Returns:
        list[ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef]: Nodes that need a docstring, in source order.
    """
    candidates = []

    def visit(body: list[ast.stmt]) -> None:
        """Collect undocumented defs in a statement list, recursing into each def's body.

        Args:
            body: Statements to scan.
        """
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                is_exempt_dunder = node.name != "__init__" and node.name.startswith("__") and node.name.endswith("__")
                same_line_body = node.body[0].lineno == node.lineno
                if not (is_exempt_dunder or same_line_body or ast.get_docstring(node) is not None):
                    candidates.append(node)
                visit(node.body)

    visit(tree.body)
    return candidates


def module_identity(path: Path) -> tuple[str, str]:
    """An `__init__.py` documents its package, so it is named after the directory.

    Args:
        path: Python file.

    Returns:
        tuple[str, str]: Kind (`package` or `module`) and its name.
    """
    if path.name == "__init__.py":
        return "package", path.resolve().parent.name
    return "module", path.stem


def module_docblock(path: Path, lines: list[str]) -> tuple[int, list[str]]:
    """A module skeleton has no vim-doge equivalent, so it is built here, below any shebang or coding line.

    Args:
        path: File the skeleton is for; names the module or package.
        lines: The file's lines, with line endings.

    Returns:
        tuple[int, list[str]]: Insertion index into `lines` and the skeleton's lines.
    """
    kind, name = module_identity(path)
    index = 0
    while index < min(len(lines), 2) and (lines[index].startswith("#!") or CODING_COOKIE.match(lines[index])):
        index += 1
    block = f'"""{kind.capitalize()} `{name}`.\n\n{PLACEHOLDER} what this {kind} is for and why it exists]\n"""\n'
    return index, block.splitlines(keepends=True)


def request_docblock(helper: str, path: Path, line: int) -> list[str] | None:
    """Ask vim-doge-helper for the docstring skeleton of the def at a line.

    Args:
        helper: Path to the vim-doge-helper executable.
        path: Python file that contains the def.
        line: Line number of the def.

    Returns:
        list[str] | None: Skeleton lines, or None when the helper fails or returns nothing.
    """
    command = [helper, "--filepath", str(path), "--parser", "python", "--doc-name", DOGE_DOC_NAME, "--line", str(line)]
    try:
        result = subprocess.run(  # noqa: S603 fixed argv, no shell
            command, capture_output=True, text=True, timeout=DOGE_TIMEOUT_SECONDS
        )
        docblock = json.loads(result.stdout).get("docblock") if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        return None
    return docblock if isinstance(docblock, list) and docblock else None


def below_signature(lines: list[str], node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
    """Index of the line right after the signature, above any leading comments or blank lines.

    Args:
        lines: The file's lines, with line endings.
        node: Def or class node whose docstring is being inserted.

    Returns:
        int: Line index at which the docstring goes.
    """
    index = node.body[0].lineno - 1
    while index > node.lineno and (not lines[index - 1].strip() or lines[index - 1].lstrip().startswith("#")):
        index -= 1
    return index


def fill_docblocks(path: Path, helper: str) -> int:
    """Insert docstring skeletons into a file in place.

    Args:
        path: Python file to edit.
        helper: Path to the vim-doge-helper executable.

    Returns:
        int: Number of skeletons inserted; 0 when the file cannot be read or parsed.
    """
    try:
        source = path.read_text()
        tree = ast.parse(source, filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return 0
    lines = source.splitlines(keepends=True)
    insertions: list[tuple[int, list[str]]] = []
    if ast.get_docstring(tree) is None:
        insertions.append(module_docblock(path, lines))
    for node in needs_docblock(tree):
        docblock = request_docblock(helper, path, node.lineno)
        if not docblock:
            continue
        first_statement = node.body[0]
        indent = lines[first_statement.lineno - 1][: first_statement.col_offset]
        block = textwrap.indent(textwrap.dedent("\n".join(docblock)), indent).rstrip() + "\n"
        insertions.append((below_signature(lines, node), block.splitlines(keepends=True)))

    for index, block_lines in sorted(insertions, reverse=True):
        lines[index:index] = block_lines
    if insertions:
        path.write_text("".join(lines))
    return len(insertions)


def main() -> int:
    """CLI entry point: docblocks.py <file.py> [file2.py ...]

    Returns:
        int: 0 on completion; 1 when the helper is missing or no files are given.
    """
    helper = find_helper()
    if not helper:
        print("vim-doge-helper not found", file=sys.stderr)
        return 1
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <file.py> [file2.py ...]", file=sys.stderr)
        return 1
    total = 0
    for arg in sys.argv[1:]:
        path = Path(arg)
        if path.suffix == ".py" and path.is_file():
            count = fill_docblocks(path, helper)
            if count:
                print(f"{path}: inserted {count} docstring(s)")
                total += count
    return 0 if total >= 0 else 1


if __name__ == "__main__":
    sys.exit(main())
