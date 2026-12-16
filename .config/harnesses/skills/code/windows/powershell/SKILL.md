---
name: code/windows/powershell
description: Gotchas, patterns, and best practices for Windows PowerShell (.ps1) scripts
invocation: auto
extensions: [".ps1", ".psm1", ".psd1"]
keywords: ["powershell"]
---

# Windows PowerShell

Handoff: `next: done`.

**Concept.** A PowerShell script is correct when it stops on the first error and says so, reads the same way to the next
person, and stays fast on the paths that run thousands of times. PowerShell's defaults work against all three: errors
continue, aliases hide what runs, and the pipeline is slow. This node narrows [[code/windows]] to `.ps1`/`.psm1` files:
the Windows axioms (WN1–WN7: environment paths, explicit exit, 120-character lines with backtick or splatting, re-entry
guard) and every [[code]] axiom (CD1–CD9) still bind.

## Template

`#Requires -Version 5.1`, param block, `$ErrorActionPreference = "Stop"`, re-entry guard (WN7), try/catch/finally,
explicit exit (WN5).

```powershell
if ($env:_SCRIPT_RUNNING) { return }
$env:_SCRIPT_RUNNING = "1"
try { <# body #> } finally { $env:_SCRIPT_RUNNING = $null }
```

## Errors and exit

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PW1 | **`$ErrorActionPreference = "Stop"`** at the top, so a failing cmdlet stops the script | The line is in every script |
| PW2 | **A caught error reports and exits non-zero**: `catch { Write-Error "Failed: $_"; exit 1 }` | No `catch` block ends without `exit 1`, `throw` or a stated reason |
| PW3 | **Read the right status**: `$LASTEXITCODE` after an external program, `$?` after a cmdlet | Every external call's result is checked through `$LASTEXITCODE` |
<!-- prettier-ignore-end -->

```powershell
$LASTEXITCODE   # From external programs
$?              # Boolean from cmdlets
try { cmd -ErrorAction Stop } catch { Write-Error "Failed: $_"; exit 1 }
```

| Rule | In                                                                          | Out                                                                          | Source |
| ---- | --------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------ |
| PW1  | `$ErrorActionPreference = "Stop"`, then `Copy-Item` fails: the script stops | No preference set: the copy fails, the script carries on and reports success | U      |
| PW3  | `& git fetch; if ($LASTEXITCODE -ne 0) { exit 1 }`                          | `& git fetch; if (-not $?) { ... }`, trusting `$?` for an external program   | U      |

## Readability

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PW4 | **Full cmdlet and parameter names**, no aliases | No `gci`, `%`, `?` or abbreviated parameter in a script |
| PW5 | **Control-flow blocks use multi-line braces.** Single-line is allowed only for `continue`/`break` loop guards and inline conditional assignment | No `if (...) { return }` on one line |
| PW6 | **Don't align `=`** in consecutive assignments or hashtables | No run of spaces before `=` |
| PW7 | **Quote by intent**: double quotes interpolate, single quotes are literal, `"$($obj.prop)"` for properties | No `"$obj.prop"` inside a double-quoted string |
<!-- prettier-ignore-end -->

```powershell
# In
if (-not $selection) {
    return
}
foreach ($item in $items) {
    if (-not $item.IsValid) { continue }
    # main logic
}
$idx = if ($found -ge 0) { $found } else { 0 }

# Out
if (-not $selection) { return }
$displayName   = $entry.Value
$folderName    = $entry.Key
```

| Rule | In                                  | Out                                                        | Source |
| ---- | ----------------------------------- | ---------------------------------------------------------- | ------ |
| PW4  | `Get-ChildItem -Path $dir -Recurse` | `gci $dir -r`                                              | U      |
| PW6  | `$path = $item.Path` with one space | `$path          = $item.Path`, aligned with the line above | U      |
| PW7  | `"Size: $($file.Length)"`           | `"Size: $file.Length"`: prints the object, then `.Length`  | U      |

## Correctness

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PW8 | **`$null` goes on the left: `$null -eq $a`**. With an array on the left, `-eq` filters and returns matches, not a boolean | Every `$null` comparison has `$null` first |
| PW9 | **Suppress output with `$null = cmd`**, not `\| Out-Null` | No `\| Out-Null` |
| PW10 | **Call a path with spaces through `&`**: `& "C:\Program Files\app.exe" arg1`; `Start-Process -Wait` to block, `-Verb RunAs` to elevate | Every quoted program path is preceded by `&` or `Start-Process` |
| PW11 | **Escape quotes before interpolating into a `-Command` string**: double ASCII `'` and its typographic variants with a single-quoted .NET regex (narrows [[code/security]] SE7) | No value reaches a `-Command` string unescaped |
| PW12 | **Delete with PowerShell, not Batch `RMDIR /Q /S`**, which fails silently; try/catch each item and report the survivors | Every deletion loop collects and reports items it couldn't delete |
| PW13 | **`$env:VAR` lasts for the session only**; persistence goes through `[Environment]::SetEnvironmentVariable(..., "User")` | Every variable meant to persist uses `SetEnvironmentVariable` |
| PW14 | **Dot-sourcing needs a space**: `. $hook`; child scopes copy parent variables, so writes meant for the script use `$script:x` | No `.$hook`; shared state uses `$script:` |
| PW15 | **A module exports explicitly** with `Export-ModuleMember`; helpers stay private | Every `.psm1` has an `Export-ModuleMember` line |
<!-- prettier-ignore-end -->

```powershell
# PW11: single-quoted pattern so \u escapes reach .NET (PS 5.1 doesn't parse \u in double quotes);
# encoding-independent, since PS 5.1 reads BOM-less UTF-8 as ANSI
$quotePattern = '[''‘’‚‛]'
$safeValue = $userInput -replace $quotePattern, '$0$0'
Start-Process powershell.exe -ArgumentList @('-Command', "Write-Host '$safeValue'")

$data = Get-Content f.json | ConvertFrom-Json
$json = $obj | ConvertTo-Json -Depth 10
$full = Join-Path $env:USERPROFILE ".config"
```

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| PW8 | `if ($null -eq $list)` | `if ($list -eq $null)`: returns the null elements, so a list with one `$null` is "true" | U |
| PW11 | `O’Brien` escaped to `O’’Brien` before `-Command` | Only ASCII `'` escaped: a typographic quote ends the string | U |
| PW12 | Per-item `try { Remove-Item ... } catch { $survivors += $path }`, then the survivors listed | `RMDIR /Q /S` from Batch, reporting success over locked files | U |
| PW12 | Conflict with `batch` BA15, settled: Batch may delete if it checks with `IF EXIST`; a deletion that must report survivors comes here | Either node read as banning the other's deletion outright | U |
<!-- prettier-ignore-end -->

## Performance

Apply these on hot paths: loops over many items, or scripts run often.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PW16 | **A regex used repeatedly is compiled once at script scope**: `[regex]::new(..., 'Compiled')`. A regex used once stays inline ([[code/discouraged-patterns]] DP4) | No `-match` with a literal pattern inside a loop |
| PW17 | **.NET methods over cmdlets on hot paths** (table below) | No `Get-Content -Raw` or `Test-Path` inside a hot loop |
| PW18 | **`foreach` statement over `ForEach-Object`**, and indexed comparison over joining arrays to strings | No pipeline `ForEach-Object` in a hot loop |
| PW19 | **Expensive objects (COM) are created once and cached** at script scope | No `New-Object -ComObject` inside a function called per item |
| PW20 | **String methods over regex for simple checks**: `StartsWith`, `EndsWith`, `Contains` | No `-match '^literal'` where `StartsWith` would do |
| PW21 | **No `$list += $x` on large lists**: it copies the array each time (O(n)); use a `List` or `ArrayList` | No `+=` on an array inside a loop over many items |
<!-- prettier-ignore-end -->

```powershell
$script:myRegex = [regex]::new('^prefix-(\d+)$', 'Compiled')
$match = $script:myRegex.Match($input)

$script:wshell = $null
function Get-ShortcutTarget($lnkPath) {
    if ($null -eq $script:wshell) {
        $script:wshell = New-Object -ComObject WScript.Shell
    }
    $script:wshell.CreateShortcut($lnkPath).TargetPath
}
```

Measured in pwsh 7.5:

| Cmdlet                        | .NET alternative                        | Speedup |
| ----------------------------- | --------------------------------------- | ------- |
| `Get-Content $f -Raw`         | `[IO.File]::ReadAllText($f)`            | ~25x    |
| `Get-Date`                    | `[datetime]::Now`                       | ~6x     |
| `Split-Path $p -Parent`       | `[IO.Path]::GetDirectoryName($p)`       | ~3x     |
| `Split-Path $p -Leaf`         | `[IO.Path]::GetFileName($p)`            | ~3x     |
| `Set-Content $f $text`        | `[IO.File]::WriteAllText($f, $text)`    | ~10x    |
| `Remove-Item $f`              | `[IO.File]::Delete($f)`                 | ~5x     |
| `Test-Path $f`                | `[IO.File]::Exists($f)`                 | ~4x     |
| `Test-Path $d -PathType Cont` | `[IO.Directory]::Exists($d)`            | ~4x     |
| `Get-ChildItem $d`            | `[IO.Directory]::GetFiles($d, '*.ext')` | ~8x     |
| `Join-Path $a $b`             | `[IO.Path]::Combine($a, $b)`            | ~3x     |

| Rule | In                                                      | Out                                                         | Source |
| ---- | ------------------------------------------------------- | ----------------------------------------------------------- | ------ |
| PW16 | A pattern used inside a 10,000-item loop, compiled once | The same pattern pulled to script scope when it's used once | U      |
| PW18 | `for ($i = 0; $i -lt $a.Count; $i++)`, comparing items  | `($a -join '\|') -ne ($b -join '\|')` to compare two arrays | U      |
| PW20 | `$name.EndsWith('.txt')`                                | `$name -match '\.txt$'`                                     | U      |

## Testing without Windows

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PW22 | **Without a Windows machine, check syntax in a container** with the PowerShell parser. Windows Forms and GUI scripts still need Windows, and Linux containers run pwsh 7.x, not 5.1 | A script changed without Windows access has a parser run in the result, and says which version ran |
<!-- prettier-ignore-end -->

```bash
docker run --rm -v "$(pwd):/scripts:ro" mcr.microsoft.com/dotnet/sdk:9.0 pwsh -NoProfile -Command '
$null = [System.Management.Automation.Language.Parser]::ParseFile(
    "/scripts/myscript.ps1", [ref]$null, [ref]$errors)
if ($errors) { $errors | ForEach-Object { Write-Error $_.Message }; exit 1 }
Write-Output "Syntax OK"
'
docker run -it mcr.microsoft.com/powershell:latest pwsh                     # standalone
docker run -it mcr.microsoft.com/windows/servercore:ltsc2022 powershell     # 5.1, Windows containers only
```

| Rule | In                                                        | Out                                                           | Source |
| ---- | --------------------------------------------------------- | ------------------------------------------------------------- | ------ |
| PW22 | "Syntax OK under pwsh 7.x; 5.1 not checked" in the result | "Tested" for a 5.1 script that only ran under pwsh 7 on Linux | L      |

## Reference

Common paths: `$env:USERPROFILE` `$env:APPDATA` `$env:LOCALAPPDATA` `$env:TEMP` `$PSScriptRoot`

```powershell
# Environment
$env:VAR = "value"                                         # Session
$env:VAR = $null                                           # Remove
[Environment]::SetEnvironmentVariable("VAR","val","User")  # Persistent

# Modules
function Public-Func { "exported" }
function Private-Helper { "internal" }
Export-ModuleMember -Function Public-Func
Import-Module .\MyModule.psm1 -Force
$script:var = "module scope"                               # Within module only

# Paths and external programs
Test-Path $path -PathType Container/Leaf
& "C:\Program Files\app.exe" arg1                          # Call operator for paths with spaces
Start-Process app.exe -Wait                                # Block until exit
Start-Process app.exe -Verb RunAs                          # Elevated

# Registry
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion"
Set-ItemProperty -Path "HKCU:\Environment" -Name "VAR" -Value "val"
Test-Path "HKLM:\SOFTWARE\MyApp"
New-Item -Path "HKLM:\SOFTWARE" -Name "MyApp"
Remove-ItemProperty -Path "HKCU:\Environment" -Name "VAR"

# WMI/CIM
Get-CimInstance Win32_OperatingSystem | Select Caption,Version
Get-CimInstance Win32_Process | Where Name -eq "notepad.exe"
Get-CimInstance Win32_Service | Where State -eq "Running"
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine="calc.exe"}

# Task Scheduler
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-File C:\script.ps1"
$trigger = New-ScheduledTaskTrigger -Daily -At "3am"
Register-ScheduledTask -TaskName "DailyBackup" -Action $action -Trigger $trigger -User "SYSTEM"
Unregister-ScheduledTask -TaskName "DailyBackup" -Confirm:$false
Get-ScheduledTask | Where TaskName -like "*Backup*"
```

Part of [[code]]: its axioms CD1–CD9 bind this node.
