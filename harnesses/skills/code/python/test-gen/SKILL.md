---
name: code/python/test-gen
description: Generate Python unit, integration, and regression tests
invocation: manual
---

# Test Generator

Handoff: `next: verify`.

**Concept.** Generating tests for existing code is a fan-out: find what is untested, sort each function by the kind of
test it needs, and give each kind to an agent that loads only that kind's nodes and writes only to that kind's
directory. This node narrows [[code]] to generating tests in bulk, and every [[code]] axiom (CD1–CD9) still binds. New
behavior is not this node's job: it is test-first, in [[code/test-driven-development]].

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TG1 | **Analyze before generating**: list the untested functions as `file:func:type_needed:shape`, where shape is `unit`, `mock` or `property` (roundtrip or invariant) | The analysis list exists before any test is written |
| TG2 | **One test type per directory** (table below), so parallel agents never write the same file | Each agent's output lands only in its type's directory |
| TG3 | **Each agent loads only the nodes for its test type** (table below) | Each agent prompt names exactly its type's nodes |
| TG4 | **Algebraic shapes get property tests; external dependencies get mock tests**, each from its own agent | Every `property` and `mock` shape from TG1 has tests from the matching agent |
| TG5 | **Verify the generated suite together**: `pytest tests/ -x` once all agents finish ([[code/python/testing]] PT1: the full run comes at the end) | The full run's output is in the result |
<!-- prettier-ignore-end -->

| Type        | Dir                  | Focus                                | Load                         |
| ----------- | -------------------- | ------------------------------------ | ---------------------------- |
| unit        | `tests/unit/`        | Single func, mocked deps, hypothesis | testing + conftest           |
| integration | `tests/integration/` | Component interactions, real deps    | testing + conftest + mocking |
| regression  | `tests/regression/`  | Bug reproductions                    | testing + conftest           |
| property    | (with unit)          | Roundtrip, invariant                 | property-testing + testing   |

Prompts:

```
Agent({ prompt: "List untested functions. Return file:func:type_needed:shape" })
Agent({ prompt: "Load [[code/python/testing]] + [[code/python/conftest]]. Gen <type> tests for <list>. Output tests/<type>/" })
Agent({ prompt: "Load [[code/python/property-testing]]. Gen property tests for <roundtrip/invariant funcs>" })
Agent({ prompt: "Load [[code/python/mocking]]. Gen tests for <funcs with external deps>" })
```

| Rule | In                                                                    | Out                                                                   | Source |
| ---- | --------------------------------------------------------------------- | --------------------------------------------------------------------- | ------ |
| TG1  | `src/io.py:parse_row:unit:property` in the list before generating     | Agents told "write tests for src/" with no list                       | U      |
| TG2  | Unit agent writes `tests/unit/`, regression agent `tests/regression/` | Two agents both writing `tests/test_io.py`, one overwriting the other | U      |
| TG4  | `encode`/`decode` pair goes to the property agent as a roundtrip      | The same pair tested with three hand-picked examples                  | U      |
| TG5  | `pytest tests/ -x` after all agents, output pasted                    | Each agent's own file passing, reported as "suite green"              | U      |

Related: [[code/python/testing]] [[code/python/conftest]] [[code/python/mocking]] [[code/python/property-testing]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
