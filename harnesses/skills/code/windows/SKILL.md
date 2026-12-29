---
name: code/windows
description: Windows orchestrator - routes to PowerShell, Batch, or .NET testing agents
invocation: auto
keywords: ["windows"]
---

# Windows Router

Handoff: `next: done`.

**Concept.** Windows work here is scripts and .NET tests that run on machines the author doesn't control: an installer
with a short PATH, a user profile in an unknown place, a second launch while the first is still running. A script states
its assumptions explicitly (full paths, environment variables, explicit exit codes) instead of trusting the machine.
This router narrows [[code]] to Windows: every [[code]] axiom (CD1–CD9) binds every Windows node, and the axioms below
add to them. It holds no node's rules; each node below owns its own.

## Axioms: bind every Windows node

The script axioms (WN3–WN7) bind [[code/windows/powershell]] and [[code/windows/batch]]; .NET test code has no exit
codes or bootstrap.

<!-- prettier-ignore-start -->
| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| WN1 | **Load the node first, don't explore**: match the task to a node in the routing table, and each step runs as a subagent that loads its node before acting: `Agent({ name: "windows-<step>", prompt: "Load [[code/windows/<skill>]] first. <task> + <prev artifact>" })` | U | A subagent that starts by surveying the repo with no node loaded |
| WN2 | **Artifacts pass from step to step**; the router returns after the last step | U | A later step that regenerates what an earlier step produced |
| WN3 | **Paths come from environment variables**, never from a hard-coded profile or drive path (table below) | U | `C:\Users\alice\AppData` written into a script |
| WN4 | **Batch hands off to PowerShell by full path**, forwarding every argument with `%*` ([[code/windows/batch]] BA9) | L | `powershell -File setup.ps1` relying on PATH inside an installer |
| WN5 | **Every script exits explicitly**: `EXIT /B 0`/`1` in Batch, `exit 0`/`1` in PowerShell | U | A script that ends by falling off the last line |
| WN6 | **Lines are at most 120 characters**, broken with the language's continuation (`^` in Batch; backtick or splatting in PowerShell) | U | A 200-character `robocopy` line |
| WN7 | **A script that can be launched twice carries a re-entry guard** keyed on an environment variable, cleared on the way out | U | An installer step that runs twice when the user double-clicks |
<!-- prettier-ignore-end -->

| Variable | Batch           | PowerShell         |
| -------- | --------------- | ------------------ |
| Home     | `%USERPROFILE%` | `$env:USERPROFILE` |
| AppData  | `%APPDATA%`     | `$env:APPDATA`     |
| Temp     | `%TEMP%`        | `$env:TEMP`        |

| Rule | In                                                                                           | Out                                                                              | Source |
| ---- | -------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- | ------ |
| WN1  | "Create installer": a batch subagent loads `batch`, then a PowerShell one loads `powershell` | One agent explores the repo, then writes both files from memory                  | U      |
| WN2  | `setup.ps1`'s step receives `install.bat` and calls it by the name it has                    | The PowerShell step writes its own `install.bat` alongside                       | U      |
| WN3  | `Join-Path $env:APPDATA "MyApp"`                                                             | `"C:\Users\$env:USERNAME\AppData\Roaming\MyApp"`                                 | U      |
| WN5  | `EXIT /B 1` after a failed copy                                                              | The script ends after the copy, so the caller sees the last command's errorlevel | U      |
| WN7  | `IF DEFINED _SCRIPT_RUNNING EXIT /B 0` at the top; cleared at the end                        | No guard: the second launch deletes files the first is still copying             | U      |

## Routing

| Skill                           | Purpose          | Triggers                                |
| ------------------------------- | ---------------- | --------------------------------------- |
| [[code/windows/powershell]]     | Modern scripting | .ps1, JSON/XML, REST, complex logic     |
| [[code/windows/batch]]          | Legacy/universal | .bat/.cmd, simple ops, bootstrap, no PS |
| [[code/windows/dotnet-testing]] | .NET tests       | MSTest, NUnit, xUnit, C#                |

Example pipeline: "Create installer" → batch (`install.bat`) → powershell (`setup.ps1`).

A Windows bug follows [[code/debugging]]; new behavior starts with a failing test ([[code/test-driven-development]]).

Part of [[code]]: its axioms CD1–CD9 bind this node.
