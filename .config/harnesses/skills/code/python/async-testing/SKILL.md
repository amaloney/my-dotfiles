---
name: code/python/async-testing
description: pytest-asyncio fixtures and concurrent async tests
invocation: auto
---

# Async Testing (pytest-asyncio)

Handoff: `next: done`.

**Concept.** An async test runs inside the test runner's event loop, so everything it touches has to cooperate with that
loop: fixtures, mocks, waits and timeouts. Anything that blocks the loop or runs its own loop hides the concurrency bugs
the test exists to catch. This node narrows [[code]] to testing async Python with pytest-asyncio, and every [[code]]
axiom (CD1–CD9) still binds. Install `pytest-asyncio` through [[conda]].

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| AS1 | **The runner owns the event loop**: `asyncio_mode = "auto"` or `@pytest.mark.asyncio` per test; never `asyncio.run()` in a test | No test body calls `asyncio.run()` |
| AS2 | **Never block the loop**: `await asyncio.sleep()`, never `time.sleep()` | No `time.sleep` in async tests or fixtures |
| AS3 | **Async resources come from async fixtures** with `yield` and awaited cleanup | No sync fixture creates an awaitable resource |
| AS4 | **Async callees are mocked with `AsyncMock`** and checked with `assert_awaited*` or `await_count`, not `assert_called*` | Every mocked coroutine is an `AsyncMock` with an await assertion |
| AS5 | **A test that can hang has a timeout** (`@pytest.mark.timeout`, pytest-timeout) | Every test awaiting I/O or a long operation carries a timeout |
| AS6 | **Cancellation is tested by cancelling a real task** and expecting `CancelledError` | Cancellation paths have a test that calls `task.cancel()` |
<!-- prettier-ignore-end -->

```python
@pytest.fixture
async def async_client():
    async with AsyncClient(app=app, base_url="http://test") as client:
        yield client

@pytest.fixture(scope="session")
async def db_pool():
    pool = await asyncpg.create_pool("postgresql://localhost/test")
    yield pool
    await pool.close()

@pytest.mark.asyncio
async def test_concurrent_requests():
    results = await asyncio.gather(
        fetch("/api/users"),
        fetch("/api/products"),
        fetch("/api/orders"),
    )
    assert all(r.status == 200 for r in results)

@pytest.mark.asyncio
async def test_multiple_awaits(mocker):
    mock_fetch = mocker.patch("myapp.api.fetch", new_callable=AsyncMock)
    mock_fetch.side_effect = [{"id": 1}, {"id": 2}]
    await fetch_user(1)
    await fetch_user(2)
    assert mock_fetch.await_count == 2

@pytest.mark.asyncio
@pytest.mark.timeout(5)
async def test_with_timeout():
    await long_running_operation()

@pytest.mark.asyncio
async def test_cancellation():
    task = asyncio.create_task(slow_operation())
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
```

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| AS1 | `@pytest.mark.asyncio async def test_...: await fetch_data()` | `def test_...: asyncio.run(fetch_data())`: a second loop, fixtures don't apply | U |
| AS2 | `await asyncio.sleep(0.1)` before cancelling | `time.sleep(0.1)`: the task never gets to run | U |
| AS3 | `async def db_pool()` yielding the pool, `await pool.close()` after | A sync fixture returning an un-awaited `create_pool(...)` coroutine | U |
| AS4 | `patch(..., new_callable=AsyncMock)` and `mock.assert_awaited_once()` | `MagicMock` for an async call: `await` fails, or `assert_called_once` passes on a never-awaited call | U |
| AS5 | `@pytest.mark.timeout(5)` on the long operation | No timeout: a deadlock hangs CI until the job is killed | U |
<!-- prettier-ignore-end -->

Waiting on a condition rather than a fixed delay:
[references/condition-based-waiting.md](../../debugging/references/condition-based-waiting.md).

Related: [[code/python/testing]] [[code/python/mocking]] [[code/python/conftest]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
