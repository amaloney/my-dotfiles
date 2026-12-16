---
name: code/cli-verification
description: Verify CLI tool flags before completing tasks that add new options
invocation: auto
keywords: ["cli", "flags", "options", "winget", "installer", "package manager", "command line"]
---

# CLI Verification

Handoff: `next: verify`.

**Concept.** A command-line flag is a claim about someone else's tool, and its name and valid values vary by tool,
version and platform. A guessed flag fails silently or does the wrong thing, so every flag a change adds is checked
against the tool itself before the task is done. This node narrows [[code]] to changes that add or modify CLI flags or
options; it is CD9 ("evidence before claims") applied to flags, and every [[code]] axiom still binds.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CV1 | **Check every unfamiliar flag with the tool's own help** before using it (commands below); never from memory | The result shows the help output that contains the flag |
| CV2 | **Check package-specific values against the package's manifest** (`winget show`, `brew info`, the table below) | Each package-specific value is quoted from the manifest output |
| CV3 | **Check the allowed values, not only the flag name** | The help or manifest line listing the allowed values is cited |
| CV4 | **Note the target platform and version** when a flag is platform- or version-sensitive | The result names the platform and tool version checked |
| CV5 | **A new or changed option gets a test that exercises it** ([[code/test-driven-development]]) | The diff adds a test that passes the option |
<!-- prettier-ignore-end -->

| Shell      | Help commands                                                                           |
| ---------- | --------------------------------------------------------------------------------------- |
| Bash/POSIX | `<tool> --help`, `<tool> <subcommand> --help`, `man <tool>`, `tldr <tool>`              |
| PowerShell | `Get-Help <Cmdlet> -Full`, `Get-Command <Cmdlet> -Syntax`, `<tool> --help`, `<tool> /?` |
| Batch/CMD  | `<tool> /?`, `<tool> --help`, `help <command>`                                          |

| Manager | List available options                          |
| ------- | ----------------------------------------------- |
| winget  | `winget show --id <pkg>` (shows installer type) |
| apt     | `apt show <pkg>`, `apt-cache policy <pkg>`      |
| brew    | `brew info <pkg>`, `brew options <pkg>`         |
| conda   | `conda search <pkg> --info`                     |
| choco   | `choco info <pkg>`                              |
| scoop   | `scoop info <pkg>`                              |

Winget installer types: run `winget show --id <pkg>` and read `Installer Type:`. Valid types are msix, msi, wix, exe,
zip, inno, nullsoft and burn.

| Rule | In                                                                              | Out                                                                  | Source |
| ---- | ------------------------------------------------------------------------------- | -------------------------------------------------------------------- | ------ |
| CV1  | `git worktree add --help` checked before using `--orphan`                       | `--orphan` written from memory, failing on the installed git version | U      |
| CV2  | `winget show --id <pkg>` reads `Installer Type: wix`, so `--installer-type wix` | `--installer-type msi` assumed, because the download is a `.msi`     | E      |
| CV3  | `--format` values read from `--help`: `json`, `text`                            | `--format yaml`: the flag exists, the value doesn't                  | U      |
| CV4  | "Checked on PowerShell 7.4; `-Parallel` doesn't exist in 5.1"                   | `ForEach-Object -Parallel` shipped to a machine running 5.1          | U      |
| CV5  | A test that runs the CLI with `--dry-run` and asserts nothing is written        | `--dry-run` added with no test, while the write path ignores it      | U      |

Source E for CV2: the winget `msi`/`wix` case this node was written from.

Part of [[code]]: its axioms CD1–CD9 bind this node.
