# ============================================================================
# PowerShell Profile
# ============================================================================
# Mirrors the bash setup in config/shared/bash (bashrc and bash_aliases), so change both together.

# Claude Code privacy settings, copied from config/shared/bash/claude-code-privacy.sh, which explains each one
$env:DISABLE_TELEMETRY = "1"
$env:DISABLE_ERROR_REPORTING = "1"
$env:DO_NOT_TRACK = "1"
$env:CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY = "1"
$env:DISABLE_FEEDBACK_COMMAND = "1"
$env:CLAUDE_CODE_SEND_FEEDBACK = "0"
$env:CLAUDE_CODE_SUBPROCESS_ENV_SCRUB = "1"

# Explicit, in case a version of the Hugging Face tools ignores DO_NOT_TRACK
$env:HF_HUB_DISABLE_TELEMETRY = "1"

# PSReadLine - history search with arrow keys (like bash .inputrc)
Set-PSReadLineOption -EditMode Emacs
Set-PSReadLineOption -HistorySearchCursorMovesToEnd
Set-PSReadLineKeyHandler -Key UpArrow -Function HistorySearchBackward
Set-PSReadLineKeyHandler -Key DownArrow -Function HistorySearchForward

# Bash history is unlimited; PSReadLine needs a number. It limits what can be recalled, not the history file.
Set-PSReadLineOption -HistoryNoDuplicates
Set-PSReadLineOption -MaximumHistoryCount 100000

# Keep commands that inline credentials out of history, like HISTIGNORE in .bashrc. Setting a handler replaces
# PSReadLine's own filter (password, token, secret...), so call that too; old versions don't offer it.
$hasDefaultHistoryFilter = $null -ne [Microsoft.PowerShell.PSConsoleReadLine].GetMethod("GetDefaultAddToHistoryOption")
Set-PSReadLineOption -AddToHistoryHandler {
    param([string]$line)
    # assignments, except from a prompt or a command such as Get-Secret
    if ($line -match '(pass(wd|word|phrase)?|_key|apikey|\bpat|_pat)\s*=(?!\s*(Read-Host|Get-))') { return $false }
    # login headers, user:password@host in a URL, and curl's login option
    if ($line -match 'bearer |authorization|//[^/\s]*@|curl.*\s(-u|--user\s)') { return $false }
    # passwords given to -p, and --api-key; -cmatch because mysql's -P is the port
    if ($line -cmatch 'sshpass.*-p|(mysql|mariadb|login).*\s-p|--api-key') { return $false }
    if ($hasDefaultHistoryFilter) {
        return [Microsoft.PowerShell.PSConsoleReadLine]::GetDefaultAddToHistoryOption($line)
    }
    return $line -notmatch 'password|asplaintext|token|apikey|secret'
}

if (Get-Command nvim -ErrorAction SilentlyContinue) {
    $env:EDITOR = "nvim"
    $env:VISUAL = "nvim"
    Set-Alias -Name vim -Value nvim
    Set-Alias -Name vi -Value nvim
}
if (Get-Command less -ErrorAction SilentlyContinue) {
    $env:PAGER = "less"
    Set-Alias -Name more -Value less
}

# Prevent conda from modifying prompt (let starship handle it)
$env:CONDA_CHANGEPS1 = "false"

# Same flags as bash_aliases
if (Get-Command eza -ErrorAction SilentlyContinue) {
    $env:EZA_CONFIG_DIR = "$env:APPDATA\eza"
    Remove-Item Alias:ls -ErrorAction SilentlyContinue
    function ls { eza --almost-all --icons --group-directories-first --git -G @args }
    function ll { ls '-1' @args }
    function la { ls '-lha' @args }
    function tree { eza --tree --level 2 @args }
    Set-Alias -Name lt -Value tree
}

# Open yazi, then change to the folder it was in on exit
if (Get-Command yazi -ErrorAction SilentlyContinue) {
    function y {
        $tmp = [System.IO.Path]::GetTempFileName()
        try {
            yazi @args "--cwd-file=$tmp"
            $cwd = Get-Content -LiteralPath $tmp -Encoding UTF8
            if ($cwd -and $cwd -ne $PWD.ProviderPath) {
                Set-Location -LiteralPath $cwd
            }
        } finally {
            Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
        }
    }
}

# Activate pixi in current shell (preserves readline, unlike `pixi shell`)
function pixi-activate {
    param([string]$ManifestPath = ".")
    $hook = pixi shell-hook --manifest-path $ManifestPath
    Invoke-Expression $hook
    # Set CONDA_DEFAULT_ENV for starship (project-env format)
    if ($env:PIXI_PROJECT_NAME) {
        $env:CONDA_DEFAULT_ENV = "$($env:PIXI_PROJECT_NAME)-$($env:PIXI_ENVIRONMENT_NAME)"
    }
}

# Initialize conda shell hook (required for activate/deactivate to work)
if (Get-Command conda.exe -ErrorAction SilentlyContinue) {
    (& conda.exe shell.powershell hook) | Out-String | Invoke-Expression
}

# Starship prompt
if (Get-Command starship -ErrorAction SilentlyContinue) {
    $env:STARSHIP_CONFIG = "$HOME\.config\starship.toml"
    Invoke-Expression (&starship init powershell)
}
