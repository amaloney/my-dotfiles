---
name: code/python/testing
description: Pytest patterns and commands
invocation: auto
---

# Pytest Core

Handoff: `next: verify`.

**Concept.** A pytest test is a small plain function whose failure says exactly what broke. Pytest supplies the output
(assertion rewriting), the lifecycle (fixtures) and the selection (paths, `-k`, markers), so tests lean on it rather
than rebuilding those by hand. This node narrows [[code]] to writing and running pytest tests, and every [[code]] axiom
(CD1–CD9) still binds. Test-first order is [[code/test-driven-development]]'s.

## Running

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PT1 | **Run the narrowest target while iterating**: a file, `::test_func` or `-k`, usually with `-x`. The full suite runs once, at verify green ([[code/test-driven-development]] TD6) | No mid-iteration run is a bare `pytest tests/` |
| PT2 | **Tests mirror the source tree**: `src/foo/bar.py` → `tests/foo/test_bar.py` | Every test file sits at the mirrored path of the module it tests |
<!-- prettier-ignore-end -->

| Flag          | Purpose                 |
| ------------- | ----------------------- |
| `-x`          | Stop on first failure   |
| `--lf`        | Rerun last failed       |
| `-k "expr"`   | Match by keyword        |
| `-m "marker"` | Match by marker         |
| `-v`          | Verbose output          |
| `--tb=short`  | Short traceback         |
| `-n auto`     | Parallel (pytest-xdist) |
| `--cov=src`   | Coverage (pytest-cov)   |

Debug: `breakpoint()`, `pytest --pdb`, `pytest -s`.

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| PT1 | `pytest tests/foo/test_bar.py -x` while fixing; full suite at the end | `pytest tests/` after every edit: slow, and the output buries the one failure | U |
| PT1 | Conflict with TD6 settled: narrow while iterating, full suite once at green; recorded in both nodes | The full suite skipped at the end because PT1 said "never `tests/`" | U |
| PT2 | `src/foo/bar.py` tested in `tests/foo/test_bar.py` | Its tests in `tests/test_misc.py` | U |
<!-- prettier-ignore-end -->

## Writing tests

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PT3 | **Plain `assert`**, never `self.assertEqual()`: pytest rewrites the assert to show both values | No `unittest` assertion methods in pytest tests |
| PT4 | **Exceptions with `pytest.raises(..., match=...)`**, floats with `pytest.approx` | No `try/except` with `assert False`; no `==` on computed floats |
| PT5 | **Setup and shared state live in fixtures**, with `yield` for cleanup; never `__init__` or module globals ([[code/python/conftest]]) | No test class defines `__init__`; no test mutates a module global |
| PT6 | **Small, focused tests**: one behavior each | Each test's name states one behavior |
| PT7 | **Cases that differ only in data use `parametrize` with `ids=`** | No copy-pasted tests that differ only in literals |
| PT8 | **Every skip or xfail has a `reason=`**, and custom markers are registered in `pyproject.toml` | No bare `skip`; no unregistered marker warning |
<!-- prettier-ignore-end -->

```python
def test_exception():
    with pytest.raises(ValueError, match="invalid"):
        int("not_a_number")

@pytest.mark.parametrize("input,expected", [
    ("hello", 5), ("", 0), ("pytest", 6),
], ids=["normal", "empty", "keyword"])
def test_string_length(input, expected):
    assert len(input) == expected

@pytest.mark.skipif(sys.platform == "win32", reason="Unix only")
def test_unix_permissions(): ...

@pytest.mark.xfail(reason="Known bug #123")
def test_known_bug(): ...
```

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
markers = [
    "slow: marks test as slow",
    "integration: integration tests",
]
addopts = "-v --tb=short"
filterwarnings = ["ignore::DeprecationWarning"]
```

| Rule | In                                                              | Out                                                      | Source |
| ---- | --------------------------------------------------------------- | -------------------------------------------------------- | ------ |
| PT3  | `assert Calculator().add(2, 3) == 5`                            | `self.assertEqual(Calculator().add(2, 3), 5)`            | U      |
| PT4  | `assert 0.1 + 0.2 == pytest.approx(0.3)`                        | `assert 0.1 + 0.2 == 0.3`: fails on float rounding       | U      |
| PT5  | A `yield` fixture that creates and removes a temp DB            | The DB created in `TestStore.__init__` and never removed | U      |
| PT7  | One parametrized test with `ids=["normal", "empty", "keyword"]` | Three tests differing only in the input string           | U      |
| PT8  | `@pytest.mark.xfail(reason="Known bug #123")`                   | `@pytest.mark.skip` with no reason, forgotten for a year | U      |

Related: [[code/python/conftest]] [[code/python/mocking]] [[code/python/property-testing]] [[code/python/test-gen]]
[[code/test-driven-development]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
