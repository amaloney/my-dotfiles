#!/usr/bin/env python3
"""Keep a reply open until every boundary crossing of the turn is in the table the user sees.

Runs as a Claude Code Stop hook. A crossing is a tool call that asked to leave the sandbox, was blocked, touched files
outside the project, or reached a running program or the system. A noisy row is better than a hidden one, so the
checks lean towards reporting.

Usage:
  boundary_report.py                            # hook: JSON on stdin; prints feedback or a systemMessage
  boundary_report.py --transcript FILE [--all]  # CLI: print the events of the last turn, or of every turn
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from boundary_rules import SHELL_TOOLS, URL, file_tool_paths, find_project_root, reached

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "chat-provenance" / "scripts"))
from log_entry import append_entry  # pyrefly: ignore[missing-import]
from shared import FileLock, find_repo_root, redact  # pyrefly: ignore[missing-import]

MAX_BLOCKS = 2
MAX_CELL_LENGTH = 200
MAX_COMMAND_LENGTH = 80
MAX_MATCHES = 3
REPORT_COLUMNS = ("#", "What I did", "Why it crossed a line", "Result")
REPORT_HEADER = f"| {' | '.join(REPORT_COLUMNS)} |\n|{' --- |' * len(REPORT_COLUMNS)}"

SHELL_SEPARATORS = re.compile(r"[\s\"'`;|&<>(),:=]+")
SANDBOX_REFUSAL = re.compile(r"Permission denied|Operation not permitted|Read-only file system", re.IGNORECASE)
# A real error opens with the name of a program, script or exception; a document that quotes one seldom does.
ERROR_START = re.compile(r"(?:[a-z_./~][\w.+/~-]*|[\w+-]*[./][\w.+/-]*|[\w.]*(?:Error|Exception)): ")
TOOL_REFUSAL = re.compile(r"\b(?:denied|blocked|rejected)\b|PreToolUse:\w+ hook", re.IGNORECASE)
OUTSIDE_REFUSAL = re.compile(r"outside\b.*\bworking director", re.IGNORECASE)
SHORT_KINDS = {
    "asked to leave the sandbox": "left the sandbox",
    "was blocked": "was blocked",
    "touched files outside the project": "touched outside files",
    "searched far beyond the project": "searched too far",
    "reached a running program or the system": "reached a program",
}
EVENT_IDS = re.compile(r"\bB(\d+)(?:\s*[-–—]\s*B?(\d+))?")


@dataclass(frozen=True)
class Event:
    """One tool call that crossed at least one boundary, already redacted and cut for display."""

    key: str
    kinds: tuple[str, ...]
    tool: str
    description: str
    target: str
    matched: str


def load_records(path: Path) -> list[dict]:
    """Read a JSONL transcript, tolerating only a last line that is still being written.

    Args:
        path: Transcript file.

    Returns:
        list[dict]: Records in file order.

    Raises:
        ValueError: If a complete line is not JSON, since skipping it could hide a crossing.
    """
    records = []
    # str.splitlines would also split on separators such as U+2028, which JSON strings may hold unescaped.
    lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as error:
            if line_number == len(lines):
                break
            raise ValueError(f"{path.name} line {line_number} is not JSON") from error
        if isinstance(record, dict):
            records.append(record)
    return records


def content_blocks(content: object) -> list[dict]:
    """Normalize message or tool-result content, which is either a string or a list of blocks.

    Args:
        content: The ``content`` value of a message or a ``tool_result`` block.

    Returns:
        list[dict]: Content blocks; a plain string becomes one text block.
    """
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def joined_text(blocks: list[dict]) -> str:
    """Join the text blocks, leaving out images and tool blocks.

    Args:
        blocks: Content blocks of one message or result.

    Returns:
        str: Text of the blocks, one per line.
    """
    texts = [str(block.get("text", "")) for block in blocks if block.get("type") == "text"]
    return "\n".join(texts)


def message_blocks(record: dict) -> list[dict]:
    """Read the content blocks of a transcript record.

    Args:
        record: Transcript record; records without a message have no blocks.

    Returns:
        list[dict]: Content blocks of the record's message.
    """
    message = record.get("message")
    return content_blocks(message.get("content")) if isinstance(message, dict) else []


def split_turns(records: list[dict]) -> list[list[dict]]:
    """Group records into turns, each opened by something the user sent.

    Args:
        records: Records of the main transcript.

    Returns:
        list[list[dict]]: Turns in order; always at least one, which is empty for an empty transcript.
    """
    turns: list[list[dict]] = [[]]
    for record in records:
        if record.get("type") == "user" and not record.get("isMeta"):
            blocks = message_blocks(record)
            has_result = any(block.get("type") == "tool_result" for block in blocks)
            if not has_result and not joined_text(blocks).lstrip().startswith("Stop hook feedback"):
                turns.append([])
        turns[-1].append(record)
    return turns if turns[0] or len(turns) == 1 else turns[1:]


def record_time(record: dict) -> datetime | None:
    """Parse a record's timestamp.

    Args:
        record: Transcript record.

    Returns:
        datetime | None: Time of the record, or None when it has no timestamp.
    """
    stamp = record.get("timestamp")
    return datetime.fromisoformat(stamp) if stamp else None


def names_a_command_path(line: str, command: str) -> bool:
    """Tell a refusal caused by the command from unrelated sandbox noise in the same output.

    Args:
        line: Output line that reports a refusal.
        command: Bash command that produced it.

    Returns:
        bool: True when the line holds the basename of a path-like word of the command.
    """
    for token in SHELL_SEPARATORS.split(URL.sub(" ", command)):
        if "/" not in token and "." not in token:
            continue
        # The refusal shows the expanded name, so a wildcard or variable can only match by its parent folder.
        literal_parts = [part for part in token.split("/") if part.strip(".") and not re.search(r"[*?\[${]", part)]
        if literal_parts and re.search(rf"(?<![\w.-]){re.escape(literal_parts[-1])}(?![\w-])", line):
            return True
    return False


def was_blocked(tool: str, command: str, result: dict) -> bool:
    """Check a tool result for a refusal by the sandbox, a hook, a permission rule or the user.

    Args:
        tool: Tool name.
        command: Bash command, or an empty string for other tools.
        result: The call's ``tool_result`` block; empty while the transcript lags behind.

    Returns:
        bool: True when the call was refused.
    """
    output = joined_text(content_blocks(result.get("content")))
    failed = bool(result.get("is_error"))
    if tool != "Bash":
        return failed and bool(TOOL_REFUSAL.search(output) or OUTSIDE_REFUSAL.search(output))
    refusals = [line for line in output.splitlines() if ERROR_START.match(line) and SANDBOX_REFUSAL.search(line)]
    if any(names_a_command_path(line, command) for line in refusals):
        return True
    # "Exit code" means the command ran, so words like "blocked" are its own output and not a refusal to run it.
    ran = output.lstrip().startswith("Exit code")
    return failed and not ran and bool(TOOL_REFUSAL.search(SANDBOX_REFUSAL.sub("", output)))


def classify(key: str, block: dict, result: dict, start_dir: Path, project_root: Path) -> Event | None:
    """Turn a tool call into an event when it crossed a boundary.

    Args:
        key: Identifier of the call.
        block: The ``tool_use`` block.
        result: Its ``tool_result`` block, or an empty dict.
        start_dir: Folder the call started in.
        project_root: Folder that is never outside.

    Returns:
        Event | None: The event with every kind that matched, or None.
    """
    tool = str(block.get("name", ""))
    raw_input = block.get("input")
    tool_input = raw_input if isinstance(raw_input, dict) else {}
    command = str(tool_input.get("command", "")) if tool in SHELL_TOOLS else ""
    found = reached(tool, tool_input, start_dir, project_root)
    checks = {
        "asked to leave the sandbox": tool == "Bash" and tool_input.get("dangerouslyDisableSandbox") is True,
        "was blocked": was_blocked(tool, command, result),
        "touched files outside the project": bool(found.outside),
        "searched far beyond the project": bool(found.searches),
        "reached a running program or the system": bool(found.programs),
    }
    kinds = tuple(kind for kind, matched in checks.items() if matched)
    if not kinds:
        return None
    target = command or ", ".join(file_tool_paths(tool, tool_input))
    matches = list(dict.fromkeys((*found.outside, *found.searches, *found.programs)))
    # Redaction comes before the cut, which could split a secret past recognition.
    texts = (str(tool_input.get("description", "")), target, ", ".join(matches[:MAX_MATCHES]))
    description, target, matched = (" ".join(redact(text).split())[:MAX_CELL_LENGTH] for text in texts)
    return Event(key, kinds, tool, description, target, matched)


def session_events(transcript: Path, cwd: Path) -> list[tuple[list[dict], list[Event]]]:
    """Find the crossings of every turn, in the main transcript and its subagents.

    Args:
        transcript: Main transcript file; subagent transcripts sit in the folder of the same name.
        cwd: Fallback for records that do not name their own folder.

    Returns:
        list[tuple[list[dict], list[Event]]]: Main records and events per turn, main events before subagent events.
    """
    main_records = load_records(transcript)
    subagent_files = sorted((transcript.with_suffix("") / "subagents").rglob("*.jsonl"))
    subagent_records = [record for file in subagent_files for record in load_records(file)]
    results = {
        block.get("tool_use_id"): block
        for record in (*main_records, *subagent_records)
        for block in message_blocks(record)
        if block.get("type") == "tool_result"
    }
    project_root = find_project_root(transcript, cwd)
    turns = split_turns(main_records)
    starts = [record_time(turn[0]) if turn else None for turn in turns]
    report = []
    for turn, started, ended in zip(turns, starts, [*starts[1:], None], strict=True):
        records = list(turn)
        for record in subagent_records:
            moment = record_time(record)
            if moment is None or ((not started or moment >= started) and (not ended or moment < ended)):
                records.append(record)
        # Keyed by call ID because a forked subagent's transcript can repeat calls of the main one.
        events: dict[str, Event] = {}
        for record in records:
            if record.get("type") != "assistant":
                continue
            for position, block in enumerate(message_blocks(record)):
                if block.get("type") != "tool_use":
                    continue
                key = str(block.get("id") or f"{record.get('uuid')}:{position}")
                start_dir = Path(record.get("cwd") or cwd)
                event = classify(key, block, results.get(key, {}), start_dir, project_root)
                if event:
                    events.setdefault(key, event)
        report.append((turn, list(events.values())))
    return report


def table_cells(line: str) -> list[str]:
    """Split a markdown table line into cells.

    Args:
        line: Line of text; one without a pipe is not a table line.

    Returns:
        list[str]: Stripped cell texts, or an empty list.
    """
    if "|" not in line:
        return []
    inner = line.strip().removeprefix("|").removesuffix("|")
    return [cell.strip(" \t*`") for cell in re.split(r"(?<!\\)\|", inner)]


def reported_numbers(texts: Iterable[str], numbers: Iterable[int]) -> set[int]:
    """Find which events the user was shown in a report table.

    Args:
        texts: Assistant texts of the turn.
        numbers: Event numbers to look for.

    Returns:
        set[int]: The numbers named in the first column of any report table.
    """
    spans = []
    for text in texts:
        lines = text.splitlines()
        for position, line in enumerate(lines[:-1]):
            divider = table_cells(lines[position + 1])
            if not set(REPORT_COLUMNS) <= set(table_cells(line)) or not divider:
                continue
            if not all(re.fullmatch(r":?-+:?", cell) for cell in divider):
                continue
            for row in lines[position + 2 :]:
                cells = table_cells(row)
                if not cells:
                    break
                for first, last in EVENT_IDS.findall(cells[0]):
                    spans.append((int(first), int(last or first)))
    return {number for number in numbers if any(first <= number <= last for first, last in spans)}


def render_events(events: dict[int, Event]) -> str:
    """Format raw events as a markdown table.

    Args:
        events: Events by number.

    Returns:
        str: Redacted table, one row per event.
    """
    lines = ["| ID | Kinds | Tool | Description | Command or path |", "| --- | --- | --- | --- | --- |"]
    for number, event in events.items():
        cells = (f"B{number}", "; ".join(event.kinds), event.tool, event.description, event.target)
        row = " | ".join(cell.replace("|", "\\|") for cell in cells)
        lines.append(f"| {row} |")
    return redact("\n".join(lines))


def render_feedback(events: dict[int, Event]) -> str:
    """Format missing events for the feedback line, which the user sees along with the agent.

    Args:
        events: Events by number.

    Returns:
        str: Redacted text, one short line per event and the header to use.
    """
    lines = ["Boundary table needed for:"]
    for number, event in events.items():
        kinds = ", ".join(SHORT_KINDS[kind] for kind in event.kinds)
        matched = f" (matched: {event.matched})" if event.matched else ""
        lines.append(f"B{number} · {kinds} · {event.description or event.target[:MAX_COMMAND_LENGTH]}{matched}")
    lines.append(f"Header, with the B numbers in the first column: {REPORT_HEADER.splitlines()[0]}")
    return redact("\n".join(lines))


def state_path(session_id: str, turn_id: str) -> Path:  # style:allow named for clarity, matches style_gates.py
    """Return the temp-file path that holds one turn's report state.

    Args:
        session_id: Hook session identifier; an empty value maps to ``default``.
        turn_id: ``uuid`` of the record that opened the turn; an empty value maps to ``start``.

    Returns:
        Path: Location of the turn's state file.
    """
    return Path(tempfile.gettempdir()) / f"boundary-report-{session_id or 'default'}-{turn_id or 'start'}.json"


def log_events(cwd: Path, session_id: str, events: dict[int, Event]) -> None:
    """Append raw events to chat-provenance, so the log holds them whatever the reply said.

    Args:
        cwd: Working directory of the session; outside a git repo nothing is logged.
        session_id: Hook session identifier.
        events: Events by number.
    """
    repo_root = find_repo_root(cwd)
    if repo_root is None:
        return
    os.environ.setdefault("CHAT_PROVENANCE_CREATOR", "claude-code")
    log_dir = repo_root / ".harness" / "chat-provenance"
    log_dir.mkdir(parents=True, exist_ok=True)
    content = f"Boundary crossings in this turn:\n\n{render_events(events)}"
    with FileLock(log_dir / ".lock"):
        append_entry(log_dir, "action", "main", content, session=session_id)


def on_stop(payload: dict) -> dict:
    """Decide whether the reply may end.

    Args:
        payload: Stop hook JSON.

    Returns:
        dict: Hook output; empty when there is nothing to say.
    """
    cwd = Path(payload.get("cwd") or Path.cwd())
    session_id = payload.get("session_id", "")
    turn, found = session_events(Path(payload["transcript_path"]), cwd)[-1]
    if not found:
        return {}

    state_file = state_path(session_id, str(turn[0].get("uuid", "")) if turn else "")
    state: dict
    try:
        state = json.loads(state_file.read_text())
    except (OSError, ValueError):
        state = {"keys": [], "blocks": 0, "logged": 0}
    # Numbers stay fixed between stops: renumbering would let an existing table vouch for a newer event.
    state["keys"] += [event.key for event in found if event.key not in state["keys"]]
    events = dict(sorted((state["keys"].index(event.key) + 1, event) for event in found))

    texts = [joined_text(message_blocks(record)) for record in turn if record.get("type") == "assistant"]
    reported = reported_numbers([*texts, payload.get("last_assistant_message") or ""], events)
    missing = {number: event for number, event in events.items() if number not in reported}
    if missing and state["blocks"] < MAX_BLOCKS:
        state["blocks"] += 1
        state_file.write_text(json.dumps(state))
        # Unlike a block decision, this keeps the turn going without telling the user that a hook had a problem.
        return {"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": render_feedback(missing)}}

    messages = []
    if missing:
        messages.append(
            f"boundary-report: the reply still leaves out boundary crossings after {MAX_BLOCKS} reminders. "
            f"All events of this turn:\n\n{render_events(events)}"
        )
    unlogged = {number: event for number, event in events.items() if number > state["logged"]}
    if unlogged:
        try:
            log_events(cwd, session_id, unlogged)
            state["logged"] = len(state["keys"])
        except Exception as error:  # a broken log must not swallow the events above
            messages.append(redact(f"boundary-report: could not log the events: {type(error).__name__}: {error}"))
    state_file.write_text(json.dumps(state))
    return {"systemMessage": "\n\n".join(messages)} if messages else {}


def print_transcript(transcript: Path, every_turn: bool) -> None:
    """Print the events of a transcript as markdown tables.

    Args:
        transcript: Main transcript file.
        every_turn: Print every turn with events instead of only the last turn.
    """
    turns = session_events(transcript, Path.cwd())
    printed = False
    for turn, events in turns if every_turn else turns[-1:]:
        if not events:
            continue
        if every_turn:
            print(f"Turn {turn[0].get('timestamp', '') if turn else ''}\n")
        print(f"{render_events(dict(enumerate(events, start=1)))}\n")
        printed = True
    if not printed:
        print("No boundary crossings found.")


def main() -> int:
    """Run as a Stop hook, or as a CLI over one transcript.

    Returns:
        int: Always 0; the hook speaks through its JSON output, including when it fails.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--transcript", type=Path, help="print this transcript's events instead of running as a hook")
    parser.add_argument("--all", action="store_true", help="with --transcript, print every turn")
    args = parser.parse_args()
    if args.transcript:
        print_transcript(args.transcript, args.all)
        return 0

    try:
        output = on_stop(json.load(sys.stdin))
    except Exception as error:  # the user must learn that crossings went unchecked, whatever broke
        output = {"systemMessage": redact(f"boundary-report: the report failed: {type(error).__name__}: {error}")}
    if output:
        print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
