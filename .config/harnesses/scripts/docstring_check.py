#!/usr/bin/env python3
"""PostToolUse hook to check Python docstrings against vim-doge-helper standards.

Triggers on Edit events for .py files. Detects functions/methods that:
1. Have no docstring
2. Have a one-liner docstring (missing Args/Returns/Raises sections)

Usage in settings.json:
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit",
        "hooks": [
          {
            "type": "command",
            "command": "python ~/.config/harnesses/scripts/docstring_check.py"
          }
        ]
      }
    ]
  }
}
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

from docblocks import module_identity  # pyrefly: ignore[missing-import]

DOGE_HELPER = Path.home() / ".cargo" / "bin" / "vim-doge-helper"

# Skip docstring checks for infrastructure/harness code (both symlinks and targets)
EXCLUDED_PATHS = (
    str(Path.home() / ".config" / "harnesses"),
    str(Path.home() / ".claude" / "skills"),
)


def is_test_file(filepath: str) -> bool:
    """Check if file is a test file (test_*.py, *_test.py, or conftest.py).

    Args:
        filepath (str): Path to the Python file.

    Returns:
        bool: True when the file name marks a test file or conftest.
    """
    name = Path(filepath).name
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def has_pytest_fixture_decorator(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Check if function has @pytest.fixture decorator.

    Args:
        node (ast.FunctionDef | ast.AsyncFunctionDef): The function definition to inspect.

    Returns:
        bool: True when a decorator is `fixture`, `pytest.fixture`, or a call to either.
    """
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Attribute) and decorator.attr == "fixture":
            return True
        if isinstance(decorator, ast.Name) and decorator.id == "fixture":
            return True
        if isinstance(decorator, ast.Call):
            func = decorator.func
            if isinstance(func, ast.Attribute) and func.attr == "fixture":
                return True
            if isinstance(func, ast.Name) and func.id == "fixture":
                return True
    return False


def get_edited_file() -> str | None:
    """Get the file path from CLAUDE_FILE_PATH or CLAUDE_TOOL_INPUT env var.

    Returns:
        str | None: File path if available, None otherwise.
    """
    # Try CLAUDE_FILE_PATH first (set directly by Claude for file operations)
    file_path = os.environ.get("CLAUDE_FILE_PATH", "")
    if file_path:
        return file_path
    # Fall back to parsing CLAUDE_TOOL_INPUT JSON
    tool_input = os.environ.get("CLAUDE_TOOL_INPUT", "")
    if not tool_input:
        return None
    try:
        data = json.loads(tool_input)
        return data.get("file_path")
    except json.JSONDecodeError:
        return None


def is_google_style_docstring(docstring: str | None) -> bool:
    """Check if docstring follows Google style with Args/Returns/Raises sections.

    Args:
        docstring (str | None): The docstring text, or None when absent.

    Returns:
        bool: False for a missing or one-line docstring, True when it has Google-style sections.
    """
    if not docstring:
        return False
    # One-liners are not Google style
    lines = docstring.strip().split("\n")
    if len(lines) <= 1:
        return False
    # Must have at least one of Args:, Returns:, Raises:, or Yields:
    sections = ("Args:", "Returns:", "Raises:", "Yields:", "Attributes:", "Example:", "Examples:")
    return any(section in docstring for section in sections)


def has_parameters_or_meaningful_return(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Check if function has parameters (besides self/cls) or a non-None return annotation.

    Args:
        node (ast.FunctionDef | ast.AsyncFunctionDef): Function AST node to check.

    Returns:
        bool: True if the function needs Args/Returns sections in its docstring.
    """
    params = node.args
    # Check for non-self/cls parameters
    all_args = params.args + params.posonlyargs + params.kwonlyargs
    real_params = [arg for arg in all_args if arg.arg not in ("self", "cls")]
    if real_params or params.vararg or params.kwarg:
        return True
    # Check for return annotation (but not -> None)
    if node.returns is None:
        return False
    # Skip if return type is None (ast.Constant with value None)
    return not (isinstance(node.returns, ast.Constant) and node.returns.value is None)


def check_definition(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, in_test_file: bool = False
) -> dict | None:
    """Classify one definition's docstring problem, if any.

    Args:
        node: Function, method or class definition, at any nesting depth.
        in_test_file: Whether test functions and fixtures get the presence-only check.

    Returns:
        dict | None: Issue with `line`, `name`, `kind`, `issue` (and `current` when incomplete), or None.
    """
    # Dunders other than __init__ are documented by the data model; private names are not.
    if node.name != "__init__" and node.name.startswith("__") and node.name.endswith("__"):
        return None

    docstring = ast.get_docstring(node)
    kind = "class" if isinstance(node, ast.ClassDef) else "function"
    if docstring is None:
        return {"line": node.lineno, "name": node.name, "kind": kind, "issue": "missing"}

    # Classes and test functions/fixtures only need a docstring to exist.
    if isinstance(node, ast.ClassDef) or (
        in_test_file and (node.name.startswith("test_") or has_pytest_fixture_decorator(node))
    ):
        return None

    if has_parameters_or_meaningful_return(node) and not is_google_style_docstring(docstring):
        return {
            "line": node.lineno,
            "name": node.name,
            "kind": kind,
            "issue": "incomplete",
            "current": docstring.split("\n")[0][:50],
        }

    return None


def namespace_package(path: Path) -> str | None:
    """The file's directory, when it is a namespace package nested in a regular one.

    A top-level namespace package looks the same as a loose folder of scripts, so only
    directories inside a regular package (parent has `__init__.py`) are reported.

    Args:
        path: Python file being checked.

    Returns:
        str | None: Name of the namespace package directory, or None.
    """
    directory = path.resolve().parent
    if (directory / "__init__.py").exists() or not (directory.parent / "__init__.py").exists():
        return None
    return directory.name


def describe_issue(filepath: str, issue: dict) -> str:
    """One finding line, shared by this hook and style_gates.py.

    Args:
        filepath: File the issue was found in.
        issue: Issue dict from `check_file`.

    Returns:
        str: `path:line: kind `name` ...` finding text.
    """
    where = f"{filepath}:{issue['line']}: {issue['kind']} `{issue['name']}`"
    if issue["issue"] == "missing":
        return f"{where} has no docstring"
    if issue["issue"] == "namespace":
        return f"{where} is a namespace package (no __init__.py), so it has no package docstring"
    return f'{where} needs Args/Returns (has: "{issue["current"]}...")'


def generate_scaffold(filepath: str, line: int) -> list[str] | None:
    """Run vim-doge-helper to generate a docstring scaffold.

    Args:
        filepath (str): Path to the Python file.
        line (int): Line of the definition to document.

    Returns:
        list[str] | None: The scaffold's docblock lines, or None when the helper is missing, fails, or times out.
    """
    if not DOGE_HELPER.exists():
        return None
    try:
        result = subprocess.run(  # noqa: S603 fixed argv, no shell
            [
                str(DOGE_HELPER),
                "--filepath",
                filepath,
                "--parser",
                "python",
                "--doc-name",
                "google",
                "--line",
                str(line),
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            data = json.loads(result.stdout)
            return data.get("docblock", [])
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        pass
    return None


def check_file(filepath: str) -> list[dict]:
    """Check all functions in a Python file for docstring issues.

    Args:
        filepath (str): Path to the Python file to check.

    Returns:
        list[dict]: List of issue dictionaries with line, name, and issue keys.
    """
    # Skip infrastructure code
    resolved = str(Path(filepath).resolve())
    if any(resolved.startswith(excluded) for excluded in EXCLUDED_PATHS):
        return []

    issues = []
    try:
        source = Path(filepath).read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return []

    path = Path(filepath)
    if ast.get_docstring(tree) is None:
        kind, name = module_identity(path)
        issues.append({"line": 1, "name": name, "kind": kind, "issue": "missing"})
    if namespace := namespace_package(path):
        issues.append({"line": 1, "name": namespace, "kind": "package", "issue": "namespace"})

    in_test = is_test_file(filepath)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            issue = check_definition(node, in_test_file=in_test)
            if issue:
                issues.append(issue)

    return issues


def main() -> int:
    """Check the file named by the hook event and print up to five docstring findings.

    Returns:
        int: 1 when a fixable docstring issue was found, otherwise 0.
    """
    filepath = get_edited_file()
    if not filepath or not filepath.endswith(".py"):
        return 0

    issues = check_file(filepath)
    if not issues:
        return 0

    # Output findings
    print("== docstring ==", file=sys.stderr)  # noqa: T201 CLI output
    for issue in issues[:5]:  # Limit to 5 to avoid noise
        finding = describe_issue(filepath, issue)

        # Try to generate scaffold hint
        scaffold = generate_scaffold(filepath, issue["line"])
        if scaffold:
            finding += " [scaffold available via vim-doge-helper]"

        print(finding, file=sys.stderr)  # noqa: T201 CLI output

    print(  # noqa: T201 CLI output
        "docstring-check: add Google-style docstrings with Args/Returns/Raises sections. "
        "Use `vim-doge-helper --filepath FILE --parser python --doc-name google --line N` "
        "to generate scaffolds.",
        file=sys.stderr,
    )

    # No docstring can fix a namespace package, so it alone must not block.
    return int(any(issue["issue"] != "namespace" for issue in issues))


if __name__ == "__main__":
    sys.exit(main())
