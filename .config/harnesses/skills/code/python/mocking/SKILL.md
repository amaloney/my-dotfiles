---
name: code/python/mocking
description: pytest-mock, patching, and test doubles
invocation: auto
---

# Mocking Patterns

Handoff: `next: done`.

**Concept.** A mock stands in for something the test can't or shouldn't touch (the network, a database, the clock), so
the test checks this code and not the outside world. Every mock is a claim about how that outside thing behaves, so a
test with fewer mocks is a test with fewer unchecked claims. This node narrows [[code]] to test doubles in pytest, and
every [[code]] axiom (CD1–CD9) still binds. Async mocks: [[code/python/async-testing]].

## What to mock

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| MK1 | **Mock only boundaries**: external dependencies (network, database, filesystem, environment), never this code's own internals | Every patch target is outside the module under test's own logic |
| MK2 | **Patch where the name is used, not where it is defined** | Each patch path names the importing module |
| MK3 | **Every mock is asserted on**: the test checks it was called, and with what | No mock without an `assert_called*` or `call_args` check |
| MK4 | **Watch without replacing with a spy** when the real call should still run | No mock re-implements a function only to count its calls |
<!-- prettier-ignore-end -->

| Rule | In                                                                               | Out                                                                               | Source |
| ---- | -------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- | ------ |
| MK1  | `requests.get` patched; the parsing code runs for real                           | The parser patched too, so the test checks only the mock's return value           | U      |
| MK2  | `@patch("myapp.service.api_client")` (where `service` imports it)                | `@patch("myapp.client.api_client")`: `service` keeps its own reference, unpatched | U      |
| MK3  | `mock_get.assert_called_once_with("https://api.example.com/users")`              | The mock configured and never checked: a wrong URL still passes                   | U      |
| MK4  | `mocker.spy(myapp.service, "process")`, then `spy.assert_called_once_with(data)` | A `side_effect` that copies `process`'s body to count calls                       | U      |

## Tools

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| MK5 | **Prefer the `mocker` fixture (pytest-mock)**; `unittest.mock` decorators and context managers only where `mocker` can't reach | New tests use `mocker` unless a reason is stated |
| MK6 | **Environment, working directory and attributes change through `monkeypatch`**, which undoes them after the test | No test sets `os.environ` or calls `os.chdir` directly |
| MK7 | **`MagicMock` only when magic methods (`__len__`, `__iter__`) are needed**; otherwise `Mock` | Each `MagicMock` uses a magic method |
<!-- prettier-ignore-end -->

```python
def test_api_call(mocker):
    mock_get = mocker.patch("myapp.service.requests.get")
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = {"users": []}

    result = get_users()

    mock_get.assert_called_once_with("https://api.example.com/users")
    assert result == []

def test_env_var(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key")
    assert os.environ["API_KEY"] == "test-key"

def test_chdir(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert Path.cwd() == tmp_path

mock = MagicMock()
mock.__len__.return_value = 5
mock.__iter__.return_value = iter([1, 2, 3])
```

Return values and side effects:

```python
mock.return_value = "fixed"
mock.side_effect = ValueError("boom")  # raises
mock.side_effect = [1, 2, 3]           # sequential returns
mock.side_effect = lambda x: x * 2     # computed
```

Assertions: `assert_called()`, `assert_called_once()`, `assert_called_with(arg1, key=val)`,
`assert_called_once_with(arg1)`, `assert_not_called()`, `assert_any_call(arg1)`; inspect with `call_count`, `call_args`
(last call) and `call_args_list` (all calls).

| Rule | In                                          | Out                                                               | Source |
| ---- | ------------------------------------------- | ----------------------------------------------------------------- | ------ |
| MK5  | `mocker.patch("myapp.service.database")`    | Three stacked `@patch` decorators with arguments in reverse order | U      |
| MK6  | `monkeypatch.setenv("API_KEY", "test-key")` | `os.environ["API_KEY"] = "test-key"`: leaks into every later test | U      |
| MK7  | `MagicMock()` to fake `len(mock)`           | `MagicMock()` everywhere, hiding a typo'd attribute as a new mock | U      |

Related: [[code/python/testing]] [[code/python/conftest]] [[code/debugging]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
