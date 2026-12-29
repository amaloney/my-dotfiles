"""Tests for code-index-refresh.sh, the hook wrapper: when it starts `code-index refresh` and when it exits early."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "code-index-refresh.sh"
DAY_SECONDS = 24 * 60 * 60


@pytest.fixture
def dotfiles(tmp_path: Path) -> Path:
    """A dotfiles checkout holding the script and a stand-in `code-index` that records its arguments."""
    root = tmp_path / "dotfiles"
    scripts = root / ".config" / "harnesses" / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SCRIPT, scripts)
    command = root / ".conda" / "dev" / "bin" / "code-index"
    command.parent.mkdir(parents=True)
    command.write_text(f'#!/usr/bin/env bash\necho "$@" >> "{tmp_path}/calls"\n')
    command.chmod(0o755)
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Another git repo, with a subfolder and no `.conda/dev` of its own."""
    root = tmp_path / "other"
    (root / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)  # noqa: S603, S607 - fixed argv
    return root


def run_hook(dotfiles: Path, folder: Path, *arguments: str) -> subprocess.CompletedProcess:
    """Run the wrapper from a folder, as a hook does.

    Args:
        dotfiles: Checkout holding the script.
        folder: Working directory.
        arguments: Arguments, such as the path the Kilo plugin passes.

    Returns:
        The finished process.
    """
    script = dotfiles / ".config" / "harnesses" / "scripts" / SCRIPT.name
    return subprocess.run([str(script), *arguments], cwd=folder, capture_output=True, text=True, check=False)  # noqa: S603


def recorded_calls(dotfiles: Path) -> list[str]:
    """Read what the stand-in recorded.

    Args:
        dotfiles: Checkout holding the stand-in.

    Returns:
        Arguments of every `code-index` call so far, one line each.
    """
    calls = dotfiles.parent / "calls"
    return calls.read_text().splitlines() if calls.exists() else []


def write_graph(repo: Path, age_days: float) -> None:
    """Give the repo an index graph.

    Args:
        repo: Repository root.
        age_days: Days since the graph was last built.
    """
    graph = repo / ".harness" / "code-index" / "code_graph.db"
    graph.parent.mkdir(parents=True)
    graph.touch()
    built = time.time() - age_days * DAY_SECONDS
    os.utime(graph, (built, built))


def test_missing_index_is_refreshed_once_from_a_subfolder(dotfiles: Path, repo: Path) -> None:
    """The repo root is passed, and edits in the next ten minutes do not start the slow command again."""
    first = run_hook(dotfiles, repo / "src")
    second = run_hook(dotfiles, repo)

    assert (first.returncode, second.returncode) == (0, 0)
    assert recorded_calls(dotfiles) == [f"refresh --repo {repo}"]


def test_path_argument_names_the_repo(dotfiles: Path, repo: Path, tmp_path: Path) -> None:
    """The Kilo plugin passes the folder instead of starting in it."""
    run_hook(dotfiles, tmp_path, str(repo))

    assert recorded_calls(dotfiles) == [f"refresh --repo {repo}"]


@pytest.mark.parametrize(("age_days", "refreshes"), [(6.9, 0), (7.1, 1)])
def test_only_a_graph_older_than_a_week_is_refreshed(
    age_days: float, refreshes: int, dotfiles: Path, repo: Path
) -> None:
    """The week matches STALE_AFTER_SECONDS in code_index.refresh."""
    write_graph(repo, age_days)

    run_hook(dotfiles, repo)

    assert len(recorded_calls(dotfiles)) == refreshes


def test_outside_git_nothing_runs(dotfiles: Path, tmp_path: Path) -> None:
    """A stray `.harness/` must not appear in an ordinary folder."""
    folder = tmp_path / "plain"
    folder.mkdir()

    assert run_hook(dotfiles, folder).returncode == 0
    assert recorded_calls(dotfiles) == []
    assert list(folder.iterdir()) == []


def test_missing_package_says_how_to_install_it_without_failing(dotfiles: Path, repo: Path) -> None:
    """`make env` leaves the package out, and a session must still start."""
    (dotfiles / ".conda" / "dev" / "bin" / "code-index").unlink()

    result = run_hook(dotfiles, repo)

    assert result.returncode == 0
    assert f"make -C {dotfiles} code-index-package" in result.stdout


def test_a_failing_refresh_does_not_fail_the_hook(dotfiles: Path, repo: Path) -> None:
    """The failure is reported in one line."""
    (dotfiles / ".conda" / "dev" / "bin" / "code-index").write_text("#!/usr/bin/env bash\nexit 3\n")

    result = run_hook(dotfiles, repo)

    assert result.returncode == 0
    assert "failed" in result.stdout
