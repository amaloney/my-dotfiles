---
name: code/rust/style
description: Rust style router - routes to types, naming, structure, errors, org
invocation: auto
---

# Rust Style Router

Handoff: `next: code/bug`.

**Concept.** Rust style is how the code reads once it compiles: the types it chooses, its names, its layout, its error
handling and where its files go. This router narrows [[code/rust]] to style and holds no rules of its own (A4); each
leaf below owns its rules, and every [[code]] axiom (CD1–CD9) still binds. Load one leaf for a focused task, and every
leaf for a full review.

| Concern   | Skill                    | Rules  | Triggers                                        |
| --------- | ------------------------ | ------ | ----------------------------------------------- |
| Types     | [[code/rust/types]]      | TY     | signatures, borrowing, clone, newtype, generics |
| Naming    | [[code/rust/naming]]     | RN     | variables, constants, conversions, getters      |
| Structure | [[code/rust/structure]]  | RU     | mod, use, pub, layout, line length              |
| Errors    | [[code/rust/errors]]     | ER     | Result, ?, unwrap, panic, thiserror, anyhow     |
| Files     | [[code/rust/org]]        | RO     | config.rs, lib.rs/main.rs, where to put         |
| Lint      | [[code/rust/violations]] | (leaf) | clippy, rustfmt, lint                           |

## Violation detection

"Style violations" means both checks:

1. `cargo fmt --check && cargo clippy --all-targets -- -D warnings`, then [[code/rust/violations]].
2. The review-time gates clippy can't see: the abbreviation grep ([[code/rust/naming]] RN4), and `pub` minimality and
   the sugar gate ([[code/rust/structure]] RU6, RU8).

"Orchestrate" means one agent per clippy lint, plus one for structure ([[code/rust/structure]] and [[code/rust/org]]).

Part of [[code]]: its axioms CD1–CD9 bind this node.
