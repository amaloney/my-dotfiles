"""Skeleton insertion: which definitions get one, and module/package skeletons."""

import ast
import json
import stat
import textwrap
from pathlib import Path

from docblocks import PLACEHOLDER, fill_docblocks, needs_docblock


def fake_helper(tmp_path: Path) -> tuple[str, Path]:
    """A stand-in for vim-doge-helper that logs the lines it was asked about.

    Args:
        tmp_path: Directory for the script and its log.

    Returns:
        tuple[str, Path]: Helper executable path and the log of requested lines.
    """
    log = tmp_path / "requested-lines.txt"
    helper = tmp_path / "vim-doge-helper"
    docblock = json.dumps({"docblock": ['"""[TODO:description]."""']})
    helper.write_text(
        f'#!/bin/sh\nwhile [ "$1" != "--line" ]; do shift; done\necho "$2" >> {log}\necho \'{docblock}\'\n'
    )
    helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
    return str(helper), log


def test_private_and_init_are_selected_other_dunders_are_not() -> None:
    """Only dunders other than `__init__` stay exempt."""
    source = """
    class Point:
        def __init__(self):
            pass

        def __repr__(self):
            return ""

        def _norm(self):
            return 0
    """
    assert [node.name for node in needs_docblock(ast.parse(textwrap.dedent(source)))] == ["Point", "__init__", "_norm"]


def test_nested_definitions_are_selected() -> None:
    """Functions and classes defined inside a function are walked too."""
    source = """
    def outer():
        \"\"\"Hold nested definitions.\"\"\"

        def inner():
            pass

        class Local:
            def method(self):
                pass
    """
    assert [node.name for node in needs_docblock(ast.parse(textwrap.dedent(source)))] == ["inner", "Local", "method"]


def test_nested_function_skeleton_is_requested_by_line(tmp_path: Path) -> None:
    """The helper is asked about each nested def by its own line number."""
    helper, log = fake_helper(tmp_path)
    path = tmp_path / "tool.py"
    path.write_text('"""Tool."""\n\n\ndef outer():\n    def inner():\n        pass\n')
    assert fill_docblocks(path, helper) == 2
    assert log.read_text().split() == ["4", "5"]
    ast.parse(path.read_text())


def test_module_skeleton_goes_below_shebang_with_placeholder(tmp_path: Path) -> None:
    """A module without a docstring gets a summary line plus a placeholder."""
    helper, _ = fake_helper(tmp_path)
    path = tmp_path / "tool.py"
    path.write_text("#!/usr/bin/env python3\nVALUE = 1\n")
    assert fill_docblocks(path, helper) == 1
    lines = path.read_text().splitlines()
    assert lines[0] == "#!/usr/bin/env python3"
    docstring = ast.get_docstring(ast.parse(path.read_text()))
    assert docstring is not None
    summary, _, body = docstring.partition("\n\n")
    assert "\n" not in summary and "tool" in summary
    assert PLACEHOLDER in body


def test_empty_package_init_gets_package_skeleton(tmp_path: Path) -> None:
    """Empty `__init__.py` files get a skeleton naming the package."""
    helper, _ = fake_helper(tmp_path)
    path = tmp_path / "shapes" / "__init__.py"
    path.parent.mkdir()
    path.write_text("")
    assert fill_docblocks(path, helper) == 1
    docstring = ast.get_docstring(ast.parse(path.read_text()))
    assert docstring is not None
    assert docstring.startswith("Package `shapes`")
    assert PLACEHOLDER in docstring


def test_namespace_package_dir_gets_no_init(tmp_path: Path) -> None:
    """Skeleton insertion never creates `__init__.py`."""
    helper, _ = fake_helper(tmp_path)
    (tmp_path / "shapes").mkdir()
    (tmp_path / "shapes" / "__init__.py").write_text('"""Shapes."""\n')
    path = tmp_path / "shapes" / "solids" / "cube.py"
    path.parent.mkdir()
    path.write_text('"""Cube."""\n')
    assert fill_docblocks(path, helper) == 0
    assert not (path.parent / "__init__.py").exists()
