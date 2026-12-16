---
name: code/bash-shell
description: Gotchas, patterns, and best practices for POSIX/bash shell scripts (.sh)
invocation: auto
extensions: [".sh", ".bash"]
keywords: ["bash", "shell script", "posix"]
---

# Bash/POSIX Shell

Handoff: `next: done`.

**Concept.** A shell script fails safely: it stops at the first error instead of carrying on with bad state, and every
value keeps its exact bytes, spaces and empties included, from where it is read to where it is used. Most shell bugs are
a word split or a swallowed exit code. This node narrows [[code]] to POSIX and bash scripts, and every [[code]] axiom
(CD1–CD9) still binds. A failing script follows [[code/debugging]]; quoting and injection review starts at
[[code/security]] (SE7).

## Script setup

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BS1 | **Strict mode in every script, CI included**: `set -o errexit -o nounset -o pipefail` | The line follows the shebang in every `.sh` file |
| BS2 | **Shebang `#!/usr/bin/env bash`** for bash scripts | Line 1 of every bash script |
| BS3 | **Lines are at most 120 characters**; long pipelines and commands break with `\` | No line exceeds 120 columns |
| BS4 | **Flags are spelled out** where the tool has a long form | `curl --silent --fail`, not `curl -sf` |
| BS5 | **Check required tools up front**: `command -v git &>/dev/null \|\| exit 1` | Every non-builtin the script needs is checked before first use |
| BS6 | **Temporary files are cleaned up by a trap**: `temp=$(mktemp); trap 'rm -f "$temp"' EXIT` | Every `mktemp` has a matching `trap ... EXIT` |
<!-- prettier-ignore-end -->

Boilerplate: [references/template.md](references/template.md).

| Rule | In                                                                     | Out                                                                   | Source |
| ---- | ---------------------------------------------------------------------- | --------------------------------------------------------------------- | ------ |
| BS1  | A CI step script starting with `set -o errexit -o nounset -o pipefail` | The same script without it: a failed `curl` and the step still passes | U      |
| BS4  | `curl --silent --fail "$url"`                                          | `curl -sf "$url"`                                                     | U      |
| BS6  | `trap 'rm -f "$temp"' EXIT` right after `mktemp`                       | `rm -f "$temp"` at the end, skipped when `errexit` stops the script   | U      |

## Quoting and tests

Quoting is the first source of shell bugs.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BS7 | **Quote every expansion**: `"$file"`, `"$(cmd)"`; arrays as `"${files[@]}"` to keep element boundaries | No unquoted `$var` outside `[[ ]]` |
| BS8 | **Tests: `[[ ]]` in bash, `[ ]` with quoted operands in POSIX sh** | No `[ $var = ... ]` with an unquoted operand |
| BS9 | **`cd` can fail**: `cd "$dir" \|\| exit 1` | Every `cd` has a failure branch (or runs under `errexit`) |
<!-- prettier-ignore-end -->

```bash
rm "$file"
cd "$dir" || exit 1
for f in "${files[@]}"; do
if [[ $var == "value" ]]; then   # bash
if [ "$var" = "value" ]; then    # POSIX
```

| Rule | In                                               | Out                                                                    | Source |
| ---- | ------------------------------------------------ | ---------------------------------------------------------------------- | ------ |
| BS7  | `rm "$file"`                                     | `rm $file`: a file named `my notes.txt` becomes two arguments          | U      |
| BS8  | bash: `[[ $var == "value" ]]`                    | bash: `[ $var == "value" ]`: an empty `$var` is a syntax error         | U      |
| BS8  | POSIX sh: `[ "$var" = "value" ]`                 | POSIX sh: `[[ $var == "value" ]]`: `[[` doesn't exist in `dash`        | U      |
| BS9  | `cd "$build_dir" \|\| exit 1`, then `rm -rf ./*` | `cd $build_dir; rm -rf ./*`: a failed `cd` deletes the wrong directory | U      |

## Loops, commands and functions

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BS10 | **Iterate files with a glob, never `$(ls)`**; guard the no-match case with `[[ -e "$f" ]] \|\| continue` or `shopt -s nullglob` | No `for f in $(ls ...)` |
| BS11 | **Read lines with `while IFS= read -r line`, fed by `< "$file"`**; a pipe into the loop runs it in a subshell, so its variables don't survive | No variable set inside a piped `while` is read after the loop |
| BS12 | **Capture an exit code immediately**: `output=$(command); exit_code=$?` with nothing between | No command separates a command from its `$?` read |
| BS13 | **Functions use `local` variables and return data on stdout**; `return` carries only the status | Every function variable is `local`; no data passed through `return` |
| BS14 | **Redirect order matters**: `command > file 2>&1` sends both streams to the file | No `2>&1 > file` where both streams are meant for the file |
| BS15 | **Quote the here-doc delimiter (`<< 'EOF'`) when the body must not expand** | Each here-doc with `$` in its body has a deliberate delimiter choice |
<!-- prettier-ignore-end -->

```bash
for f in *; do [[ -e "$f" ]] || continue; done
while IFS= read -r line; do echo "$line"; done < "$file"
output=$(command); exit_code=$?
myfunc() { local r="val"; echo "$r"; return 0; }
command > file 2>&1
cat << 'EOF'
```

| Rule | In                                                                 | Out                                                                            | Source |
| ---- | ------------------------------------------------------------------ | ------------------------------------------------------------------------------ | ------ |
| BS10 | `for f in *.log; do [[ -e "$f" ]] \|\| continue; ...`              | `for f in $(ls *.log)`: names with spaces split, and no match loops on `*.log` | U      |
| BS11 | `count=0; while IFS= read -r line; do ((count++)); done < "$file"` | `cat "$file" \| while read line; do ((count++)); done`: `count` is 0 after     | U      |
| BS14 | `make > build.log 2>&1`                                            | `make 2>&1 > build.log`: errors still go to the terminal                       | U      |

## Tools and CI

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BS16 | **`rg` over `grep`, `fd` over `find`, `jq` for JSON** (`rg -P` for PCRE, `-U` for multiline) | No JSON parsed with `grep`/`sed`; new searches use `rg`/`fd` |
| BS17 | **CI reports through the runner**: errors as `::error file=<f>,line=<n>::<msg>`, steps grouped, values for later steps appended to `$GITHUB_ENV` | Each CI failure names its file and line in an annotation |
<!-- prettier-ignore-end -->

```bash
[[ -n "${CI:-}" ]] && echo "::group::Step"
echo "::error file=f.sh,line=10::msg"
echo "VAR=value" >> "$GITHUB_ENV"
```

| Rule | In                                                     | Out                                                           | Source |
| ---- | ------------------------------------------------------ | ------------------------------------------------------------- | ------ |
| BS16 | `jq -r '.version' package.json`                        | `grep '"version"' package.json \| sed 's/.*: "//'`            | U      |
| BS17 | `echo "::error file=deploy.sh,line=42::missing TOKEN"` | `echo "error: missing TOKEN"`: the runner shows no annotation | U      |

## Scratch work

Scratch work isn't a shell rule; the owners decide where it goes:

- Ad-hoc code is a file in `.harness/scripts/<task>.py`, run from there, never `python -c` ([[code]] CD5).
- Fetched web pages are captured into `.harness/research/` with chat-provenance `save_source.py` (AGENTS.md).

This node used to send scripts to `.scratch/<task>/` and pages to `.scratch/research/`, which widened CD5 and the
capture rule, so it now links to both owners instead.

## References

| Reference                                                  | Contents                                     |
| ---------------------------------------------------------- | -------------------------------------------- |
| [references/variables.md](references/variables.md)         | Variables & expansion, arrays, POSIX vs Bash |
| [references/jq.md](references/jq.md)                       | jq JSON patterns                             |
| [references/processes.md](references/processes.md)         | xargs/parallel, process/signals              |
| [references/text-and-http.md](references/text-and-http.md) | curl, awk/sed                                |
| [references/template.md](references/template.md)           | Script boilerplate template                  |

Part of [[code]]: its axioms CD1–CD9 bind this node.
