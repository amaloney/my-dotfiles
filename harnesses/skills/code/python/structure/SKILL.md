---
name: code/python/structure
description: Python imports, layout, exceptions, and file organization
invocation: auto
---

# Structure

Handoff: `next: done`.

**Concept.** A Python module is well structured when a reader finds each thing where they expect it, reads a call
without opening the signature, and sees every failure path. Indirection that saves no thought (a wrapper, a relative
import, a scattered constant) is a cost, not a tidy-up. This node narrows [[code]] CD2–CD4 to Python layout, under the
[[code/python]] router. Hooks run `style_gates.py`: `private_rule` flags underscore-prefixed functions and
`wrapper_rule` flags one-line wrappers (suppress with `# style:allow` and a reason). Relative imports aren't
hook-enforced yet, so ST4 is a review gate.

## Layout

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ST1 | **Lines under 120 characters** | No line in the diff reaches 120 |
| ST2 | **One return, at the end**, unless an early return skips expensive work (a DB query, an API call, heavy computation) | Every early return skips named expensive work |
| ST3 | **Strict file order**: imports, the `TYPE_CHECKING` block, module constants, module functions, classes (attributes, then methods) | No section appears above one that comes before it |
| ST4 | **Absolute imports only**, packages included: never `from .` or `from ..`. Run `grep -nE '^\s*from \.' <file>` on every file created or edited; clean output passes | The grep is clean for every touched file |
| ST5 | **One `from __future__ import annotations` style per project**: use it everywhere (forward refs unquoted), or nowhere (forward refs quoted). Scripts with no forward references omit it | All files in the project use the same style |
<!-- prettier-ignore-end -->

Relative imports break when a file runs as a script (`panel serve`, `python file.py`), hide the package boundary from
`grep`, and turn moves and renames into silent breakage. Ruff and isort sort them without complaint.

| Rule | In                                                      | Out                                                                 | Source |
| ---- | ------------------------------------------------------- | ------------------------------------------------------------------- | ------ |
| ST2  | An early return before the DB query when the cache hits | Three early returns for three simple conditions                     | U      |
| ST4  | `from xray.report import build_workbook`                | `from .report import build_workbook`: breaks under `python file.py` | E      |
| ST5  | Every module uses `from __future__ import annotations`  | Half the modules quote `-> "MyClass"`, half import `annotations`    | U      |

## Functions

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ST6 | **No wrapper around a single expression**: before creating a function, ask "is this more than one expression, used more than once?" No to either: don't create it | No new function's body is one expression with one caller |
| ST7 | **Extract only when** the logic is reused 3+ times, the name documents non-obvious intent, or the expression would obscure the calling code | Each extracted function meets one of the three |
| ST8 | **A docstring doesn't rescue sugar**: a dataclass `Attributes:` section that restates the fields is deleted, leaving one line on what the record is. A one-line property earns a docstring only by naming its non-obvious part (a threshold, a clamp, a unit) | No docstring restates names or types the code already shows |
| ST9 | **A method subclasses must implement uses the `_method` / `method` split**: the base's `_method` raises `NotImplementedError`, the public `method` calls it. Prefer this to `@abstractmethod` when the base isn't fully abstract or may wrap the call later | Every must-override method has a public caller and a raising `_` hook |
| ST10 | **Public functions get Google-style docstrings**, written with the signature, with `Args:`, `Returns:` and `Raises:` when it applies. A one-liner only for a trivial helper whose signature says everything | Every public function has `Args:` and `Returns:` |
<!-- prettier-ignore-end -->

```python
class BaseScreen:
    def _validate_prerequisites(self) -> tuple[bool, str]:
        msg = "To be implemented by the inheriting class"
        raise NotImplementedError(msg)

    def validate_prerequisites(self) -> tuple[bool, str]:
        """Check if prerequisites for this screen are met."""
        return self._validate_prerequisites()
```

ST9 keeps the public API stable, gives subclasses one override point, lets the base add logging or caching later without
touching subclasses, and fails loudly when a subclass forgets. The `_` hook is an explicit internal API
([[code/python/naming]] NM6).

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| ST6 | `re.sub(...).lower()` inline at its one call, with a why-comment | `normalize_name()` wrapping one regex, called once: the reader jumps away to learn nothing | U |
| ST6 | `obj.x` used directly | `def get_x(): return obj.x` | U |
| ST7 | Inline at the 2nd use; extracted at the 3rd (DP agrees: [[code/discouraged-patterns]] "Single-use abstractions") | A helper pulled out at its 2nd caller, with a name that adds nothing | U |
| ST8 | `"""One fetched package release."""` on a dataclass | An `Attributes:` block listing `name (str): the name` | U |
| ST8 | A 1-line function with no docstring, inlined | A 13-line docstring on a 1-line function | U |
<!-- prettier-ignore-end -->

## Single source of truth

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ST11 | **Each constant is defined once**: shared by 2+ modules or project-wide goes in `config.py`; used 2+ times in one module goes at the top of that module, after imports; used once is inlined ([[code/discouraged-patterns]] DP4) | `grep` for a constant's name finds one definition, in one of the two places, or none for a value used once |
| ST12 | **`config.py` holds only cross-module constants, settings, type aliases and enums**; shared functions go in `utils.py` | Every `config.py` name is imported by 2+ modules |
| ST13 | **One canonical aggregation class per domain**, named in AGENTS.md. Query the code index before adding a class or constant ([[code/discouraged-patterns]] DP11, DP13) | No two classes aggregate the same domain |
| ST14 | **Path constants are `pathlib.Path`**, composed with `/`, never `str` with `os.path.join` | No path-valued constant is a `str` |
| ST15 | **Fetchers take `cache_dir: Path \| None`**; `None` maps to a source-specific default under the metadata dir. Callers pass nothing for the default; tests pass `tmp_path` | Every fetcher signature has that parameter and default |
<!-- prettier-ignore-end -->

| Rule | In                                                                    | Out                                                                                  | Source |
| ---- | --------------------------------------------------------------------- | ------------------------------------------------------------------------------------ | ------ |
| ST11 | `TIMEOUT_PYPI_REQUEST = 30` in one place, imported where needed       | `TIMEOUT_PYPI_REQUEST = 30` in `utils/pypi.py` and `= 10` in `services/constants.py` | E      |
| ST11 | `timeout=30` inline at its one call (DP4 holds in Python too)         | `DEFAULT_FETCH_TIMEOUT = 30` at the top of the module, used once                     | U      |
| ST13 | `AggregatedMetadata` in `data_models.py`, used everywhere             | `AggregatedMetadata`, an overlapping `PackageMetadata`, and an inline third copy     | E      |
| ST14 | `METADATA_DIR: Path = Path("metadata")`, then `METADATA_DIR / "pypi"` | `METADATA_DIR = "metadata"`, then `os.path.join(METADATA_DIR, "pypi")`               | U      |

## Calls

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ST16 | **Values take keywords**, in constructors and calls alike: summaries, flags, `None`, `[]`. Positional is fine for a self-evident resource path. Leave out arguments equal to their default unless the choice is deliberate | No bare literal value is passed positionally |
| ST17 | **Never guess a parameter name**: read the installed library's signature and prove the keywords bind with `inspect.signature(f).bind(...)`, for new calls and conversions alike | Each new keyword call was checked with `bind()` |
<!-- prettier-ignore-end -->

```python
import inspect
from somelib import SomeClass
inspect.signature(SomeClass.method).bind(None, login=..., file=...)  # TypeError on a wrong name
```

A wrong keyword is a runtime `TypeError` that lint and mocked tests don't catch.

| Rule | In                                                                | Out                                                                            | Source |
| ---- | ----------------------------------------------------------------- | ------------------------------------------------------------------------------ | ------ |
| ST16 | `upload(login, package_name, version, summary=text, public=True)` | `upload(login, package_name, version, text, None, [])`                         | U      |
| ST17 | `bind()` shows the parameter is `file`, not `stream`              | `stream=handle`, copied from the local variable's name: `TypeError` at runtime | E      |

## Exceptions

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ST18 | **Catch the narrowest exception the library exposes**, and log it. Broad `except Exception as error:` only at an aggregator boundary where one source must never sink the whole result. Never bare `except:` or a silent `pass` | Each broad catch sits at an aggregator boundary |
| ST19 | **One result with several failure modes has a single exit**: set it to `None`, catch each failure, then return once | The function has one `return` after its `try` block |
<!-- prettier-ignore-end -->

```python
data = None
try:
    data = fetch(...)
except FileNotFoundError:
    logger.warning(...)
except ValueError as error:
    logger.warning(...)

if data and cache_dir:
    write_cache(...)

return data
```

| Rule | In                                                            | Out                                                                              | Source |
| ---- | ------------------------------------------------------------- | -------------------------------------------------------------------------------- | ------ |
| ST18 | `except requests.RequestException as error:` around the fetch | `except Exception:` there: an `AttributeError` typo is logged as a fetch failure | U      |
| ST18 | `except Exception as error:` in the loop merging five sources | `except: pass`                                                                   | U      |

Comments follow [[code]] CD4. Names: [[code/python/naming]]. Python bug patterns:
[debugging references](../../debugging/references/python.md).

Part of [[code]]: its axioms CD1–CD9 bind this node.
