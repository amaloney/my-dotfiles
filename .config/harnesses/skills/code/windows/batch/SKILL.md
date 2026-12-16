---
name: code/windows/batch
description: Windows batch scripting (.bat/.cmd) and CLI command reference
invocation: auto
extensions: [".bat", ".cmd"]
keywords: ["batch"]
---

# Windows Batch & CLI

Handoff: `next: done`.

**Concept.** Batch is the scripting language every Windows machine has, which is why it bootstraps installers, and its
parser is full of traps: variables expand before a block runs, spaces leak into values, and errors pass silently. A
batch script survives by being explicit about each of those. This node narrows [[code/windows]] to `.bat`/`.cmd` files:
the Windows axioms (WN1–WN7: environment paths, explicit exit, 120-character lines with `^`, re-entry guard) and every
[[code]] axiom (CD1–CD9) still bind.

## Template

`@ECHO OFF`, `SETLOCAL EnableDelayedExpansion`, re-entry guard (WN7), main logic, cleanup, `EXIT /B 0`.

```batch
@ECHO OFF
SETLOCAL EnableDelayedExpansion
IF DEFINED _SCRIPT_RUNNING EXIT /B 0
SET _SCRIPT_RUNNING=1
REM ... body ...
SET _SCRIPT_RUNNING=
EXIT /B 0
```

## Variables and exit codes

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BA1 | **Start with `@ECHO OFF` and `SETLOCAL EnableDelayedExpansion`** | The first two lines of every script |
| BA2 | **Inside `IF` and `FOR` blocks, read variables as `!var!`**: `%var%` expands when the block is parsed, before it runs | No `%var%` set and read inside the same block |
| BA3 | **Assign with quotes, `SET "_var=value"`**, so trailing spaces stay out of the value | Every `SET` with a value is quoted |
| BA4 | **Check `IF DEFINED _var` before using an optional variable** | Every optional variable read has a `DEFINED` check before it |
| BA5 | **Test exit codes exactly: `IF %ERRORLEVEL% EQU 0`**. `IF ERRORLEVEL 1` means 1 *or more* | No bare `IF ERRORLEVEL n` where an exact code is meant |
| BA6 | **Suppress output as `>NUL 2>&1`**, in that order; reversed, stderr still prints | Every redirection puts `>NUL` before `2>&1` |
| BA7 | **End with `EXIT /B 0` or `EXIT /B 1`, never `GOTO :eof`** (narrows WN5) | No script or subroutine ends on `GOTO :eof` |
<!-- prettier-ignore-end -->

| Rule | In                                                 | Out                                                                    | Source |
| ---- | -------------------------------------------------- | ---------------------------------------------------------------------- | ------ |
| BA2  | `FOR %%G IN (*.txt) DO ( SET "n=%%G" & ECHO !n! )` | `ECHO %n%` in the same block: prints the value from before the loop    | U      |
| BA3  | `SET "_dir=C:\Tools"`                              | `SET _dir=C:\Tools ` with a trailing space, so paths built on it break | U      |
| BA5  | `IF %ERRORLEVEL% EQU 0 ECHO ok`                    | `IF ERRORLEVEL 0 ECHO ok`: true for every exit code                    | U      |
| BA6  | `net session >NUL 2>&1`                            | `net session 2>&1 >NUL`: the error still reaches the console           | U      |

## Control flow and quoting

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BA8 | **`start` gets an empty title first: `start "" "app.exe"`**; the first quoted argument is the window title | Every `start` with a quoted program has `""` before it |
| BA9 | **PowerShell is called by full path**: `"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "script.ps1" %*`; installers run with a short PATH (WN4) | Every PowerShell call has the full path and `%*` |
| BA10 | **`FOR` loop variables are uppercase (`%%G`)**, so they don't clash with the `%%~a`–`%%~f` modifiers | No lowercase `%%a`–`%%f` loop variable |
| BA11 | **`ELSE` sits on the same line as the closing `)`** | No line starts with `ELSE` |
| BA12 | **No `GOTO` inside an `IF` block**: it breaks the block. Put the jump before it | No `GOTO` between an `IF (` and its `)` |
| BA13 | **Escape special characters**: `^&` `^\|` `^<` `^>` `^(` `^)`, `%%` for a literal percent, `^^!` under delayed expansion | Every literal special character in an `ECHO` or `SET` is escaped |
<!-- prettier-ignore-end -->

```batch
CALL other.bat                      REM Returns after completion
CALL :label                         REM Subroutine
IF cond ( cmd ) ELSE ( other )      REM ELSE same line as )
FOR /F "usebackq delims=" %%I IN (`cmd`) DO SET VAR=%%I  REM Capture output
```

| Rule | In                                        | Out                                                                                 | Source |
| ---- | ----------------------------------------- | ----------------------------------------------------------------------------------- | ------ |
| BA8  | `start "" "C:\Program Files\App\app.exe"` | `start "C:\Program Files\App\app.exe"`: opens an empty console titled with the path | U      |
| BA9  | The full `powershell.exe` path with `%*`  | `powershell -File setup.ps1`: "not recognized" under the installer's PATH           | L      |
| BA11 | `) ELSE (` on one line                    | `)` then `ELSE (` on the next line: a syntax error                                  | U      |

## Files and debugging

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BA14 | **`RMDIR` takes no wildcards**: loop with `FOR /D` | No `RMDIR` argument contains `*` |
| BA15 | **`RMDIR /S /Q` fails silently, so check the result**: `IF EXIST` afterwards exits non-zero, or the deletion goes to PowerShell, which reports each survivor ([[code/windows/powershell]] PW12) | Every `RMDIR /S /Q` is followed by an `IF EXIST` check |
| BA16 | **Copy with `robocopy`**, the most robust copy command; check its exit code (below 8 is success) | No `xcopy` or `copy` for directory trees |
| BA17 | **Debug first** (CD1): `ECHO VAR=%VAR%` before changing anything | A fix to a variable bug follows an `ECHO` of that variable |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| BA14 | `FOR /D %%D IN (build_*) DO RMDIR /S /Q "%%D"` | `RMDIR /S /Q build_*` | U |
| BA15 | `RMDIR /S /Q "%_dir%"`, then `IF EXIST "%_dir%" EXIT /B 1` | `RMDIR /S /Q "%_dir%"` with nothing after: a locked file leaves the dir, and the script reports success | U |
| BA15 | Conflict with `powershell` PW12, settled: batch may delete if it checks; a deletion that must report survivors goes to PowerShell | `RMDIR` trusted as if it reported failures | U |
<!-- prettier-ignore-end -->

## Reference

Built-in variables: `%USERPROFILE%` `%LOCALAPPDATA%` `%APPDATA%` `%TEMP%` `%PROGRAMDATA%` `%SYSTEMROOT%` `%ERRORLEVEL%`

| Task          | Command                                       |
| ------------- | --------------------------------------------- |
| List users    | `net user`                                    |
| Profile paths | `reg query "HKLM\...\ProfileList"`            |
| Copy          | `robocopy` (BA16)                             |
| Delete dir    | `rmdir /s /q`, then `IF EXIST` (BA15)         |
| Find          | `where`, `findstr` (regex)                    |
| Registry      | `reg query/add/delete`                        |
| Processes     | `tasklist /v`, `taskkill /im name.exe /f`     |
| Services      | `sc query/start/stop`                         |
| Network       | `ipconfig /all`, `netstat -an`, `net use`     |
| Check admin   | `net session >nul 2>&1` then check errorlevel |

WMIC (legacy):

```batch
wmic os get caption,version
wmic process where "name='notepad.exe'" get processid
wmic product where "name='App'" call uninstall /nointeractive
wmic service where "name='Svc'" call startservice
```

Robocopy:

```batch
robocopy src dst /MIR /MT:16 /R:3 /W:5 /LOG:copy.log /NP
REM /MIR=mirror /MT=threads /R=retries /W=wait /NP=no progress
robocopy src dst /E /XD "node_modules" ".git" /XF "*.log"
REM /E=recurse /XD=exclude dirs /XF=exclude files
```

Scheduled tasks:

```batch
schtasks /create /tn "Task" /tr "C:\run.bat" /sc daily /st 03:00 /ru SYSTEM
schtasks /query /tn "Task" /v /fo LIST
schtasks /run /tn "Task"
schtasks /delete /tn "Task" /f
```

Part of [[code]]: its axioms CD1–CD9 bind this node.
