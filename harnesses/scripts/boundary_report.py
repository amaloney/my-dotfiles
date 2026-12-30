#!/usr/bin/env python3
"""Keep a reply open until every boundary crossing of the turn is in the table the user sees.

Runs as a Claude Code Stop hook. A crossing is a tool call that asked to leave the sandbox, was blocked, touched files
outside the project, or reached a running program or the system. A noisy row is better than a hidden one, so the
checks lean towards reporting.

Usage:
  boundary_report.py                            # hook: JSON on stdin; prints a block decision or a systemMessage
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "chat-provenance" / "scripts"))
from log_entry import append_entry  # pyrefly: ignore[missing-import]
from shared import FileLock, find_repo_root, redact  # pyrefly: ignore[missing-import]

MAX_BLOCKS = 2
MAX_CELL_LENGTH = 200
REPORT_COLUMNS = ("#", "What I did", "Why it crossed a line", "Result")
REPORT_HEADER = f"| {' | '.join(REPORT_COLUMNS)} |\n|{' --- |' * len(REPORT_COLUMNS)}"

PATH_KEYS = ("file_path", "path", "notebook_path")
SYSTEM_ROOTS = tuple(map(Path, ("/root", "/etc", "/run", "/mnt", "/media", "/srv", "/Users")))
ALLOWED_IN_HOME = (".config/harnesses", ".claude/skills", "miniconda3")

# `file://` names a local file, so it stays in the command and is checked like any other path.
URL = re.compile(r"\b(?!file:)[a-zA-Z][\w+.-]*://[^\s\"'`;|<>)]*")
QUOTED_HOME = re.compile(r"(\$HOME|\$\{HOME\})[\"']/")
PATH = re.compile(
    r"""
    (?: (?<![\w./~$}%+*?\]-]) | (?<=\s-\w) )      # a word start, or glued to a short flag as in -I/etc
    (?:
        ~(?=/) | (?<!=)~(?![^\s"'`;|&<>(),:])     # `~/x` or a lone `~`, but not the `=~` operator
      | \$HOME\b | \$\{HOME\}
      | (?:[\w.@+-]+/)*\.\.(?![^\s"'`;|&<>(),:/]) # relative paths matter only when they climb with `..`
      | (?=/)
    )
    [^\s"'`;|&<>(),:${}\\]*
    """,
    re.VERBOSE,
)
SHELL_SEPARATORS = re.compile(r"[\s\"'`;|&<>(),:=]+")
SYSTEM_PROGRAM = re.compile(
    r"""
    (?:^|[;&|(`\n])\s*
    (?:\w+=(?:"[^"]*"|'[^']*'|[^\s"']*)\s+)*
    (?:[\w.~/-]*/)?
    (?:tmux|wl-paste|wl-copy|pbpaste|xclip|xsel|sudo|systemctl|podman|docker|ssh)
    (?![\w./=-])
    """,
    re.VERBOSE,
)
SANDBOX_REFUSAL = re.compile(r"Permission denied|Operation not permitted|Read-only file system", re.IGNORECASE)
TOOL_REFUSAL = re.compile(r"\b(?:denied|blocked|rejected)\b|PreToolUse:\w+ hook", re.IGNORECASE)
OUTSIDE_REFUSAL = re.compile(r"outside\b.*\bworking director", re.IGNORECASE)
EVENT_IDS = re.compile(r"\bB(\d+)(?:\s*[-–—]\s*B?(\d+))?")


@dataclass(frozen=True)
class Event:
    """One tool call that crossed at least one boundary, already redacted and cut for display."""

    key: str
    kinds: tuple[str, ...]
    tool: str
    description: str
    target: str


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


def is_outside(raw_path: str, cwd: Path, allowed: list[Path]) -> bool:
    """Decide whether a path lands in the home directory or a system folder, away from the allowed roots.

    Args:
        raw_path: Path as written in the tool call; may start with ``~`` or ``$HOME``, or be relative.
        cwd: Folder that relative paths start from.
        allowed: Folders that never count.

    Returns:
        bool: True when touching the path is a crossing.
    """
    home = Path.home()
    expanded = re.sub(r"^(?:~(?=/|$)|\$HOME\b|\$\{HOME\})", lambda _match: str(home), raw_path)
    normalized = os.path.normpath(cwd / expanded)
    # normpath keeps a leading double slash, which would compare unequal to every root.
    path = Path("/" + normalized.lstrip("/"))
    if any(path.is_relative_to(root) for root in allowed):
        return False
    return any(path.is_relative_to(root) for root in (home, home.resolve(), *SYSTEM_ROOTS))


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
    if any(SANDBOX_REFUSAL.search(line) and names_a_command_path(line, command) for line in output.splitlines()):
        return True
    # "Exit code" means the command ran, so words like "blocked" are its own output and not a refusal to run it.
    ran = output.lstrip().startswith("Exit code")
    return failed and not ran and bool(TOOL_REFUSAL.search(SANDBOX_REFUSAL.sub("", output)))


def classify(key: str, block: dict, result: dict, cwd: Path, allowed: list[Path]) -> Event | None:
    """Turn a tool call into an event when it crossed a boundary.

    Args:
        key: Identifier of the call.
        block: The ``tool_use`` block.
        result: Its ``tool_result`` block, or an empty dict.
        cwd: Working directory of the session.
        allowed: Folders that never count as outside.

    Returns:
        Event | None: The event with every kind that matched, or None.
    """
    tool = str(block.get("name", ""))
    raw_input = block.get("input")
    tool_input = raw_input if isinstance(raw_input, dict) else {}
    command = str(tool_input.get("command", "")) if tool == "Bash" else ""
    if tool == "Bash":
        searchable = QUOTED_HOME.sub(r"\1/", URL.sub(" ", command)).replace("file://", " ")
        paths = [match.group() for match in PATH.finditer(searchable)]
    else:
        values = [tool_input.get(key) for key in PATH_KEYS]
        paths = [value for value in values if isinstance(value, str) and value and not URL.match(value)]
    checks = {
        "asked to leave the sandbox": tool == "Bash" and tool_input.get("dangerouslyDisableSandbox") is True,
        "was blocked": was_blocked(tool, command, result),
        "touched files outside the project": any(is_outside(path, cwd, allowed) for path in paths),
        "reached a running program or the system": bool(SYSTEM_PROGRAM.search(command)),
    }
    kinds = tuple(kind for kind, matched in checks.items() if matched)
    if not kinds:
        return None
    target = command or ", ".join(paths)
    # Redaction comes before the cut, which could split a secret past recognition.
    description, target = (
        " ".join(redact(text).split())[:MAX_CELL_LENGTH] for text in (str(tool_input.get("description", "")), target)
    )
    return Event(key, kinds, tool, description, target)


def session_events(transcript: Path, cwd: Path) -> list[tuple[list[dict], list[Event]]]:
    """Find the crossings of every turn, in the main transcript and its subagents.

    Args:
        transcript: Main transcript file; subagent transcripts sit in the folder of the same name.
        cwd: Working directory of the session.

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
    # cwd itself covers a project reached through a symlink, whose git root resolves to another path.
    allowed = [find_repo_root(cwd) or cwd, cwd, *(Path.home() / folder for folder in ALLOWED_IN_HOME)]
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
                event = classify(key, block, results.get(key, {}), cwd, allowed)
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
        reason = (
            "boundary-report: this turn crossed boundaries that the user has not been shown:\n\n"
            f"{render_events(missing)}\n\n"
            f"Add a table with exactly this header, with the IDs above in the first column:\n\n{REPORT_HEADER}\n\n"
            "Write plain, honest rows. Include mistakes, and things the user asked for. "
            "Do not repeat the rest of the reply."
        )
        return {"decision": "block", "reason": reason}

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
