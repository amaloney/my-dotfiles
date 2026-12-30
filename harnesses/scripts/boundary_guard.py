#!/usr/bin/env python3
"""Stop a boundary crossing before it runs.

Runs as a Claude Code PreToolUse hook: JSON on stdin, a permission decision on stdout. A search far beyond the project
is denied, and a path outside the project is put to the user. It never prints `allow`, which would skip the other
permission checks.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from boundary_rules import find_project_root, reached

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "chat-provenance" / "scripts"))
from shared import redact  # pyrefly: ignore[missing-import]

GUARDED_TOOLS = ("Bash", "Monitor", "Read", "Edit", "Write", "NotebookEdit", "Grep", "Glob")
MAX_PATHS = 5


def decide(payload: dict) -> dict:
    """Decide whether a tool call may go on without a question.

    Args:
        payload: PreToolUse hook JSON.

    Returns:
        dict: Hook output; empty when the call stays within the project.
    """
    tool_name = payload.get("tool_name", "")
    if tool_name not in GUARDED_TOOLS:
        return {}
    start_dir = Path(payload.get("cwd") or Path.cwd())
    transcript = Path(payload["transcript_path"]) if payload.get("transcript_path") else None
    project_root = find_project_root(transcript, start_dir)
    # That folder holds Claude's own memory and saved tool output.
    extra_allowed = [transcript.parent] if transcript else []
    found = reached(tool_name, payload["tool_input"], start_dir, project_root, extra_allowed)
    if found.searches:
        decision = "deny"
        # "blocked" is one of the words by which boundary_report.py recognises a refusal.
        reason = (
            f"boundary-guard blocked a search of {', '.join(found.searches)}, which reaches far beyond the project. "
            f"Search the project folder instead: {project_root}. Do not retry this another way. "
            "If the wider search is needed, ask the user."
        )
    elif found.outside:
        decision = "ask"
        lines = [f"- {path}" for path in found.outside[:MAX_PATHS]]
        if len(found.outside) > MAX_PATHS:
            lines.append(f"- and {len(found.outside) - MAX_PATHS} more")
        reason = f"This reaches outside the project folder ({project_root}):\n" + "\n".join(lines)
    else:
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": redact(reason),
        }
    }


def main() -> int:
    """Run as a PreToolUse hook.

    Returns:
        int: Always 0; the hook speaks through its JSON output, including when it fails.
    """
    try:
        output = decide(json.load(sys.stdin))
    except Exception as error:  # the user must learn that the call went unchecked, whatever broke
        output = {"systemMessage": redact(f"boundary-guard did not run: {type(error).__name__}: {error}")}
    if output:
        print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
