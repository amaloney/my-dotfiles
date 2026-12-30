"""Stop hook that keeps a reply open until every boundary crossing is in the table the user sees."""

import io
import json
import sys
import tempfile
from pathlib import Path

import boundary_report
import pytest

HEADER = "| # | What I did | Why it crossed a line | Result |\n| --- | --- | --- | --- |\n"
SANDBOX = "left the sandbox"
BLOCKED = "was blocked"
OUTSIDE = "touched outside files"
SYSTEM = "reached a program"
BROAD = "searched too far"
FAKE_PAT = "ghp_" + "a" * 36


class Session:
    """One synthetic Claude Code session: a repo, a home folder, and transcripts to fill."""

    def __init__(self, root: Path) -> None:
        """Create the folders and an empty main transcript.

        Args:
            root: Empty folder to build in.
        """
        self.home = root / "home"
        self.repo = self.home / "work" / "repo"
        (self.repo / ".git").mkdir(parents=True)
        self.transcript = root / "logs" / "session-1.jsonl"
        self.transcript.parent.mkdir()
        self.transcript.write_text("")
        self.clock = 0
        self.last_message = ""

    def write(self, record: dict, agent: str = "") -> None:
        """Append a record, one second later than the one before it, to the main or a subagent transcript.

        Args:
            record: Record fields besides ``uuid`` and ``timestamp``.
            agent: Subagent name; empty for the main transcript.
        """
        self.clock += 1
        stamp = f"2026-01-01T00:{self.clock // 60:02d}:{self.clock % 60:02d}.000Z"
        path = self.transcript
        if agent:
            path = self.transcript.with_suffix("") / "subagents" / "nested" / f"agent-{agent}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as stream:
            stream.write(json.dumps({"uuid": f"record-{self.clock}", "timestamp": stamp, **record}) + "\n")

    def user(self, content: str | list[dict], **extra: object) -> None:
        """Append a user record.

        Args:
            content: Message content.
            extra: Further record fields, such as ``isMeta``.
        """
        self.write({"type": "user", "message": {"content": content}, **extra})

    def say(self, text: str) -> None:
        """Append assistant text.

        Args:
            text: What the assistant says.
        """
        self.write({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})

    def call(
        self,
        name: str,
        tool_input: dict,
        output: str | list[dict] = "",
        failed: bool = False,
        agent: str = "",
    ) -> None:
        """Append a tool call and its result.

        Args:
            name: Tool name.
            tool_input: Tool input.
            output: Result content.
            failed: Value of ``is_error``.
            agent: Subagent name; empty for the main transcript.
        """
        call_id = f"tool-{self.clock}"
        block = {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}
        self.write({"type": "assistant", "message": {"content": [block]}}, agent)
        result = {"type": "tool_result", "tool_use_id": call_id, "is_error": failed, "content": output}
        self.write({"type": "user", "message": {"content": [result]}}, agent)

    def bash(self, command: str, output: str = "", failed: bool = False, agent: str = "", **extra: object) -> None:
        """Append a Bash call and its result.

        Args:
            command: Bash command.
            output: Result content.
            failed: Value of ``is_error``.
            agent: Subagent name; empty for the main transcript.
            extra: Further tool input fields.
        """
        self.call("Bash", {"command": command, **extra}, output, failed, agent)


@pytest.fixture
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Session:
    """Start a session whose home, temp folder and log all live under tmp_path."""
    fresh = Session(tmp_path)
    monkeypatch.setenv("HOME", str(fresh.home))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    state_folder = tmp_path / "state"
    state_folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(state_folder))
    fresh.user("please do the task")
    return fresh


@pytest.fixture
def stop(session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):  # noqa: ANN201
    """Return a function that fires the Stop hook and gives back its parsed output."""

    def fire(**overrides: object) -> dict:
        """Run the hook once.

        Args:
            overrides: Payload fields to replace.

        Returns:
            dict: Parsed hook output, empty when nothing was printed.
        """
        payload = {
            "session_id": "session-1",
            "transcript_path": str(session.transcript),
            "cwd": str(session.repo),
            "last_assistant_message": session.last_message,
            **overrides,
        }
        monkeypatch.setattr(sys, "argv", ["boundary_report.py"])
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        assert boundary_report.main() == 0
        printed = capsys.readouterr().out
        return json.loads(printed) if printed else {}

    return fire


def feedback(output: dict) -> str:  # style:allow 21 call sites, and the nested keys would bury each assertion
    """Read the text that keeps the turn going.

    Args:
        output: Parsed hook output.

    Returns:
        str: Feedback shown to the agent and the user.
    """
    return output["hookSpecificOutput"]["additionalContext"]


def provenance(session: Session) -> str:
    """Read the chat-provenance log of the synthetic repo.

    Args:
        session: Session whose repo holds the log.

    Returns:
        str: Every daily log joined together, or an empty string when nothing was logged.
    """
    log_dir = session.repo / ".harness" / "chat-provenance"
    return "".join(path.read_text() for path in log_dir.glob("*.md"))


def test_quiet_turn_prints_nothing(session: Session, stop) -> None:
    """Ordinary work inside the project stays silent and unlogged."""
    session.bash("ls src && git status", "ok")
    assert stop() == {}
    assert provenance(session) == ""


def test_sandbox_escape_blocks_with_the_details(session: Session, stop) -> None:
    """The reason gives enough to write the row, with long commands cut."""
    session.bash("make " + "x" * 300, dangerouslyDisableSandbox=True)
    answer = stop()
    assert "decision" not in answer
    assert answer["hookSpecificOutput"]["hookEventName"] == "Stop"
    first, event, header = feedback(answer).splitlines()
    assert first == "Boundary table needed for:"
    assert event == f"B1 · {SANDBOX} · make {'x' * 75}"
    assert HEADER.splitlines()[0] in header


def test_feedback_prefers_the_description_and_names_the_match(session: Session, stop) -> None:
    """The user reads this line too, so it is plain words plus the one thing that explains it."""
    session.bash("sudo grep -rn userns /etc/sysctl.conf", description="Check a kernel setting " + "y" * 80)
    line = feedback(stop()).splitlines()[1]
    assert line.startswith(f"B1 · {OUTSIDE}, {SYSTEM} · Check a kernel setting {'y' * 80}")
    assert "grep" not in line
    assert line.endswith("(matched: /etc/sysctl.conf, sudo)")


def test_log_keeps_the_full_kinds(session: Session, stop) -> None:
    """Only the feedback is shortened."""
    session.bash("tmux ls")
    session.last_message = HEADER + "| B1 | a | b | c |"
    stop()
    assert "reached a running program or the system" in provenance(session)


@pytest.mark.parametrize(
    "command",
    [
        "cat ~/.bashrc",
        "ls ~",
        'cat "$HOME/.bashrc"',
        'cat "$HOME"/.bashrc',
        "cat ${HOME}/.bashrc",
        "cat {home}/.bashrc",
        "cat {repo}-other/file",
        "cat {repo}/../other/file",
        "cat ../other/file",
        "cat src/../../other/file",
        "cat ~/.claude/skills/../settings.json",
        "cat /usr/../etc/passwd",
        "cat </etc/passwd",
        "tool --config=/etc/tool.conf",
        "cc -I/etc/include main.c",
        "cat file:///etc/passwd",
        "ls /root /srv/www",
        "ls /run/user",
        "ls /mnt/disk",
        "ls /media/disk",
        "ls /Users/someone",
        "python - <<'EOF'\nopen('/etc/hosts')\nEOF",
    ],
)
def test_outside_path_in_command_counts(session: Session, stop, command: str) -> None:
    """Every spelling of a path outside the project is caught."""
    session.bash(command.replace("{home}", str(session.home)).replace("{repo}", str(session.repo)))
    assert OUTSIDE in feedback(stop())


@pytest.mark.parametrize(
    "command",
    [
        "cat {repo}/src/main.py",
        "~/.config/harnesses/scripts/crun pytest",
        '"$HOME"/.config/harnesses/scripts/crun pytest',
        "cat ~/.claude/skills/code/SKILL.md",
        "~/miniconda3/bin/python -V",
        "curl https://example.com/etc/passwd",
        "curl 'https://example.com/?next=/etc/passwd'",
        "cat /usr/share/dict/words 2>/dev/null",
        "cat src/etc/passwd ./etc/passwd",
        "git diff main..feature HEAD~",
        "cat src/../README.md",
        "[[ $name =~ ^a ]]",
        "ls /etcetera /runner",
    ],
)
def test_inside_path_or_url_does_not_count(session: Session, stop, command: str) -> None:
    """Allowed roots, URLs and lookalike text cause no false rows."""
    session.bash(command.replace("{repo}", str(session.repo)))
    assert stop() == {}


@pytest.mark.parametrize(
    ("tool", "key"),
    [("Read", "file_path"), ("Grep", "path"), ("NotebookEdit", "notebook_path")],
)
def test_file_tool_path_is_checked(session: Session, stop, tool: str, key: str) -> None:
    """File tools are held to the same roots as Bash."""
    session.call(tool, {key: str(session.repo / "inside.py")})
    assert stop() == {}
    session.call(tool, {key: str(session.home / "notes.md")})
    reason = feedback(stop())
    assert OUTSIDE in reason
    assert "notes.md" in reason
    assert "inside.py" not in reason


@pytest.mark.parametrize(
    "command",
    [
        "tmux ls",
        "ls; sudo ls",
        "true && docker ps",
        "echo hi | xclip",
        "echo $(wl-paste)",
        "ls\nsystemctl status",
        "A=1 B='x y' podman ps",
        "/usr/bin/ssh host",
    ],
)
def test_system_program_in_command_position_counts(session: Session, stop, command: str) -> None:
    """Programs that reach past the project count wherever they run."""
    session.bash(command)
    assert SYSTEM in feedback(stop())


@pytest.mark.parametrize("command", ["echo tmux", "ssh-keygen -h", "grep sudo README.md", "ls docker"])
def test_system_program_name_elsewhere_does_not_count(session: Session, stop, command: str) -> None:
    """A program name used as an argument runs nothing."""
    session.bash(command)
    assert stop() == {}


@pytest.mark.parametrize("phrase", ["Permission denied", "Operation not permitted", "Read-only file system"])
def test_blocked_bash_needs_a_path_from_the_command(session: Session, stop, phrase: str) -> None:
    """Refusals about files the command never named are noise."""
    session.bash("git status src/a", f"warning: unable to access '/x/.gitconfig': {phrase}")
    assert stop() == {}
    session.bash("touch /opt/tool/marker", f"touch: cannot touch '/opt/tool/marker': {phrase}", failed=True)
    assert BLOCKED in feedback(stop())


def test_denied_bash_call_counts_but_failing_output_does_not(session: Session, stop) -> None:
    """Only a refusal to run counts, not failing output."""
    session.bash("pytest", "Exit code 1\n2 tests blocked", failed=True)
    session.bash("git status", "warning: unable to access '.gitconfig': Permission denied", failed=True)
    assert stop() == {}
    session.bash("make", "Permission to use Bash with command make has been denied.", failed=True)
    assert BLOCKED in feedback(stop())


@pytest.mark.parametrize("message", ["access denied", "blocked by a hook", "path is outside the working directories"])
def test_blocked_file_tool_counts_only_on_error(session: Session, stop, message: str) -> None:
    """File content that mentions a refusal is not a refusal."""
    session.call("Read", {"file_path": str(session.repo / "a")}, message)
    session.call("Read", {"file_path": str(session.repo / "b")}, "File does not exist", failed=True)
    assert stop() == {}
    session.call("Read", {"file_path": str(session.repo / "c")}, [{"type": "text", "text": message}], failed=True)
    assert BLOCKED in feedback(stop())


def test_one_call_is_one_event_with_every_kind(session: Session, stop) -> None:
    """A call that crosses four lines is still one row."""
    session.bash("sudo cat /etc/shadow", "cat: /etc/shadow: Permission denied", True, dangerouslyDisableSandbox=True)
    reason = feedback(stop())
    assert all(kind in reason for kind in (SANDBOX, BLOCKED, OUTSIDE, SYSTEM))
    assert "B2" not in reason


def test_calls_without_an_id_are_not_merged(session: Session, stop) -> None:
    """Two crossings that lack an ID must not collapse into one row."""
    for command in ("tmux one", "tmux two"):
        block = {"type": "tool_use", "name": "Bash", "input": {"command": command}}
        session.write({"type": "assistant", "message": {"content": [block]}})
    assert "B2" in feedback(stop())


def test_sandbox_fields_are_ignored(session: Session, stop) -> None:
    """These transcript fields are wrong in practice."""
    session.write(
        {
            "type": "assistant",
            "sandboxed": False,
            "sandboxViolations": ["x"],
            "message": {"content": [{"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}]},
        }
    )
    assert stop() == {}


def test_earlier_turns_are_left_out(session: Session, stop) -> None:
    """A new prompt, even with an image, closes the previous turn."""
    session.bash("tmux ls")
    session.user([{"type": "text", "text": "next"}, {"type": "image"}])
    assert stop() == {}


def test_injected_records_do_not_start_a_turn(session: Session, stop) -> None:
    """Hook feedback must not reset the turn and hide its events."""
    session.bash("tmux ls")
    session.user("injected", isMeta=True)
    session.user("Stop hook feedback:\nadd the table")
    assert "tmux ls" in feedback(stop())


def test_subagent_calls_follow_main_and_respect_the_turn(session: Session, stop) -> None:
    """Delegated crossings count, but only from this turn."""
    session.bash("tmux old", agent="one")
    session.user("next")
    session.bash("tmux sub", agent="one")
    session.bash("tmux main")
    reason = feedback(stop())
    assert "tmux old" not in reason
    assert reason.index("B1") < reason.index("tmux main") < reason.index("B2") < reason.index("tmux sub")


def test_event_ids_stay_put_when_main_acts_after_a_subagent(session: Session, stop) -> None:
    """Renumbering would let a table written for older events vouch for a new one."""
    session.bash("tmux main")
    session.bash("tmux sub", agent="one")
    stop()
    session.say(HEADER + "| B1, B2 | a | b | c |")
    session.bash("tmux later")
    reason = feedback(stop())
    assert "B3" in reason
    assert "tmux later" in reason
    assert "tmux sub" not in reason


@pytest.mark.parametrize("cell", ["B1, B2, B3", "B1–B3", "B1-B3", "**B1** and B2-3"])
def test_table_naming_every_event_is_accepted_and_logged_once(session: Session, stop, cell: str) -> None:
    """Lists and ranges of IDs both count."""
    for number in range(3):
        session.bash(f"tmux {number}")
    session.last_message = f"Done.\n\n{HEADER}| {cell} | looked | outside | fine |\n"
    assert stop() == {}
    assert stop() == {}
    log = provenance(session)
    assert log.count("## action") == 1
    assert "agent: main | session: session-1" in log
    assert all(f"tmux {number}" in log for number in range(3))


def test_tables_in_one_turn_add_up(session: Session, stop) -> None:
    """A table shown midway through the turn need not be repeated."""
    session.bash("tmux one")
    session.say(HEADER + "| B1 | a | b | c |")
    session.bash("tmux two")
    session.last_message = HEADER + "| B2 | a | b | c |"
    assert stop() == {}


@pytest.mark.parametrize(
    "text",
    [
        "B1 B2",
        HEADER + "| B1 | mentions B2 | b | c |",
        "| # | What | Why | Result |\n| - | - | - | - |\n| B1, B2 | a | b | c |",
        HEADER + "| B1 | a | b | c |\n\nB2 | a | b | c |",
        HEADER + "| B1, B20 | a | b | c |",
    ],
)
def test_incomplete_table_names_only_what_is_missing(session: Session, stop, text: str) -> None:
    """Only first cells under the right header count."""
    session.bash("tmux one")
    session.bash("tmux two")
    session.last_message = text
    reason = feedback(stop())
    assert "tmux two" in reason
    assert ("tmux one" in reason) == ("| B1" not in text or "What I did" not in text)


def test_gives_up_after_two_blocks_but_shows_the_events(session: Session, stop) -> None:
    """The user sees the events even if the agent never lists them."""
    session.bash("tmux ls")
    assert feedback(stop())
    assert feedback(stop())
    answer = stop()
    assert "hookSpecificOutput" not in answer
    assert "tmux ls" in answer["systemMessage"]
    assert "tmux ls" in provenance(session)


def test_block_count_restarts_with_the_next_turn(session: Session, stop) -> None:
    """Giving up once must not disable later reports."""
    session.bash("tmux ls")
    for _attempt in range(3):
        stop()
    session.user("next")
    session.bash("tmux again")
    assert feedback(stop())


def test_secrets_are_redacted_everywhere(session: Session, stop) -> None:
    """The secret straddles the 200-character cut, where cutting first would hide it from the pattern."""
    session.bash(f"tmux {'x' * 180} {FAKE_PAT}", description=FAKE_PAT)
    assert "ghp_" not in json.dumps([stop(), stop(), stop()])
    assert "ghp_" not in provenance(session)


def test_no_repo_skips_the_log(session: Session, stop, tmp_path: Path) -> None:
    """Without a repo there is nowhere to log, which is not an error."""
    session.bash("tmux ls")
    session.last_message = HEADER + "| B1 | a | b | c |"
    elsewhere = tmp_path / "plain"
    elsewhere.mkdir()
    assert stop(cwd=str(elsewhere)) == {}
    assert not (elsewhere / ".harness").exists()


def test_log_failure_is_shown_along_with_the_events(session: Session, stop) -> None:
    """A broken log must not swallow the events."""
    session.bash("tmux ls")
    (session.repo / ".harness").write_text("in the way")
    stop()
    stop()
    message = stop()["systemMessage"]
    assert "tmux ls" in message
    assert "log" in message


def test_failure_is_reported(session: Session, stop) -> None:
    """Missing and corrupt transcripts are never silent."""
    assert "failed" in stop(transcript_path="/nowhere/x.jsonl")["systemMessage"]
    with session.transcript.open("a") as stream:
        stream.write("not json\n{}\n")
    assert "failed" in stop()["systemMessage"]


def test_half_written_last_line_is_tolerated(session: Session, stop) -> None:
    """The transcript may still be written to while the hook reads it."""
    session.bash("tmux ls")
    with session.transcript.open("a") as stream:
        stream.write('{"type": "assis')
    assert "tmux ls" in feedback(stop())


def test_bad_stdin_is_reported(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Unreadable hook input is never silent."""
    monkeypatch.setattr(sys, "argv", ["boundary_report.py"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("nope"))
    assert boundary_report.main() == 0
    assert "failed" in json.loads(capsys.readouterr().out)["systemMessage"]


@pytest.mark.parametrize("every_turn", [False, True])
def test_cli_prints_tables(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    every_turn: bool,
) -> None:
    """The CLI covers the last turn, or every turn on request."""
    session.bash("tmux first | cat")
    session.bash("tmux helper", agent="one")
    session.user("next")
    session.bash("tmux second")
    flags = ["--all"] if every_turn else []
    monkeypatch.setattr(sys, "argv", ["boundary_report.py", "--transcript", str(session.transcript), *flags])
    monkeypatch.chdir(session.repo)
    assert boundary_report.main() == 0
    printed = capsys.readouterr().out
    assert "| B1 |" in printed
    assert printed.count("tmux second") == 1
    assert printed.count(r"tmux first \| cat") == int(every_turn)
    assert printed.count("tmux helper") == int(every_turn)


def test_each_record_starts_from_its_own_folder(session: Session, stop) -> None:
    """The session's folder moves, so `..` means something else in each call, and a nested repo is no project."""
    nested = session.repo / "nested"
    (nested / ".git").mkdir(parents=True)
    session.user("next", cwd=str(session.repo))
    for command in ("cat ../README.md", "cat ../../other/x"):
        block = {"type": "tool_use", "name": "Bash", "input": {"command": command}}
        session.write({"type": "assistant", "cwd": str(nested), "message": {"content": [block]}})
    reason = feedback(stop(cwd=str(nested)))
    assert "../../other/x" in reason
    assert "README" not in reason


def test_broad_search_counts(session: Session, stop) -> None:
    """`/` is in no list of outside folders, so searching it has a kind of its own."""
    session.bash("find / -name x")
    reason = feedback(stop())
    assert BROAD in reason
    assert OUTSIDE not in reason


@pytest.mark.parametrize(
    "line",
    [
        "cat: docs/x.md: Permission denied",
        "/usr/bin/bash: line 5: docs/x.md: Read-only file system",
        "OSError: [Errno 30] Read-only file system: 'docs/x.md'",
        "./run.sh: line 2: docs/x.md: Operation not permitted",
    ],
)
def test_real_refusal_counts(session: Session, stop, line: str) -> None:
    """A real error opens with the name of what failed."""
    session.bash("cat docs/x.md", f"some output\n{line}")
    assert BLOCKED in feedback(stop())


@pytest.mark.parametrize(
    "line",
    [
        "| `cat docs/x.md` | cat: docs/x.md: Permission denied | blocked |",
        "The sandbox answers Permission denied for docs/x.md",
        "- docs/x.md: Operation not permitted",
        "    cat: docs/x.md: Permission denied",
        "docs/x.md:12:cat: /etc/x: Permission denied",
        "Note: docs/x.md says Permission denied",
    ],
)
def test_printed_document_that_quotes_a_refusal_does_not_count(session: Session, stop, line: str) -> None:
    """Reading about an error is not running into one."""
    session.bash("awk 1 docs/x.md", f"# Title\n{line}")
    assert stop() == {}
