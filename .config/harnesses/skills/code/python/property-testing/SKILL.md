---
name: code/python/property-testing
description: Hypothesis property-based tests
invocation: auto
---

# Property-Based Testing (Hypothesis)

Handoff: `next: done`.

**Concept.** A property test states something that holds for every input and lets Hypothesis search for an input where
it doesn't, then shrinks that input to the smallest failing case. Its value is the property: a weak or circular one
passes every input and proves nothing. This node narrows [[code]] to property tests in Python, and every [[code]] axiom
(CD1–CD9) still binds. Rust has its own node, [[code/rust/property-testing]].

## Choosing the property

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PP1 | **Find the algebraic shape** (table below) before writing the test | Each property test names its shape |
| PP2 | **Assert the strongest property the code supports**: no crash → type preserved → invariant → idempotence → roundtrip or oracle | No weaker property where a stronger one holds |
| PP3 | **Never restate the implementation**: the assertion must not recompute the answer the way the code does | No assertion repeats the function's formula |
| PP4 | **A shrunk counterexample is investigated before anything changes**: wrong property, ambiguous spec or real bug | Each counterexample's cause is stated before the fix |
<!-- prettier-ignore-end -->

| Property       | Formula                  | Where it applies                     |
| -------------- | ------------------------ | ------------------------------------ |
| Roundtrip      | `decode(encode(x)) == x` | Serialization, conversion pairs      |
| Inverse        | `f(g(x)) == x`           | encrypt/decrypt, compress/decompress |
| Oracle         | `new(x) == reference(x)` | Optimization, refactor, reimplement  |
| Idempotence    | `f(f(x)) == f(x)`        | Normalization, formatting, sorting   |
| Invariant      | Holds before and after   | Any transformation, state machine    |
| Easy to verify | `is_sorted(sort(x))`     | Complex algo with cheap checker      |
| Commutativity  | `f(a, b) == f(b, a)`     | Binary and set operations            |
| Identity       | `f(x, e) == x`           | Operations with neutral element      |

```python
@given(st.text())
def test_roundtrip(s):
    assert decode(encode(s)) == s

@given(st.integers(), st.integers())
def test_add_commutative(a, b):
    assert add(a, b) == add(b, a)

@given(st.lists(st.integers()))
def test_sort_idempotent(xs):
    assert sorted(sorted(xs)) == sorted(xs)
```

| Rule | In                                                             | Out                                                            | Source |
| ---- | -------------------------------------------------------------- | -------------------------------------------------------------- | ------ |
| PP2  | `decode(encode(s)) == s` for a codec                           | Only "doesn't raise" for the same codec                        | U      |
| PP3  | `add(a, b) == add(b, a)`                                       | `assert add(a, b) == a + b`: a tautology when `add` is `a + b` | U      |
| PP4  | Shrunk `""` fails: the spec never said what empty means; asked | The property weakened until `""` passes                        | U      |
| PP4  | `assert True` replaced by the roundtrip it was standing in for | `assert True` left in, the test always green                   | U      |

## Strategies

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PP5 | **Full ranges by default**; narrow a strategy only for a stated constraint of the input domain | Every bound on a strategy has a reason |
| PP6 | **Constraints go into the strategy, not `assume()`**: heavy filtering makes the test vacuous | No `assume` with a complex predicate; `.filter` or `@st.composite` instead |
| PP7 | **Edge cases are inside the strategy** (empty, zero, unicode, NaN where allowed), not tested by hand beside it | The strategy can generate the empty and boundary values |
| PP8 | **Example counts come from a settings profile** (`dev`, `ci`) loaded in `conftest.py`, not per test | `max_examples` is set per test only with a reason (a slow property) |
<!-- prettier-ignore-end -->

| Strategy                       | Generates                   |
| ------------------------------ | --------------------------- |
| `st.integers()`                | ints (unbounded)            |
| `st.integers(min_value=0)`     | non-negative ints           |
| `st.floats(allow_nan=False)`   | floats without NaN          |
| `st.text()`                    | unicode strings             |
| `st.text(alphabet="abc")`      | strings from alphabet       |
| `st.binary()`                  | bytes                       |
| `st.booleans()`                | True/False                  |
| `st.none()`                    | None                        |
| `st.lists(st.X())`             | lists of X                  |
| `st.lists(st.X(), min_size=1)` | non-empty lists             |
| `st.dictionaries(st.X, st.Y)`  | dicts                       |
| `st.tuples(st.X(), st.Y())`    | fixed-length tuples         |
| `st.one_of(st.X(), st.Y())`    | union                       |
| `st.sampled_from([a, b, c])`   | pick from list              |
| `st.builds(MyClass, st.X())`   | construct objects           |
| `st.from_type(MyType)`         | infer from type annotations |

```python
@st.composite
def valid_user(draw):
    name = draw(st.text(min_size=1, max_size=50))
    age = draw(st.integers(min_value=0, max_value=150))
    return User(name=name, age=age)

@given(st.integers().filter(lambda n: n > 0))
def test_positive(n):
    assert sqrt(n) >= 0

# conftest.py
settings.register_profile("ci", max_examples=1000)
settings.register_profile("dev", max_examples=100)
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "dev"))
```

| Rule | In                                            | Out                                                                | Source |
| ---- | --------------------------------------------- | ------------------------------------------------------------------ | ------ |
| PP5  | `st.integers()` for a function taking any int | `st.integers(0, 10)` "to keep it fast": overflow never generated   | U      |
| PP6  | `valid_user()` built with `@st.composite`     | `assume(user.is_valid())` on random users: most examples discarded | U      |
| PP8  | `HYPOTHESIS_PROFILE=ci` in CI, `dev` locally  | `@settings(max_examples=1000)` pasted onto every test              | U      |

Related: [[code/python/testing]] [[code/python/conftest]] [[code/debugging]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
