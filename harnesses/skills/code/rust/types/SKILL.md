---
name: code/rust/types
description: Rust signature rules - borrowing, ownership, newtypes, Option, impl Trait vs dyn
invocation: auto
---

# Types and Signatures

Handoff: `next: done`.

**Concept.** The compiler enforces that annotations are consistent; it can't tell whether they are the right ones. A
good signature takes the most general borrow it can use, returns one shape for success and one for failure, and gives
values with different meanings different types, so a mistake becomes a compile error. This node narrows [[code/rust]] to
choosing types, and every [[code]] axiom (CD1–CD9) still binds.

## Parameters and returns

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TY1 | **Parameters borrow the most general form** (table below); take ownership only when the value is stored | No `&String`, `&Vec<T>` or `&PathBuf` parameter; no `&T` cloned inside to store |
| TY2 | **Paths are `PathBuf` / `&Path`, never `String`**, in parameters, returns and constants ([[code/rust/org]] RO5) | No path-valued `String` or `&str` in a signature |
| TY3 | **One return shape**: fallible is `Result<T, E>`, absent-but-valid is `Option<T>`. Never a sentinel (`-1`, `""`, an empty `Vec` meaning "failed"), never `Option` meaning "failed" ([[code/rust/errors]]) | No function signals failure through a value of its success type or through `None` |
| TY4 | **Return owned values** (`String`, `Vec<T>`) unless returning a view into `self` (`&str` tied to `&self`) | Each borrowed return borrows from `self` |
| TY5 | **A tuple return has at most two fields**, both always produced (`(data, rate_limit)`); past two, name it with a struct | No tuple return with three or more fields |
<!-- prettier-ignore-end -->

| Input            | Use                                   | Avoid                                         |
| ---------------- | ------------------------------------- | --------------------------------------------- |
| String input     | `&str`                                | `&String`, `String` (unless storing)          |
| Slice input      | `&[T]`                                | `&Vec<T>`                                     |
| Path input       | `&Path` or `impl AsRef<Path>`         | `&str`, `&PathBuf`                            |
| Taking ownership | `T` / `impl Into<String>` when stored | `&T` then `.clone()` inside                   |
| Callbacks        | `impl Fn(T) -> U`                     | `Box<dyn Fn>` (unless stored heterogeneously) |

| Rule | In                                                          | Out                                                           | Source |
| ---- | ----------------------------------------------------------- | ------------------------------------------------------------- | ------ |
| TY1  | `fn count_words(text: &str) -> usize`                       | `fn count_words(text: &String) -> usize`                      | U      |
| TY2  | `fn cache_path(root: &Path) -> PathBuf`                     | `fn cache_path(root: &str) -> String`                         | U      |
| TY3  | `fn find_user(id: UserId) -> Result<Option<User>, DbError>` | `fn find_user(id: u64) -> Option<User>`, `None` on a DB error | U      |
| TY5  | `struct Page { items, rate_limit, next_cursor }`            | `-> (Vec<Item>, RateLimit, Option<String>)`                   | U      |

## Newtypes and clones

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TY6 | **Values with the same primitive and different meanings get distinct newtypes** (`struct UserId(u64);`, `struct OrderId(u64);`), deriving only what's needed, with no `impl Deref` to the inner type | No two parameters of one function share a primitive type and differ in meaning |
| TY7 | **No `.clone()` to satisfy the borrow checker**: restructure ownership first (borrow, split the borrow, move, `std::mem::take`). Allowed: `Copy`-cheap types, `Arc`/`Rc` handles written `Arc::clone(&handle)`, and genuinely needing two owners | Each `.clone()` falls in an allowed case |
<!-- prettier-ignore-end -->

| Rule | In                                                                    | Out                                                                   | Source |
| ---- | --------------------------------------------------------------------- | --------------------------------------------------------------------- | ------ |
| TY6  | `fn ship(order: OrderId, user: UserId)`: swapped args fail to compile | `fn ship(order: u64, user: u64)`: swapped args compile and ship wrong | U      |
| TY6  | `#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]` on `UserId`      | `impl Deref<Target = u64> for UserId`, which erases the distinction   | U      |
| TY7  | `let items = std::mem::take(&mut self.items);`                        | `let items = self.items.clone();` only to end a borrow                | U      |
| TY7  | `let handle = Arc::clone(&shared);`                                   | `let handle = shared.clone();` on an `Arc`, hiding that it's cheap    | U      |

## Generics, traits and lifetimes

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TY8 | **Static dispatch by default**: `impl Trait` or generics for one concrete type per call site; `Box<dyn Trait>` for heterogeneous collections and plugin registries, or a public API where monomorphization cost matters | Each `dyn` is one of those cases |
| TY9 | **No trait with a single implementor "for testability"**: that is the sugar gate at type level ([[code/rust/structure]] RU7) | Every trait has two or more implementors, or a stated external reason |
| TY10 | **Elide lifetimes wherever the compiler allows**. A named lifetime needs a reason a reader can see (two inputs, one output tied to one); a struct holds references only when the borrow is short-lived and measured | Each named lifetime relates an output to a specific input |
<!-- prettier-ignore-end -->

| Rule | In                                                      | Out                                                            | Source |
| ---- | ------------------------------------------------------- | -------------------------------------------------------------- | ------ |
| TY8  | `fn render(widget: &impl Widget)`                       | `fn render(widget: &dyn Widget)` with one concrete widget type | U      |
| TY9  | A concrete `HttpFetcher`, tested against a local server | `trait Fetcher` with one impl, added only to mock it           | U      |
| TY10 | `fn first_word(text: &str) -> &str`                     | `fn first_word<'a>(text: &'a str) -> &'a str`                  | U      |

[[code/rust/naming]] [debugging: Rust](../../debugging/references/rust.md)

Part of [[code]]: its axioms CD1–CD9 bind this node.
