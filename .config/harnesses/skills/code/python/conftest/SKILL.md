---
name: code/python/conftest
description: Pytest shared fixtures and scope
invocation: auto
---

# Conftest Patterns

Handoff: `next: done`.

**Concept.** A fixture gives each test the state it needs and takes it away afterwards, so no test depends on what ran
before it. `conftest.py` files share fixtures down the directory tree: root `conftest.py` → `tests/conftest.py` →
`tests/unit/` | `tests/integration/`, with parent fixtures visible to children. This node narrows [[code]] to shared
fixtures and their scope, and every [[code]] axiom (CD1–CD9) still binds.

## Placement and scope

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CF1 | **A fixture lives in the nearest `conftest.py` shared by every test that uses it**; one file's fixture stays in that file | No fixture in a parent `conftest.py` is used by a single test file |
| CF2 | **Scope is `function` unless setup is expensive**; a wider scope holds only state no test mutates | Every non-`function` scope is justified by cost, and its object is read-only in tests |
| CF3 | **Cleanup follows `yield`**, so it runs even when the test fails | No teardown code lives at the end of a test body |
| CF4 | **Temporary files come from `tmp_path` or `tmp_path_factory`**, never a fixed path | No fixture writes to a hard-coded path |
<!-- prettier-ignore-end -->

| Scope      | Lifecycle           | Use case                |
| ---------- | ------------------- | ----------------------- |
| `function` | Each test (default) | Isolated state          |
| `class`    | Each test class     | Shared class setup      |
| `module`   | Each test file      | Expensive per-file init |
| `package`  | Each test directory | Shared package resource |
| `session`  | Entire test run     | DB connection, server   |

```python
# tests/conftest.py
@pytest.fixture(scope="session")
def app():
    app = create_app(testing=True)
    yield app

@pytest.fixture(scope="function")
def db_session(app):
    with app.app_context():
        db.create_all()
        yield db.session
        db.session.rollback()
        db.drop_all()

@pytest.fixture
def config_file(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("debug: true")
    return cfg

@pytest.fixture(scope="session")
def shared_cache(tmp_path_factory):
    return tmp_path_factory.mktemp("cache")
```

| Rule | In                                                                               | Out                                                                          | Source |
| ---- | -------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------ |
| CF2  | `app` at session scope (slow to build, never mutated); `db_session` per function | A session-scoped `state = {}` that tests append to: order-dependent failures | U      |
| CF3  | `db.session.rollback()` and `db.drop_all()` after `yield`                        | The same cleanup at the end of each test, skipped when an assert fails       | U      |
| CF4  | `tmp_path / "config.yaml"`                                                       | `Path("/tmp/config.yaml")`: parallel runs (`-n auto`) collide                | U      |

## Fixture shapes

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CF5 | **A test needing several instances gets a factory fixture** that records what it made and cleans all of it up | No test builds and deletes objects by hand around a fixture |
| CF6 | **`autouse` only for state every test in its scope must have reset** (global state, logging) | Each `autouse` fixture names the shared state it resets |
| CF7 | **Running the same tests against several backends uses a parametrized fixture** (`params=`), not duplicated tests | No two tests differ only in which backend they build |
| CF8 | **A fixture that varies by test reads `request`** (`request.node`, markers), instead of being copied per variant | No near-duplicate fixtures differ only by a marker's presence |
| CF9 | **A `yield` fixture is annotated `Iterator[T]`** ([[code/hygiene]] HY8) | Every generator fixture's annotation is an iterator type |
<!-- prettier-ignore-end -->

```python
@pytest.fixture
def make_user():
    created = []
    def _make(name="test", email=None):
        user = User(name=name, email=email or f"{name}@test.com")
        created.append(user)
        return user
    yield _make
    for u in created:
        u.delete()

@pytest.fixture(autouse=True)
def reset_state():
    State.reset()
    yield
    State.cleanup()

@pytest.fixture(params=["sqlite", "postgres"])
def db(request):
    if request.param == "sqlite":
        return SQLiteDB()
    return PostgresDB()

@pytest.fixture
def resource(request):
    if request.node.get_closest_marker("slow"):
        return HeavyResource()
    return LightResource()
```

| Rule | In                                                                 | Out                                                                      | Source |
| ---- | ------------------------------------------------------------------ | ------------------------------------------------------------------------ | ------ |
| CF5  | `make_user("alice")`, `make_user("bob")`, both deleted at teardown | Two fixtures `user_alice` and `user_bob`, each with its own cleanup      | U      |
| CF6  | `autouse` resetting `State` that every test touches                | `autouse` starting a server most tests never use: every test pays for it | U      |
| CF7  | `test_query(db)` runs once per param                               | `test_query_sqlite` and `test_query_postgres` with identical bodies      | U      |

Related: [[code/python/testing]] [[code/python/mocking]] [[code/python/property-testing]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
