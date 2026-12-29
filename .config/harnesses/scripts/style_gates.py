#!/usr/bin/env python3
"""Style gates for Python files, run as Claude Code hooks or from the CLI.

Tiers:
  edit  PostToolUse, only the file just edited (tens of ms)
        ruff format -> ruff check --fix -> AST rules
  stop  SubagentStop / Stop, every file edited this session (once per handoff)
        ruff format -> ruff check --fix -> AST rules + reuse -> pyrefly check

Usage:
  style_gates.py --event edit      # hook: JSON on stdin; exit 2 sends findings to the agent
  style_gates.py --event stop      # hook: exit 2 keeps the (sub)agent working until clean
  style_gates.py PATH [PATH ...]   # CLI / pre-commit / CI: stop tier, exit 1 on findings
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ast_rules import check_file, load_index  # pyrefly: ignore[missing-import]
from docstring_check import check_file as check_docstrings  # pyrefly: ignore[missing-import]
from docstring_check import describe_issue
from naming_check import py_files  # pyrefly: ignore[missing-import]

MAX_STOP_ROUNDS = 3
TOOL_TIMEOUT_SECONDS = 60
CODE_INDEX = os.environ.get("STYLE_GATES_CODE_INDEX", "code_index.json")
FOOTER = (
    "style-gates: fix the findings above (rename, inline, extend existing code, add types). "
    "Suppress only intentional cases, with a reason: `# style:allow`, `# noqa: CODE`, "
    "`# pyrefly: ignore`."
)


WARNED: set[str] = set()


def warn(message: str) -> None:
    """Print a style-gates notice to stderr, once per distinct message.

    Args:
        message: Text to print after the ``style-gates:`` prefix.
    """
    if message not in WARNED:
        WARNED.add(message)
        print(f"style-gates: {message}", file=sys.stderr)


def find_tool(name: str) -> str | None:
    """Prefer the tool installed next to this interpreter (the conda env), then PATH.

    Args:
        name: Executable name to look up.

    Returns:
        str | None: Path to the tool, or None when it is not found.
    """
    env_tool = Path(sys.executable).parent / name
    return str(env_tool) if env_tool.exists() else shutil.which(name)


def run_tool(name: str, *args: str) -> list[str]:
    """Run a lint tool with fixed arguments and collect its failure output.

    Args:
        name: Tool name, resolved next to this interpreter or on PATH.
        args: Command-line arguments passed to the tool.

    Returns:
        list[str]: One entry per failure; empty when the tool passes or is missing.
    """
    executable = find_tool(name)
    if not executable:
        warn(f"{name} not found, gate skipped")
        return []
    try:
        result = subprocess.run(  # noqa: S603 fixed argv, no shell
            [executable, *args],
            capture_output=True,
            text=True,
            timeout=TOOL_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return [f"{name}: timed out after {TOOL_TIMEOUT_SECONDS}s"]
    if result.returncode == 0:
        return []
    output = (result.stdout + result.stderr).strip()
    return [output or f"{name}: exited {result.returncode} with no output"]


def project_root() -> Path:  # style:allow named for clarity
    """Return the project directory from CLAUDE_PROJECT_DIR, or the current directory.

    Returns:
        Path: Resolved project root.
    """
    return Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")).resolve()


def code_index() -> list[tuple[str, str]] | None:
    """Load the reuse index from the project root, or from its .harness folder.

    Returns:
        list[tuple[str, str]] | None: Index entries, or None when no index file exists.
    """
    index_path = project_root() / CODE_INDEX
    if index_path.is_file():
        return load_index(index_path)
    harness_index = project_root() / ".harness" / CODE_INDEX
    if harness_index.is_file():
        return load_index(harness_index)
    warn(f"code index not found at {index_path}, reuse check skipped")
    return None


def run_gates(files: list[Path], tier: str) -> list[str]:
    """Run every gate for the tier and group the findings by gate.

    Args:
        files: Python files to check.
        tier: ``edit`` for the fast gates, ``stop`` for all gates including pyrefly.

    Returns:
        list[str]: Findings under ``== gate ==`` headers; empty when every gate passes.
    """
    names = [str(file) for file in files]

    def ruff_gate() -> list[str]:
        """Format the files with ruff, then lint them with auto-fix.

        Returns:
            list[str]: Lint findings that remain after auto-fix.
        """
        run_tool("ruff", "format", "--quiet", *names)
        return run_tool(
            "ruff",
            "check",
            "--fix",
            "--quiet",
            "--output-format",
            "concise",
            "--extend-select",
            "TID252",
            "--config",
            "lint.flake8-tidy-imports.ban-relative-imports = 'all'",
            *names,
        )

    def style_gate() -> list[str]:
        """Run the AST rules on each file, using the reuse index in the stop tier.

        Returns:
            list[str]: One string per finding.
        """
        index = code_index() if tier == "stop" else None
        return [str(finding) for file in files for finding in check_file(file, index)]

    def docstring_gate() -> list[str]:
        """Run the docstring checks, warning on namespace issues and reporting the rest.

        Returns:
            list[str]: One description per docstring issue other than a namespace warning.
        """
        issues = []
        for file in files:
            for issue in check_docstrings(str(file)):
                if issue["issue"] == "namespace":
                    warn(describe_issue(str(file), issue))
                else:
                    issues.append(describe_issue(str(file), issue))
        return issues

    gates: list[tuple[str, Callable[[], list[str]]]] = [
        ("ruff", ruff_gate),
        ("style", style_gate),
        ("docstring", docstring_gate),
    ]
    if tier == "stop":
        gates.append(("pyrefly", lambda: run_tool("pyrefly", "check", *names)))

    report: list[str] = []
    for gate_name, gate in gates:
        problems = gate()
        if problems:
            report += [f"== {gate_name} ==", *problems]
    return report


def state_path(session_id: str) -> Path:  # style:allow named for clarity
    """Return the temp-file path that holds one session's gate state.

    Args:
        session_id: Hook session identifier; an empty value maps to ``default``.

    Returns:
        Path: Location of the session's state file.
    """
    return Path(tempfile.gettempdir()) / f"style-gates-{session_id or 'default'}.json"


def load_state(session_id: str) -> dict:
    """Load a session's gate state, or start a fresh one.

    Args:
        session_id: Hook session identifier.

    Returns:
        dict: Saved state, or ``{"files": [], "stop_rounds": 0}`` when the file is missing or unreadable.
    """
    try:
        return json.loads(state_path(session_id).read_text())
    except (OSError, ValueError):
        return {"files": [], "stop_rounds": 0}


def save_state(session_id: str, state: dict) -> None:
    """Write a session's gate state to its state file as JSON.

    Args:
        session_id: Hook session identifier.
        state: State dict to persist.
    """
    state_path(session_id).write_text(json.dumps(state))


def on_edit(payload: dict, state: dict) -> int:
    """Run the edit-tier gates on the file a tool just edited.

    Args:
        payload: Hook JSON; the edited path is read from ``tool_input.file_path``.
        state: Session state; the edited file is appended to ``files``.

    Returns:
        int: 0 when clean or the file is not Python, 2 when findings were sent to the agent.
    """
    file_path = payload.get("tool_input", {}).get("file_path", "")
    files = [file for file in py_files([file_path]) if file.is_file()] if file_path else []
    if not files:
        return 0
    edited = str(files[0].resolve())
    if edited not in state["files"]:
        state["files"].append(edited)
    report = run_gates(files, "edit")
    if report:
        print("\n".join([*report, FOOTER]), file=sys.stderr)
        return 2
    return 0


def on_stop(state: dict) -> int:
    """Run the stop-tier gates on every file edited this session.

    Args:
        state: Session state; ``files`` and ``stop_rounds`` are updated in place.

    Returns:
        int: 0 when clean or the round limit is reached, 2 to keep the agent working.
    """
    files = [Path(file) for file in state["files"] if Path(file).is_file()]
    if not files:
        return 0
    report = run_gates(files, "stop")
    if not report:
        state.update(files=[], stop_rounds=0)
        return 0
    state["stop_rounds"] += 1
    if state["stop_rounds"] > MAX_STOP_ROUNDS:
        state["stop_rounds"] = 0
        print(
            json.dumps(
                {
                    "systemMessage": (
                        f"style-gates: still failing after {MAX_STOP_ROUNDS} rounds; letting the agent stop. "
                        f"Run style_gates.py on: {', '.join(map(str, files))}"
                    ),
                },
            ),
        )
        return 0
    print("\n".join([*report, FOOTER]), file=sys.stderr)
    return 2


def main() -> int:
    """Run as a Claude Code hook, or as a CLI over the given paths.

    Returns:
        int: Process exit status; 1 when the CLI finds problems, 0 otherwise.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", choices=["edit", "stop"], help="run as a Claude Code hook")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()

    if args.event is None:
        files = [file for file in py_files(args.paths) if file.is_file()]
        report = run_gates(files, "stop") if files else []
        if report:
            print("\n".join([*report, FOOTER]), file=sys.stderr)
        return 1 if report else 0

    payload = json.load(sys.stdin)
    session_id = payload.get("session_id", "")
    state = load_state(session_id)
    status = on_edit(payload, state) if args.event == "edit" else on_stop(state)
    save_state(session_id, state)
    return status


if __name__ == "__main__":
    sys.exit(main())
