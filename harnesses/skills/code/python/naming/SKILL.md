---
name: code/python/naming
description: Python naming and underscore conventions
invocation: auto
---

# Naming

Handoff: `next: done`.

**Concept.** A name is right when a reader understands the value without expanding it in their head or looking up where
it came from. Python has no true private, so an underscore hides nothing and only adds noise: `__all__` controls the
public API. This node narrows [[code]] CD3 ("code for humans") to Python names, under the [[code/python]] router.
`style_gates.py` hooks enforce NM1–NM3 and NM5 after every edit (AST checks for naming, private and wrapper); this node
gives the reasons and the exceptions.

## Names

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| NM1 | **No single-letter names**, for any binding: `v`, `s`, `i`, `x` say nothing. Use `item`, `value`, `stripped` | No one-letter binding in the diff |
| NM2 | **No cryptic abbreviations**: spell names out. Established vocabulary is allowed: `args`, `kwargs`, `argv`, `url`, `api`, `id` | Every abbreviation in the diff is on the allowed list |
| NM3 | **Constants start with their category**: `URL_PYPI_API`, not `PYPI_API_URL` | Every module constant's first word names its kind |
| NM4 | **Suppress a finding only with `# naming:allow` or `# style:allow` and a reason** ([[code/hygiene]] HY5) | Each suppression comment carries a reason |
<!-- prettier-ignore-end -->

| Abbreviation | Spelled out                |
| ------------ | -------------------------- |
| `rec`        | `record`                   |
| `req`        | `request` / `http_request` |
| `resp`       | `response`                 |
| `fh`         | `file_handle`              |
| `exc`        | `error`                    |
| `ret`        | `result`                   |
| `hdr`        | `header`                   |
| `buf`        | `buffer`                   |

| Rule | In                       | Out                   | Source |
| ---- | ------------------------ | --------------------- | ------ |
| NM1  | `for item in items:`     | `for i in items:`     | U      |
| NM2  | `for record in records:` | `for rec in records:` | U      |
| NM2  | `def handle(url, args):` | `def handle(u, a):`   | U      |
| NM3  | `URL_PYPI_API`           | `PYPI_API_URL`        | U      |

## Underscores

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| NM5 | **No underscore by default**, for methods, attributes and module functions: a name used only in this file is still public, because hiding it buys nothing | Each `_name` in the diff matches one case in NM6 |
| NM6 | **An underscore only for**: a builtin shadow (`_id`, `_type`), a framework internal, a `@property` backing field, an explicit internal API, or genuinely internal mutable state that breaks if touched from outside | Each `_name` names its NM6 case |
| NM7 | **Refactoring removes reflexive underscores**, except the NM6 cases | No `_name` outside NM6 survives a hygiene pass |
<!-- prettier-ignore-end -->

| Pattern               | Underscore? | Reason                                             |
| --------------------- | ----------- | -------------------------------------------------- |
| `self.layout`         | No          | Instance attribute, normal access                  |
| `self.upload_btn`     | No          | UI widget: an implementation detail, not "private" |
| `self.store`          | No          | Injected dependency                                |
| `def on_click(self):` | No          | Callback, called by the framework                  |
| `def refresh(self):`  | No          | Internal method, but it hides nothing              |
| `self._cache`         | Maybe       | True internal state that breaks if accessed        |

| Rule | In                                                  | Out                                                           | Source |
| ---- | --------------------------------------------------- | ------------------------------------------------------------- | ------ |
| NM5  | `def get_card(self):`                               | `def _get_card(self):`                                        | U      |
| NM6  | `_id` beside a builtin-shadowing `id` field         | `_helper()` at module level, "because only this file uses it" | U      |
| NM6  | `self._cache`, which breaks if written from outside | `self._store`, an injected dependency                         | U      |

Python bug patterns: [debugging references](../../debugging/references/python.md).

Part of [[code]]: its axioms CD1–CD9 bind this node.
