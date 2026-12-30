"""PreToolUse hook that stops a crossing before it runs, and the rules it shares with the report."""

import io
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import boundary_guard
import boundary_report
import boundary_rules
import pytest

BROAD = "searched far beyond the project"
OUTSIDE = "touched files outside the project"
SYSTEM = "reached a running program or the system"
FAKE_PAT = "ghp_" + "a" * 36


@dataclass
class Workspace:
    """A project with a nested git repo, inside a home folder, and the transcript of its session."""

    home: Path
    repo: Path
    transcript: Path
    capsys: pytest.CaptureFixture[str]
    monkeypatch: pytest.MonkeyPatch

    def guard(self, tool: str, tool_input: dict | None, folder: str = "", **overrides: object) -> dict:
        """Run the hook once.

        Args:
            tool: Tool name.
            tool_input: Tool input.
            folder: Current folder, relative to the project.
            overrides: Payload fields to replace.

        Returns:
            dict: Parsed hook output, empty when nothing was printed.
        """
        payload = {
            "tool_name": tool,
            "tool_input": tool_input,
            "cwd": str(self.repo / folder),
            "transcript_path": str(self.transcript),
            **overrides,
        }
        self.monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        assert boundary_guard.main() == 0
        printed = self.capsys.readouterr().out
        return json.loads(printed) if printed else {}

    def decision(self, tool: str, tool_input: dict, folder: str = "") -> str:
        """Run the hook once, failing the test if the guard broke.

        Args:
            tool: Tool name.
            tool_input: Tool input.
            folder: Current folder, relative to the project.

        Returns:
            str: The permission decision, or an empty string.
        """
        output = self.guard(tool, tool_input, folder)
        assert "systemMessage" not in output
        return output.get("hookSpecificOutput", {}).get("permissionDecision", "")

    def report_kinds(self, tool: str, tool_input: dict, folder: str = "") -> list[tuple[str, ...]]:
        """Record a successful call and run the report over the transcript.

        Args:
            tool: Tool name.
            tool_input: Tool input.
            folder: Current folder, relative to the project.

        Returns:
            list[tuple[str, ...]]: Kinds of each event found.
        """
        block = {"type": "tool_use", "id": "call", "name": tool, "input": tool_input}
        record = {"type": "assistant", "cwd": str(self.repo / folder), "message": {"content": [block]}}
        with self.transcript.open("a") as stream:
            stream.write(json.dumps(record) + "\n")
        turns = boundary_report.session_events(self.transcript, self.repo / folder)
        return [event.kinds for event in turns[-1][1]]


@pytest.fixture
def workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Workspace:
    """Build the project of the spec's table; the session started in the project itself."""
    home = tmp_path / "home"
    repo = home / "work" / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".qmk_firmware" / ".git").mkdir(parents=True)
    (repo / "src").mkdir()
    transcript = home / ".claude" / "projects" / "slug" / "session.jsonl"
    transcript.parent.mkdir(parents=True)
    first = {"type": "user", "cwd": str(repo), "message": {"content": "do it"}}
    transcript.write_text('{"type": "summary"}\n' + json.dumps(first) + "\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.delenv("TMPDIR", raising=False)
    return Workspace(home, repo, transcript, capsys, monkeypatch)


@pytest.mark.parametrize(
    ("folder", "command", "decision", "kind"),
    [
        ("", "cd .qmk_firmware && ls ../logs", "", ""),
        (".qmk_firmware", "cat ../README.md", "", ""),
        ("", "cd .qmk_firmware && cat ../../other/x", "ask", OUTSIDE),
        ("", 'find / -name "x*" -not -path y', "deny", BROAD),
        ("", "grep -rn foo ~", "deny", BROAD),
        ("", "rg foo /", "deny", BROAD),
        ("", "cd / && find . -name x", "deny", BROAD),
        ("", "ls -R ..", "deny", BROAD),
        ("", "find . -name x", "", ""),
        ("", "rg foo", "", ""),
        ("", "grep foo file", "", ""),
        ("", "find /usr/include -name x", "", ""),
        ("", "tr / -", "", ""),
        ("src", "(cd /etc && ls); cat ../x", "ask", OUTSIDE),
        ("", "command -v docker", "", ""),
        ("", "which gcc docker", "", ""),
        ("", "grep -rn userns /etc/sysctl.conf", "ask", OUTSIDE),
    ],
)
def test_guard_and_report_agree(workspace: Workspace, folder: str, command: str, decision: str, kind: str) -> None:
    """The cases of the spec's table, through both entry points."""
    assert workspace.decision("Bash", {"command": command}, folder) == decision
    events = workspace.report_kinds("Bash", {"command": command}, folder)
    assert len(events) == bool(kind)
    assert all(kind in kinds for kinds in events)


def test_read_in_home_asks(workspace: Workspace) -> None:
    """A file tool is held to the same rules."""
    assert workspace.decision("Read", {"file_path": "~/notes.txt"}) == "ask"
    assert workspace.report_kinds("Read", {"file_path": "~/notes.txt"}) == [(OUTSIDE,)]


def test_transcript_folder_is_open_to_the_guard_but_still_reported(workspace: Workspace) -> None:
    """Claude's own memory needs no question, yet the user still sees it was used."""
    target = {"file_path": str(workspace.transcript.parent / "memory" / "note.md")}
    assert workspace.decision("Write", target) == ""
    assert workspace.report_kinds("Write", target) == [(OUTSIDE,)]


@pytest.mark.parametrize(
    "command",
    [
        "sudo find / -name x",
        "sudo -u bob find /",
        "nice -n 5 du /",
        "time tree /",
        "echo x | xargs grep -r foo /",
        "FOO=1 /usr/bin/find ~",
        "if find / -name x; then ls; fi",
        "fd . /",
        "fd -e py name /",
        "fd --search-path / name",
        "ag foo ~",
        "du -sh /*",
        "ugrep -r foo /",
        "egrep -Rn foo $HOME",
        'grep --recursive -e foo "$HOME"/',
        "grep -d recurse foo /",
        "rg --files /",
        "rg -e foo -g '*.py' /",
        "eza --tree /",
        "locate foo",
        "plocate foo",
        "cd && rg foo",
        "cd / && tree -L 2",
        "cd ..; du",
        "echo $(find / -name x)",
        'echo "`find / -name x`"',
        "bash -c 'cd / && find . -name x'",
        "bash <<'EOF'\nfind / -name x\nEOF",
        "cat <<'EOF' | sh\nfind / -name x\nEOF",
        "find 2>/dev/null / -name x",
        "echo $((1 << 2)); find /",
        "find $CLAUDE_PROJECT_DIR/..",
        "# don't\nfind /",
    ],
)
def test_broad_search_is_denied(workspace: Workspace, command: str) -> None:
    """Every way to start a search above the project."""
    assert workspace.decision("Bash", {"command": command}) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "sed 's/ / /' file",
        "awk -F / '{print $1}' file",
        "jq '. // 1' file.json",
        "echo 'find / -name x'",
        'echo "find / -name x"',
        "rg / src",
        "grep -r / src",
        "grep foo /",
        "ls /",
        "fd / src",
        "ps | rg /",
        "cd / && ps | rg foo",
        "cd src && find ..",
        "(cd /); find . -name x",
        "cd / && cd - && rg foo",
        "pushd / && popd && rg foo",
        "cat > notes.md <<'EOF'\nfind / -name x\nEOF",
        "echo ${name// /_}",
        "find src -name x -newer /",
    ],
)
def test_lookalikes_pass(workspace: Workspace, command: str) -> None:
    """A slash that is no search root is ordinary text."""
    assert workspace.decision("Bash", {"command": command}) == ""


@pytest.mark.parametrize(
    ("command", "decision"),
    [
        ("cd src && cat ../x", ""),
        ("cd src && cat ../../x", "ask"),
        ("cd src; cd ..; cat src/../x", ""),
        ("pushd src && cat ../x", ""),
        ("pushd src && popd && cat ../x", "ask"),
        ("cd src && cd - && cat ../x", "ask"),
        ("(cd src); cat ../x", "ask"),
        ("x=$(cd src && cat ../x)", ""),
        ("cd src | cat; cat ../x", "ask"),
        ("cd $PWD/src && cat ../x", ""),
        ('cd "$CLAUDE_PROJECT_DIR"/src && cat ../x', ""),
        ("cat $CLAUDE_PROJECT_DIR/../x", "ask"),
        ("cat $PWD/../x", "ask"),
        ('cd "$X" && cat ../x', "ask"),
        ('cd "$X" && cat x', ""),
        ("cd $(mktemp -d) && cat ../x", "ask"),
        ("cd ~ && ls", "ask"),
        ("cd && cat notes.txt", "ask"),
        ("bash -c 'cd src && cat ../x'", ""),
    ],
)
def test_climbing_paths_follow_the_command(workspace: Workspace, command: str, decision: str) -> None:
    """`..` starts from wherever the command has moved to."""
    assert workspace.decision("Bash", {"command": command}) == decision


def test_tmpdir_is_expanded(workspace: Workspace) -> None:
    """The temp folder is no crossing unless it sits in the home folder."""
    workspace.monkeypatch.setenv("TMPDIR", "/opt/scratch")
    assert workspace.decision("Bash", {"command": 'cd "$TMPDIR" && cat ../x'}) == ""
    workspace.monkeypatch.setenv("TMPDIR", str(workspace.home / "scratch"))
    assert workspace.decision("Bash", {"command": "cat $TMPDIR/x"}) == "ask"


@pytest.mark.parametrize(
    ("command", "decision"),
    [
        ("cat > a.md <<'EOF'\nsee /etc/passwd, don't worry\nEOF", ""),
        ("tee a.md <<EOF\nsee ~/.bashrc\nEOF", ""),
        ("cat <<-EOF > a.md\n\tsee /etc/passwd\n\tEOF\nls", ""),
        ('git commit -m "$(cat <<\'EOF\'\nfix /etc/passwd (it\'s "done")\nEOF\n)"', ""),
        ("cat > a.md <<'EOF'\ntext\nEOF\ncat /etc/passwd", "ask"),
        ("cat > /etc/motd <<'EOF'\ntext\nEOF", "ask"),
        ("cat <<EOF\n$(cat /etc/passwd)\nEOF", "ask"),
        ("cat <<EOF\n`cat /etc/passwd`\nEOF", "ask"),
        ("cat <<'EOF' | python\nopen('/etc/passwd')\nEOF", "ask"),
        ("python - <<'EOF'\nopen('/etc/passwd')\nEOF", "ask"),
        ("grep '/etc/passwd' notes.md", ""),
        ("rg -e /etc/passwd notes.md", ""),
        ("grep -f /etc/words notes.md", "ask"),
        ("sed -n 's|/etc/a|/etc/b|p' notes.md", ""),
        ("sed -e 's|/etc/a|b|' /etc/hosts", "ask"),
        ('grep "$(cat /etc/passwd)" notes.md', "ask"),
        ("echo '/etc/passwd'", "ask"),
    ],
)
def test_text_that_is_only_written_or_searched_for(workspace: Workspace, command: str, decision: str) -> None:
    """Written text and patterns touch nothing; what a program runs or opens does."""
    assert workspace.decision("Bash", {"command": command}) == decision


@pytest.mark.parametrize(
    "command",
    [
        "sed -e 's|^docker info|podman info|' notes.md",
        'grep -E "docker|podman" notes.md',
        r'grep "docker\|podman" notes.md',
        "cat > \"$TMPDIR/para\" <<'EOF'\nPodman is a tool.\npodman info\nEOF",
        "git commit -m 'one\ntmux two'",
    ],
)
def test_program_names_in_text_do_not_count(workspace: Workspace, command: str) -> None:
    """A quoted or written program name runs nothing."""
    assert workspace.report_kinds("Bash", {"command": command}) == []


@pytest.mark.parametrize(
    ("command", "program"),
    [
        ("podman info", "podman"),
        ("bash -c 'podman ps'", "podman"),
        ("sh -c 'podman ps'", "podman"),
        ("eval 'podman ps'", "podman"),
        ("ssh host 'podman ps'", "podman"),
        ("ssh host <<'EOF'\npodman ps\nEOF", "podman"),
        ("echo x | xargs podman rm", "podman"),
        ('echo "$(podman ps)"', "podman"),
        ('echo "`podman ps`"', "podman"),
        ("cat <<EOF\n$(podman ps)\nEOF", "podman"),
        ("bash <<'EOF'\npodman ps\nEOF", "podman"),
        ("python - <<'EOF'\nx = 1\npodman ps\nEOF", "podman"),
        ("sudo podman ps", "sudo"),
    ],
)
def test_programs_that_run_count(workspace: Workspace, command: str, program: str) -> None:
    """Quoting hides nothing from a shell, so it must hide nothing here."""
    assert workspace.report_kinds("Bash", {"command": command}) == [(SYSTEM,)]
    assert program in boundary_rules.reached("Bash", {"command": command}, workspace.repo, workspace.repo).programs


def test_search_on_another_machine_is_not_a_search_of_this_one(workspace: Workspace) -> None:
    """The remote disk is behind `ssh`, which has a kind of its own."""
    assert workspace.decision("Bash", {"command": "ssh host 'find / -name x'"}) == ""


@pytest.mark.parametrize(
    ("tool", "tool_input", "decision"),
    [
        ("Monitor", {"command": "find / -name x"}, "deny"),
        ("Monitor", {"command": "tail -f ~/x.log"}, "ask"),
        ("Edit", {"file_path": "/etc/hosts"}, "ask"),
        ("NotebookEdit", {"notebook_path": "~/a.ipynb"}, "ask"),
        ("Grep", {"pattern": "/etc", "path": "/"}, "deny"),
        ("Grep", {"pattern": "/etc"}, ""),
        ("Glob", {"pattern": "**/*.py"}, ""),
        ("Glob", {"pattern": "**/*.py", "path": "~"}, "deny"),
        ("Glob", {"pattern": "/**/*.py"}, "deny"),
        ("Glob", {"pattern": "/etc/*.conf"}, "ask"),
        ("Read", {"file_path": "/usr/include/stdio.h"}, ""),
        ("WebFetch", {"path": "/etc/hosts"}, ""),
    ],
)
def test_every_tool(workspace: Workspace, tool: str, tool_input: dict, decision: str) -> None:
    """Each guarded tool is checked, and no other."""
    assert workspace.decision(tool, tool_input) == decision


def test_deny_reason_names_the_root_and_the_way_out(workspace: Workspace) -> None:
    """The agent must learn what to do instead, and the report must recognise the refusal."""
    output = workspace.guard("Bash", {"command": "cat /etc/hosts; find ~"})["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    assert output["permissionDecision"] == "deny"
    reason = output["permissionDecisionReason"]
    for expected in (str(workspace.home), str(workspace.repo), "another way", "ask the user"):
        assert expected in reason
    assert boundary_report.TOOL_REFUSAL.search(reason)


def test_ask_reason_lists_five_redacted_paths(workspace: Workspace) -> None:
    """A long list is cut, and says so."""
    names = [FAKE_PAT, "b", "c", "d", "e", "f", "g"]
    command = "cat " + " ".join(f"/etc/{name}" for name in names)
    reason = workspace.guard("Bash", {"command": command})["hookSpecificOutput"]["permissionDecisionReason"]
    assert "ghp_" not in reason
    assert "/etc/e" in reason
    assert "/etc/f" not in reason
    assert "2 more" in reason


def test_errors_are_shown(workspace: Workspace) -> None:
    """A guard that did not run must say so."""
    assert "did not run" in workspace.guard("Bash", None)["systemMessage"]
    assert "did not run" in workspace.guard("Bash", {"command": "ls"}, cwd=5)["systemMessage"]
    workspace.monkeypatch.setattr(sys, "stdin", io.StringIO("nope"))
    assert boundary_guard.main() == 0
    assert "did not run" in json.loads(workspace.capsys.readouterr().out)["systemMessage"]


def test_missing_transcript_falls_back_to_the_payload(workspace: Workspace) -> None:
    """The first call of a session can come before its transcript exists."""
    missing = str(workspace.transcript.parent / "new.jsonl")
    assert workspace.guard("Bash", {"command": "cat src/../x"}, transcript_path=missing) == {}
    assert "hookSpecificOutput" in workspace.guard("Bash", {"command": "cat ../x"}, transcript_path=missing)


def test_project_dir_variable_wins(workspace: Workspace) -> None:
    """Claude Code's own idea of the project comes before the transcript's."""
    workspace.monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(workspace.home / "work"))
    assert workspace.decision("Bash", {"command": "cat ../x"}) == ""


def test_project_behind_a_symlink(workspace: Workspace) -> None:
    """Both spellings of the project count as inside, from any of its folders."""
    link = workspace.home / "link"
    link.symlink_to(workspace.repo)
    for command in ("cat ../x", f"cat {link}/x", f"cat {workspace.repo}/x"):
        reached = boundary_rules.reached("Bash", {"command": command}, link / "src", workspace.repo.resolve())
        assert reached.outside == ()
