"""Docstring coverage rules: which definitions, modules and packages must carry a docstring."""

import textwrap
from pathlib import Path

from docstring_check import check_file, describe_issue


def write_module(path: Path, source: str) -> Path:
    """Write dedented source so tests read like the file they create.

    Args:
        path: Destination file; parent directories are created.
        source: Python source, indented to match the test.

    Returns:
        Path: The written file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source))
    return path


def test_private_function_without_docstring_is_reported(tmp_path: Path) -> None:
    """Underscore names used to be exempt; now they need a docstring like any other."""
    path = write_module(
        tmp_path / "tool.py",
        '''
        """Tool."""


        def _helper() -> None:
            pass
        ''',
    )
    assert {issue["name"] for issue in check_file(str(path)) if issue["issue"] == "missing"} == {"_helper"}


def test_private_function_with_parameters_needs_args_section(tmp_path: Path) -> None:
    """Private names get the full Google-style check, not only the presence check."""
    path = write_module(
        tmp_path / "tool.py",
        '''
        """Tool."""


        def _scale(value: int) -> int:
            """Double it."""
            return value * 2
        ''',
    )
    assert [issue["issue"] for issue in check_file(str(path))] == ["incomplete"]


def test_dunder_methods_other_than_init_stay_exempt(tmp_path: Path) -> None:
    """`__repr__` and friends document themselves; `__init__` does not."""
    path = write_module(
        tmp_path / "tool.py",
        '''
        """Tool."""


        class Point:
            """A point."""

            def __init__(self) -> None:
                pass

            def __repr__(self) -> str:
                return "Point()"
        ''',
    )
    assert {issue["name"] for issue in check_file(str(path)) if issue["issue"] == "missing"} == {"__init__"}


def test_class_without_docstring_is_reported(tmp_path: Path) -> None:
    """Classes were never checked before; they must be now."""
    path = write_module(
        tmp_path / "tool.py",
        '''
        """Tool."""


        class Point:
            pass
        ''',
    )
    issues = check_file(str(path))
    assert [(issue["name"], issue["kind"], issue["issue"]) for issue in issues] == [("Point", "class", "missing")]


def test_nested_function_and_class_are_reported(tmp_path: Path) -> None:
    """Definitions inside a function are walked like top-level ones."""
    path = write_module(
        tmp_path / "tool.py",
        '''
        """Tool."""


        def outer() -> None:
            """Hold nested definitions."""

            def inner() -> None:
                pass

            class Local:
                pass
        ''',
    )
    assert {issue["name"] for issue in check_file(str(path)) if issue["issue"] == "missing"} == {"inner", "Local"}


def test_module_without_docstring_is_reported(tmp_path: Path) -> None:
    """Every `.py` file needs a module docstring, reported at line 1."""
    path = write_module(tmp_path / "tool.py", "VALUE = 1\n")
    issues = check_file(str(path))
    assert [(issue["line"], issue["name"], issue["kind"]) for issue in issues] == [(1, "tool", "module")]


def test_empty_package_init_needs_package_docstring(tmp_path: Path) -> None:
    """An empty `__init__.py` is still the package's only place for a docstring."""
    path = write_module(tmp_path / "shapes" / "__init__.py", "")
    issues = check_file(str(path))
    assert [(issue["name"], issue["kind"], issue["issue"]) for issue in issues] == [("shapes", "package", "missing")]


def test_namespace_subpackage_is_reported_not_created(tmp_path: Path) -> None:
    """A dir without `__init__.py` inside a regular package is a namespace package."""
    write_module(tmp_path / "shapes" / "__init__.py", '"""Shapes."""\n')
    path = write_module(tmp_path / "shapes" / "solids" / "cube.py", '"""Cube."""\n')
    issues = check_file(str(path))
    assert [(issue["name"], issue["kind"], issue["issue"]) for issue in issues] == [("solids", "package", "namespace")]
    assert not (tmp_path / "shapes" / "solids" / "__init__.py").exists()


def test_script_directory_is_not_a_namespace_package(tmp_path: Path) -> None:
    """A loose folder of scripts outside any package is not reported."""
    path = write_module(tmp_path / "scripts" / "run.py", '"""Run."""\n')
    assert check_file(str(path)) == []


def test_test_functions_and_fixtures_keep_presence_only_check(tmp_path: Path) -> None:
    """Tests and fixtures need a docstring but no Args/Returns sections."""
    path = write_module(
        tmp_path / "test_tool.py",
        '''
        """Tests for tool."""

        import pytest


        @pytest.fixture
        def sample(tmp_path):
            """A sample."""
            return tmp_path


        def test_sample(sample):
            """It works."""
            assert sample
        ''',
    )
    assert check_file(str(path)) == []


def test_describe_issue_names_the_kind(tmp_path: Path) -> None:
    """Hook output says what kind of thing lacks a docstring."""
    path = write_module(tmp_path / "shapes" / "__init__.py", "")
    [issue] = check_file(str(path))
    assert describe_issue(str(path), issue) == f"{path}:1: package `shapes` has no docstring"
