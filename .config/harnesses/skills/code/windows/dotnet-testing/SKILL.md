---
name: code/windows/dotnet-testing
description: .NET testing - MSTest, NUnit, xUnit patterns
invocation: auto
---

# .NET Testing

Handoff: `next: verify`.

**Concept.** A .NET test suite is written in the idiom of its framework: xUnit, NUnit and MSTest each have their own
lifecycle hooks, data attributes and assertion order, and a test that mixes them reads wrong and can assert backwards.
This node narrows [[code/windows]] to .NET tests: every [[code]] axiom (CD1–CD9) still binds, and
[[code/test-driven-development]] owns the red-green cycle. The Windows script axioms (WN3–WN7) don't apply to test code.

## Framework

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DN1 | **Use the framework the project already uses** (CD2); a new project picks by the table below | No second framework's package is added to a project that has one |
| DN2 | **Setup and teardown use the framework's lifecycle hooks** (table below), not code repeated in each test | No test body repeats the same arrange block as its neighbors |
<!-- prettier-ignore-end -->

| Framework | When                | Trigger                |
| --------- | ------------------- | ---------------------- |
| xUnit     | Modern, DI-friendly | `[Fact]` `[Theory]`    |
| NUnit     | Constraint model    | `[Test]` `Assert.That` |
| MSTest    | VS/legacy           | `[TestMethod]`         |

| xUnit              | NUnit            | MSTest              |
| ------------------ | ---------------- | ------------------- |
| Constructor        | `[SetUp]`        | `[TestInitialize]`  |
| `IDisposable`      | `[TearDown]`     | `[TestCleanup]`     |
| `IClassFixture<T>` | `[OneTimeSetUp]` | `[ClassInitialize]` |

| Rule | In                                                | Out                                                       | Source |
| ---- | ------------------------------------------------- | --------------------------------------------------------- | ------ |
| DN1  | A new test in an NUnit project uses `[Test]`      | `xunit` added beside NUnit because the author prefers it  | U      |
| DN2  | xUnit: the shared client built in the constructor | `var client = new Client(...)` copied into every `[Fact]` | U      |

## Writing tests

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DN3 | **Cases that differ only in data are one parameterized test**: `[Theory]`+`[InlineData]`, `[TestCase]`, or `[DataTestMethod]`+`[DataRow]` | No two test methods differ only in literal values |
| DN4 | **Assertion arguments go in the framework's order**: expected first in xUnit and MSTest, actual first in NUnit's `Assert.That(actual, constraint)` | Every equality assertion matches the order in the table below |
| DN5 | **Expected exceptions use the framework's assertion** (`Assert.Throws<T>`, `Assert.ThrowsException<T>`), never try/catch in the test | No `try` block in a test method |
| DN6 | **Dependencies are mocked through interfaces with Moq**, and the calls that matter are verified with `Times` | Every mocked dependency is an interface; each interaction the test is about has a `Verify` |
<!-- prettier-ignore-end -->

```csharp
// xUnit
[Theory] [InlineData(2,3,5)]
public void Add(int a, int b, int exp) => Assert.Equal(exp, a+b);

// NUnit
[TestCase(2,3,5)]
public void Add(int a, int b, int exp) => Assert.That(a+b, Is.EqualTo(exp));

// MSTest
[DataTestMethod] [DataRow(2,3,5)]
public void Add(int a, int b, int exp) => Assert.AreEqual(exp, a+b);

// Moq
var mock = new Mock<IService>();
mock.Setup(s => s.Get(It.IsAny<int>())).Returns("val");
mock.Verify(s => s.Get(42), Times.Once);
```

| xUnit                    | NUnit                               | MSTest                            |
| ------------------------ | ----------------------------------- | --------------------------------- |
| `Assert.Equal(exp,act)`  | `Assert.That(act, Is.EqualTo(exp))` | `Assert.AreEqual(exp,act)`        |
| `Assert.Throws<T>(()=>)` | `Assert.Throws<T>(()=>)`            | `Assert.ThrowsException<T>(()=>)` |
| `Assert.Contains(s,str)` | `Assert.That(str, Does.Contain(s))` | `StringAssert.Contains(str,s)`    |
| `Assert.Collection(...)` | `Assert.That(c, Has.Member(x))`     | `CollectionAssert.Contains(c,x)`  |

| Rule | In                                                         | Out                                                                         | Source |
| ---- | ---------------------------------------------------------- | --------------------------------------------------------------------------- | ------ |
| DN3  | One `[Theory]` with three `[InlineData]` rows              | `Add_TwoAndThree`, `Add_OneAndOne`, `Add_ZeroAndZero` as separate facts     | U      |
| DN4  | `Assert.Equal(5, Add(2, 3))`                               | `Assert.Equal(Add(2, 3), 5)`: a failure reports expected and actual swapped | U      |
| DN5  | `Assert.Throws<ArgumentException>(() => Parse(""))`        | `try { Parse(""); Assert.Fail(); } catch (ArgumentException) { }`           | U      |
| DN6  | `new Mock<IClock>()` with `Verify(c => c.Now, Times.Once)` | A hand-written `FakeClock` subclass of the concrete `SystemClock`           | U      |

## Running

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DN7 | **Filter while iterating, run everything once at green**: `dotnet test --filter "..."` during red-green, a bare `dotnet test` before reporting green ([[code/test-driven-development]] TD6) | The green report shows an unfiltered `dotnet test` run |
<!-- prettier-ignore-end -->

| Rule | In                                                                                                | Out                                                      | Source |
| ---- | ------------------------------------------------------------------------------------------------- | -------------------------------------------------------- | ------ |
| DN7  | `--filter "FullyQualifiedName~Parser"` while iterating; full run at the end                       | `--filter "Category=Smoke"` reported as "all tests pass" | U      |
| DN7  | Same settlement as [[code/python/testing]] PT1 and [[code/rust/testing]] TR1, recorded in TD6 too | A full `dotnet test` after every edit                    | U      |

```bash
dotnet add package xunit xunit.runner.visualstudio          # xUnit
dotnet add package NUnit NUnit3TestAdapter                  # NUnit
dotnet add package MSTest.TestFramework MSTest.TestAdapter  # MSTest
dotnet add package Moq                                      # Mocking
```

Part of [[code]]: its axioms CD1–CD9 bind this node.
