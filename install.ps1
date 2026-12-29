# Windows Dotfiles Installation Script
# Run as: powershell -ExecutionPolicy Bypass -File install.ps1
# Uses directory junctions (no special permissions required)
# Use -System (requires admin) to install to ProgramData for all users

param(
    [switch]$Force,
    [switch]$DryRun,
    [switch]$SkipTools,
    [switch]$Update,  # Update settings only, skip tool installation
    [switch]$System,  # Install to system-wide location for all users
    [switch]$Admin    # Install to Administrator user's profile
)

$ErrorActionPreference = "Stop"
$dotfiles = if ($PSScriptRoot) { $PSScriptRoot } else { $PWD.Path }

function Write-Status {
    param([string]$Message, [string]$Color = "Cyan")
    Write-Host ":: $Message" -ForegroundColor $Color
}

function Write-Skip {
    param([string]$Message)
    Write-Host "   SKIP: $Message" -ForegroundColor Yellow
}

function Write-Done {
    param([string]$Message)
    Write-Host "   OK: $Message" -ForegroundColor Green
}

function Test-IsAdmin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Test-CommandExists {
    param([string]$Command)
    return $null -ne (Get-Command $Command -ErrorAction SilentlyContinue)
}

function Test-WingetPackageInstalled {
    param([string]$PackageId)
    $result = winget list --id $PackageId 2>$null
    return $LASTEXITCODE -eq 0 -and $result -match $PackageId
}

function Test-FontInstalled {
    param([string]$FontName)
    $fonts = [System.Drawing.Text.InstalledFontCollection]::new()
    return $fonts.Families | Where-Object { $_.Name -like "*$FontName*" }
}

function Install-Tool {
    param(
        [string]$Name,
        [string]$WingetId,
        [string]$Command,
        [switch]$RequiresAdmin
    )

    Write-Status "$Name"

    if ($Command -and (Test-CommandExists $Command)) {
        Write-Skip "$Name already installed"
        return
    }

    if (-not $Command -and (Test-WingetPackageInstalled $WingetId)) {
        Write-Skip "$Name already installed"
        return
    }

    if ($RequiresAdmin -and -not (Test-IsAdmin)) {
        Write-Host "   MANUAL: $Name requires admin. Run: winget install --id $WingetId" -ForegroundColor Yellow
        return
    }

    if ($DryRun) {
        Write-Host "   Would install: winget install --id $WingetId" -ForegroundColor Gray
        return
    }

    Write-Host "   Installing $Name..." -ForegroundColor Gray
    winget install --id $WingetId -e --source winget --accept-source-agreements --accept-package-agreements
    # Winget exit codes: 0 = success, -1978335189 = no update available, -1978335212 = already installed
    $successCodes = @(0, -1978335189, -1978335212)
    if ($LASTEXITCODE -in $successCodes) {
        Write-Done "$Name installed"
    } else {
        Write-Host "   ERROR: Failed to install $Name (exit code: $LASTEXITCODE)" -ForegroundColor Red
    }
}

function New-Junction {
    param(
        [string]$Link,
        [string]$Target
    )

    $linkParent = Split-Path -Parent $Link
    if (-not (Test-Path $linkParent)) {
        if ($DryRun) {
            Write-Host "   Would create directory: $linkParent" -ForegroundColor Gray
        } else {
            New-Item -ItemType Directory -Path $linkParent -Force | Out-Null
        }
    }

    # Not Test-Path: it can miss a junction whose target has moved
    $existing = Get-Item $Link -Force -ErrorAction SilentlyContinue
    $isOurs = $false
    if ($existing) {
        if ($existing.LinkType -eq "Junction") {
            $currentTarget = $existing.Target
            if ($currentTarget -eq $Target) {
                Write-Skip "$Link already linked correctly"
                return
            }
            # A junction into this repo is ours: it follows folders that move here, without -Force
            $isOurs = "$currentTarget".StartsWith("$dotfiles\", [StringComparison]::OrdinalIgnoreCase)
        }

        if ($Force -or $isOurs) {
            if ($DryRun) {
                Write-Host "   Would remove: $Link" -ForegroundColor Gray
            } else {
                # For junctions, use rmdir to remove just the link, not the target contents
                cmd /c "rmdir `"$Link`"" 2>$null
                if (Test-Path $Link) {
                    Remove-Item $Link -Recurse -Force
                }
            }
        } else {
            Write-Skip "$Link exists (use -Force to overwrite)"
            return
        }
    }

    if ($DryRun) {
        Write-Host "   Would link: $Link -> $Target" -ForegroundColor Gray
    } else {
        # Use cmd mklink /J for directory junctions (no admin required)
        $result = cmd /c "mklink /J `"$Link`" `"$Target`"" 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Done "$Link -> $Target"
        } else {
            Write-Host "   ERROR: Failed to create junction: $result" -ForegroundColor Red
        }
    }
}

# Copy (not link) a file whose installed copy may diverge locally. A copy that differs is only replaced with -Force.
function Copy-ConfigFile {
    param(
        [string]$Source,
        [string]$Destination
    )

    if (-not (Test-Path $Source)) {
        Write-Host "   ERROR: Source not found: $Source" -ForegroundColor Red
        return
    }
    if (Test-Path $Destination) {
        if ((Get-FileHash $Source).Hash -eq (Get-FileHash $Destination).Hash) {
            Write-Skip "$Destination already up to date"
            return
        }
        if (-not $Force) {
            Write-Skip "$Destination exists (use -Force to overwrite)"
            return
        }
    }
    if ($DryRun) {
        Write-Host "   Would copy: $Source -> $Destination" -ForegroundColor Gray
        return
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force | Out-Null
    Copy-Item $Source $Destination -Force
    Write-Done "Copied to $Destination"
}

# Check admin for system-wide or admin-user install
if ($System -and -not (Test-IsAdmin)) {
    Write-Host "Error: -System requires admin privileges. Run PowerShell as Administrator." -ForegroundColor Red
    exit 1
}
if ($Admin -and -not (Test-IsAdmin)) {
    Write-Host "Error: -Admin requires admin privileges. Run PowerShell as Administrator." -ForegroundColor Red
    exit 1
}
if ($System -and $Admin) {
    Write-Host "Error: -System and -Admin are mutually exclusive." -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Dotfiles Installer for Windows" -ForegroundColor Magenta
Write-Host "===============================" -ForegroundColor Magenta
Write-Host "Source: $dotfiles"
Write-Host "Config: $dotfiles\config"
Write-Host "Method: Directory junctions (no admin required)"
if ($DryRun) { Write-Host "(DRY RUN - no changes will be made)" -ForegroundColor Yellow }
if ($Update) { Write-Host "(UPDATE MODE - settings only, no tool installation)" -ForegroundColor Yellow }
if ($System) { Write-Host "(SYSTEM-WIDE - installing to ProgramData for all users)" -ForegroundColor Yellow }
if ($Admin) { Write-Host "(ADMIN USER - installing to Administrator's profile)" -ForegroundColor Yellow }
Write-Host ""

# Prompt to overwrite existing files (unless -Force already passed or dry run)
if (-not $Force -and -not $DryRun) {
    Write-Host "Existing config files will be skipped by default." -ForegroundColor Yellow
    $response = Read-Host "Replace existing files with junctions? [y/N]"
    if ($response -match "^[yY]") {
        $Force = $true
    }
    Write-Host ""
}

# Set config paths based on install type
if ($System) {
    $nvimPath = "$env:ProgramData\nvim"
    $yaziPath = "$env:ProgramData\yazi\config"
    $ezaPath = "$env:ProgramData\eza"
} elseif ($Admin) {
    $adminProfile = "C:\Users\Administrator"
    $nvimPath = "$adminProfile\AppData\Local\nvim"
    $yaziPath = "$adminProfile\AppData\Roaming\yazi\config"
    $ezaPath = "$adminProfile\AppData\Roaming\eza"
} else {
    $nvimPath = "$env:LOCALAPPDATA\nvim"
    $yaziPath = "$env:APPDATA\yazi\config"
    $ezaPath = "$env:APPDATA\eza"
}

# Neovim
Write-Status "Neovim"
$nvimSource = "$dotfiles\config\shared\nvim"
if (-not (Test-Path $nvimSource)) {
    Write-Host "   ERROR: Source not found: $nvimSource" -ForegroundColor Red
} else {
    New-Junction -Link $nvimPath -Target $nvimSource
}

# Yazi file manager
Write-Status "Yazi"
$yaziSource = "$dotfiles\config\shared\yazi"
if (-not (Test-Path $yaziSource)) {
    Write-Host "   ERROR: Source not found: $yaziSource" -ForegroundColor Red
} else {
    New-Junction -Link $yaziPath -Target $yaziSource
    # Install gruvbox-dark theme via ya package manager
    $yaCmd = Get-Command ya -ErrorAction SilentlyContinue
    if ($yaCmd) {
        & ya pkg add bennyyip/gruvbox-dark 2>$null
    }
}

# Eza (ls replacement)
Write-Status "Eza"
$ezaSource = "$dotfiles\config\shared\eza"
if (-not (Test-Path $ezaSource)) {
    Write-Host "   ERROR: Source not found: $ezaSource" -ForegroundColor Red
} else {
    New-Junction -Link $ezaPath -Target $ezaSource
}

# PowerShell profile (copy, since symlinks require admin)
# Use $PROFILE to get correct path for both Windows PowerShell (5.x) and PowerShell Core (7+)
Write-Status "PowerShell Profile"
$psProfileSource = "$dotfiles\config\windows\powershell\Microsoft.PowerShell_profile.ps1"
$psProfilePath = $PROFILE
$psProfileDir = Split-Path -Parent $psProfilePath
if (-not (Test-Path $psProfileSource)) {
    Write-Host "   ERROR: Source not found: $psProfileSource" -ForegroundColor Red
} else {
    if (-not (Test-Path $psProfileDir)) {
        if ($DryRun) {
            Write-Host "   Would create directory: $psProfileDir" -ForegroundColor Gray
        } else {
            New-Item -ItemType Directory -Path $psProfileDir -Force | Out-Null
        }
    }
    if (Test-Path $psProfilePath) {
        $sourceHash = (Get-FileHash $psProfileSource).Hash
        $destHash = (Get-FileHash $psProfilePath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$psProfilePath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $psProfileSource -> $psProfilePath" -ForegroundColor Gray
            } else {
                Copy-Item $psProfileSource $psProfilePath -Force
                Write-Done "Updated $psProfilePath"
            }
        } else {
            Write-Skip "$psProfilePath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $psProfileSource -> $psProfilePath" -ForegroundColor Gray
        } else {
            Copy-Item $psProfileSource $psProfilePath
            Write-Done "Copied to $psProfilePath"
        }
    }
}

# Starship config (copy, since symlinks require admin)
Write-Status "Starship Config"
$starshipSource = "$dotfiles\config\shared\starship\starship.toml"
$starshipPath = "$env:USERPROFILE\.config\starship.toml"
$starshipDir = "$env:USERPROFILE\.config"
if (-not (Test-Path $starshipSource)) {
    Write-Host "   ERROR: Source not found: $starshipSource" -ForegroundColor Red
} else {
    if (-not (Test-Path $starshipDir)) {
        if ($DryRun) {
            Write-Host "   Would create directory: $starshipDir" -ForegroundColor Gray
        } else {
            New-Item -ItemType Directory -Path $starshipDir -Force | Out-Null
        }
    }
    if (Test-Path $starshipPath) {
        $sourceHash = (Get-FileHash $starshipSource).Hash
        $destHash = (Get-FileHash $starshipPath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$starshipPath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $starshipSource -> $starshipPath" -ForegroundColor Gray
            } else {
                Copy-Item $starshipSource $starshipPath -Force
                Write-Done "Updated $starshipPath"
            }
        } else {
            Write-Skip "$starshipPath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $starshipSource -> $starshipPath" -ForegroundColor Gray
        } else {
            Copy-Item $starshipSource $starshipPath
            Write-Done "Copied to $starshipPath"
        }
    }
}

# Pixi config (copy to %APPDATA%\pixi)
Write-Status "Pixi Config"
$pixiSource = "$dotfiles\config\shared\pixi\config.toml"
$pixiDir = "$env:APPDATA\pixi"
$pixiPath = "$pixiDir\config.toml"
if (-not (Test-Path $pixiSource)) {
    Write-Host "   ERROR: Source not found: $pixiSource" -ForegroundColor Red
} else {
    if (-not (Test-Path $pixiDir)) {
        if ($DryRun) {
            Write-Host "   Would create directory: $pixiDir" -ForegroundColor Gray
        } else {
            New-Item -ItemType Directory -Path $pixiDir -Force | Out-Null
        }
    }
    if (Test-Path $pixiPath) {
        $sourceHash = (Get-FileHash $pixiSource).Hash
        $destHash = (Get-FileHash $pixiPath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$pixiPath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $pixiSource -> $pixiPath" -ForegroundColor Gray
            } else {
                Copy-Item $pixiSource $pixiPath -Force
                Write-Done "Updated $pixiPath"
            }
        } else {
            Write-Skip "$pixiPath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $pixiSource -> $pixiPath" -ForegroundColor Gray
        } else {
            Copy-Item $pixiSource $pixiPath
            Write-Done "Copied to $pixiPath"
        }
    }
}

# psmux config (copy to %USERPROFILE%\.psmux.conf)
Write-Status "psmux Config"
$psmuxSource = "$dotfiles\config\windows\psmux\psmux.conf"
$psmuxPath = "$env:USERPROFILE\.psmux.conf"
if (-not (Test-Path $psmuxSource)) {
    Write-Host "   ERROR: Source not found: $psmuxSource" -ForegroundColor Red
} else {
    if (Test-Path $psmuxPath) {
        $sourceHash = (Get-FileHash $psmuxSource).Hash
        $destHash = (Get-FileHash $psmuxPath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$psmuxPath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $psmuxSource -> $psmuxPath" -ForegroundColor Gray
            } else {
                Copy-Item $psmuxSource $psmuxPath -Force
                Write-Done "Updated $psmuxPath"
            }
        } else {
            Write-Skip "$psmuxPath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $psmuxSource -> $psmuxPath" -ForegroundColor Gray
        } else {
            Copy-Item $psmuxSource $psmuxPath
            Write-Done "Copied to $psmuxPath"
        }
    }
}

# Conda config (copy to %USERPROFILE%\.condarc): copied, never linked, because each machine adds its own channels and auth
Write-Status "Condarc"
$condaSource = "$dotfiles\config\shared\conda\.condarc"
$condaPath = "$env:USERPROFILE\.condarc"
if (-not (Test-Path $condaSource)) {
    Write-Host "   ERROR: Source not found: $condaSource" -ForegroundColor Red
} else {
    # A link from an earlier install would hash equal to the source and be kept; Test-Path also misses a broken one
    $condaExisting = Get-Item $condaPath -Force -ErrorAction SilentlyContinue
    if ($condaExisting -and $condaExisting.LinkType) {
        if ($DryRun) {
            Write-Host "   Would remove old link: $condaPath" -ForegroundColor Gray
        } else {
            Remove-Item $condaPath -Force
            Write-Done "Removed old link $condaPath"
        }
    }
    if ((Test-Path $condaPath) -and -not ($DryRun -and $condaExisting.LinkType)) {
        $sourceHash = (Get-FileHash $condaSource).Hash
        $destHash = (Get-FileHash $condaPath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$condaPath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $condaSource -> $condaPath" -ForegroundColor Gray
            } else {
                Copy-Item $condaSource $condaPath -Force
                Write-Done "Updated $condaPath"
            }
        } else {
            Write-Skip "$condaPath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $condaSource -> $condaPath" -ForegroundColor Gray
        } else {
            Copy-Item $condaSource $condaPath
            Write-Done "Copied to $condaPath"
        }
    }
}

# %USERPROFILE%\.gitconfig is left alone; git reads both files, and .gitconfig wins where they differ
Write-Status "Git Config"
Copy-ConfigFile -Source "$dotfiles\config\shared\git\config" -Destination "$env:USERPROFILE\.config\git\config"

# Claude Code config (junctions to %USERPROFILE%\.claude)
# Source: harnesses/ (AGENTS.md, skills/, scripts/, agents/, README.md)
#         harnesses/claude/ (settings.json, keybindings.json)
$claudeBase = "$env:USERPROFILE\.claude"
$harnessBase = "$dotfiles\harnesses"
if (-not (Test-Path $claudeBase)) {
    if (-not $DryRun) {
        New-Item -ItemType Directory -Path $claudeBase -Force | Out-Null
    }
}

Write-Status "Claude Code - CLAUDE.md"
$claudeMdSource = "$harnessBase\AGENTS.md"
$claudeMdPath = "$claudeBase\CLAUDE.md"
if (-not (Test-Path $claudeMdSource)) {
    Write-Host "   ERROR: Source not found: $claudeMdSource" -ForegroundColor Red
} else {
    if (Test-Path $claudeMdPath) {
        $sourceHash = (Get-FileHash $claudeMdSource).Hash
        $destHash = (Get-FileHash $claudeMdPath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$claudeMdPath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $claudeMdSource -> $claudeMdPath" -ForegroundColor Gray
            } else {
                Copy-Item $claudeMdSource $claudeMdPath -Force
                Write-Done "Updated $claudeMdPath"
            }
        } else {
            Write-Skip "$claudeMdPath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $claudeMdSource -> $claudeMdPath" -ForegroundColor Gray
        } else {
            Copy-Item $claudeMdSource $claudeMdPath
            Write-Done "Copied to $claudeMdPath"
        }
    }
}

Write-Status "Claude Code - skills"
$skillsSource = "$harnessBase\skills"
$skillsPath = "$claudeBase\skills"
if (-not (Test-Path $skillsSource)) {
    Write-Host "   ERROR: Source not found: $skillsSource" -ForegroundColor Red
} else {
    New-Junction -Link $skillsPath -Target $skillsSource
}

Write-Status "Claude Code - scripts"
$scriptsSource = "$harnessBase\scripts"
$scriptsPath = "$claudeBase\scripts"
if (-not (Test-Path $scriptsSource)) {
    Write-Host "   ERROR: Source not found: $scriptsSource" -ForegroundColor Red
} else {
    New-Junction -Link $scriptsPath -Target $scriptsSource
}

Write-Status "Claude Code - agents"
$agentsSource = "$harnessBase\agents"
$agentsPath = "$claudeBase\agents"
if (-not (Test-Path $agentsSource)) {
    Write-Host "   ERROR: Source not found: $agentsSource" -ForegroundColor Red
} else {
    New-Junction -Link $agentsPath -Target $agentsSource
}

Write-Status "Claude Code - README.md"
$readmeSource = "$harnessBase\README.md"
$readmePath = "$claudeBase\README.md"
if (-not (Test-Path $readmeSource)) {
    Write-Host "   ERROR: Source not found: $readmeSource" -ForegroundColor Red
} else {
    if (Test-Path $readmePath) {
        $sourceHash = (Get-FileHash $readmeSource).Hash
        $destHash = (Get-FileHash $readmePath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$readmePath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $readmeSource -> $readmePath" -ForegroundColor Gray
            } else {
                Copy-Item $readmeSource $readmePath -Force
                Write-Done "Updated $readmePath"
            }
        } else {
            Write-Skip "$readmePath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $readmeSource -> $readmePath" -ForegroundColor Gray
        } else {
            Copy-Item $readmeSource $readmePath
            Write-Done "Copied to $readmePath"
        }
    }
}

Write-Status "Claude Code - keybindings.json"
$keybindingsSource = "$harnessBase\claude\keybindings.json"
$keybindingsPath = "$claudeBase\keybindings.json"
if (-not (Test-Path $keybindingsSource)) {
    Write-Host "   ERROR: Source not found: $keybindingsSource" -ForegroundColor Red
} else {
    if (Test-Path $keybindingsPath) {
        $sourceHash = (Get-FileHash $keybindingsSource).Hash
        $destHash = (Get-FileHash $keybindingsPath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$keybindingsPath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $keybindingsSource -> $keybindingsPath" -ForegroundColor Gray
            } else {
                Copy-Item $keybindingsSource $keybindingsPath -Force
                Write-Done "Updated $keybindingsPath"
            }
        } else {
            Write-Skip "$keybindingsPath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $keybindingsSource -> $keybindingsPath" -ForegroundColor Gray
        } else {
            Copy-Item $keybindingsSource $keybindingsPath
            Write-Done "Copied to $keybindingsPath"
        }
    }
}

Write-Status "Claude Code - settings.json"
$settingsSource = "$harnessBase\claude\settings.json"
$settingsPath = "$claudeBase\settings.json"
if (-not (Test-Path $settingsSource)) {
    Write-Host "   ERROR: Source not found: $settingsSource" -ForegroundColor Red
} else {
    if (Test-Path $settingsPath) {
        $sourceHash = (Get-FileHash $settingsSource).Hash
        $destHash = (Get-FileHash $settingsPath).Hash
        if ($sourceHash -eq $destHash) {
            Write-Skip "$settingsPath already up to date"
        } elseif ($Force) {
            if ($DryRun) {
                Write-Host "   Would copy: $settingsSource -> $settingsPath" -ForegroundColor Gray
            } else {
                Copy-Item $settingsSource $settingsPath -Force
                Write-Done "Updated $settingsPath"
            }
        } else {
            Write-Skip "$settingsPath exists (use -Force to overwrite)"
        }
    } else {
        if ($DryRun) {
            Write-Host "   Would copy: $settingsSource -> $settingsPath" -ForegroundColor Gray
        } else {
            Copy-Item $settingsSource $settingsPath
            Write-Done "Copied to $settingsPath"
        }
    }
}

# Install tools (unless skipped or update-only mode)
if (-not $SkipTools -and -not $Update) {
    Write-Host ""
    Write-Host "Installing Tools" -ForegroundColor Magenta
    Write-Host "================" -ForegroundColor Magenta
    Write-Host ""

    Install-Tool -Name "Neovim" -WingetId "Neovim.Neovim" -Command "nvim"
    Install-Tool -Name "Yazi" -WingetId "sxyazi.yazi" -Command "yazi"
    Install-Tool -Name "Eza" -WingetId "eza-community.eza" -Command "eza"
    Install-Tool -Name "Starship" -WingetId "Starship.Starship" -Command "starship"
    Install-Tool -Name "Tree-sitter" -WingetId "tree-sitter.tree-sitter" -Command "tree-sitter"
    Install-Tool -Name "Python" -WingetId "Python.Python.3.12" -Command "python"
    Install-Tool -Name "Git" -WingetId "Git.Git" -Command "git"
    Install-Tool -Name "psmux" -WingetId "marlocarlo.psmux" -Command "psmux"

    # Nerd Font - download and install SauceCodePro Nerd Font
    Write-Status "Nerd Font (SauceCodePro)"
    $userFonts = "$env:LOCALAPPDATA\Microsoft\Windows\Fonts"
    $systemFonts = "$env:SystemRoot\Fonts"

    # Check if font files already exist (user or system location)
    $userFontFiles = Get-ChildItem "$userFonts\SauceCodePro*.ttf" -ErrorAction SilentlyContinue
    $systemFontFiles = Get-ChildItem "$systemFonts\SauceCodePro*.ttf" -ErrorAction SilentlyContinue

    if ($userFontFiles -or $systemFontFiles) {
        Write-Skip "SauceCodePro Nerd Font already installed"
    } elseif ($DryRun) {
        Write-Host "   Would download and install SauceCodePro Nerd Font" -ForegroundColor Gray
    } else {
        $fontUrl = "https://github.com/ryanoasis/nerd-fonts/releases/latest/download/SourceCodePro.zip"
        $downloadsDir = Join-Path $env:USERPROFILE "Downloads"
        $fontZip = Join-Path $downloadsDir "SourceCodePro.zip"
        $tempDir = "$env:TEMP\SourceCodePro"

        try {
            # Skip download if cached zip exists
            if (Test-Path $fontZip) {
                Write-Host "   Using cached download from $fontZip" -ForegroundColor Gray
            } else {
                Write-Host "   Downloading SauceCodePro Nerd Font..." -ForegroundColor Gray
                Invoke-WebRequest -Uri $fontUrl -OutFile $fontZip -UseBasicParsing
            }

            if (Test-Path $tempDir) { Remove-Item $tempDir -Recurse -Force }
            Expand-Archive -Path $fontZip -DestinationPath $tempDir -Force

            if (-not (Test-Path $userFonts)) {
                New-Item -ItemType Directory -Path $userFonts -Force | Out-Null
            }

            $installed = 0
            Get-ChildItem "$tempDir\*.ttf" | ForEach-Object {
                $destPath = Join-Path $userFonts $_.Name
                if (-not (Test-Path $destPath)) {
                    Copy-Item $_.FullName $destPath
                    $installed++
                }
            }

            # Register fonts in registry (user fonts)
            $regPath = "HKCU:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
            Get-ChildItem "$userFonts\SauceCodePro*.ttf" -ErrorAction SilentlyContinue | ForEach-Object {
                $fontName = [System.IO.Path]::GetFileNameWithoutExtension($_.Name)
                $fontParams = @{
                    Path = $regPath
                    Name = "$fontName (TrueType)"
                    Value = $_.FullName
                    ErrorAction = "SilentlyContinue"
                }
                Set-ItemProperty @fontParams
            }

            # Keep the zip in Downloads for future runs, only clean up extract dir
            Remove-Item $tempDir -Recurse -Force -ErrorAction SilentlyContinue

            if ($installed -gt 0) {
                Write-Done "Installed $installed font files (restart terminal to use)"
            } else {
                Write-Done "Font files already in place"
            }
        } catch {
            Write-Host "   ERROR: Failed to install font: $_" -ForegroundColor Red
            Write-Host "   MANUAL: Download from https://www.nerdfonts.com/font-downloads" -ForegroundColor Yellow
        }
    }

    # debugpy (Python package)
    Write-Status "debugpy"
    if (-not (Test-CommandExists "conda")) {
        Write-Skip "conda not found (install conda first, then re-run)"
    } else {
        $debugpyCheck = conda list debugpy 2>$null | Select-String "debugpy"
        if ($debugpyCheck) {
            Write-Skip "debugpy already installed"
        } elseif ($DryRun) {
            Write-Host "   Would install: conda pypi install debugpy" -ForegroundColor Gray
        } else {
            Write-Host "   Installing debugpy..." -ForegroundColor Gray
            conda pypi install debugpy
            if ($LASTEXITCODE -eq 0) {
                Write-Done "debugpy installed"
            }
        }
    }
}

# Update settings (runs on full install or with -Update flag)
if (-not $SkipTools -or $Update) {
    Write-Host ""
    Write-Host "Updating Settings" -ForegroundColor Magenta
    Write-Host "=================" -ForegroundColor Magenta
    Write-Host ""

    # Configure Windows Terminal to use Nerd Font
    Write-Status "Windows Terminal Font"
    $wtSettingsPath = "$env:LOCALAPPDATA\Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json"
    $fontName = "SauceCodePro Nerd Font Mono"
    if (Test-Path $wtSettingsPath) {
        $wtSettings = Get-Content $wtSettingsPath -Raw | ConvertFrom-Json
        $currentFont = $wtSettings.profiles.defaults.font.face
        if ($currentFont -eq $fontName) {
            Write-Skip "Windows Terminal already using $fontName"
        } elseif ($DryRun) {
            Write-Host "   Would set Windows Terminal font to: $fontName" -ForegroundColor Gray
        } else {
            if (-not $wtSettings.profiles.defaults) {
                $wtSettings.profiles | Add-Member -NotePropertyName "defaults" -NotePropertyValue @{} -Force
            }
            if (-not $wtSettings.profiles.defaults.font) {
                $wtSettings.profiles.defaults | Add-Member -NotePropertyName "font" -NotePropertyValue @{} -Force
            }
            $wtSettings.profiles.defaults.font | Add-Member -NotePropertyName "face" -NotePropertyValue $fontName -Force
            $wtSettings | ConvertTo-Json -Depth 100 | Set-Content $wtSettingsPath -Encoding UTF8
            Write-Done "Windows Terminal font set to $fontName"
        }
    } else {
        Write-Skip "Windows Terminal settings not found (not installed?)"
    }
}

Write-Host ""
Write-Host "Installation complete!" -ForegroundColor Green
if ($System) {
    Write-Host "Config installed to $env:ProgramData (available to all users)" -ForegroundColor Green
}
if ($Admin) {
    Write-Host "Config installed to Administrator's profile" -ForegroundColor Green
}
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. Restart Windows Terminal to apply font changes"
Write-Host "  2. Open Neovim and run :Mason to install LSP servers"
if (-not $System -and -not $Admin) {
    Write-Host ""
    Write-Host "For Administrator user:" -ForegroundColor Cyan
    Write-Host "  Run as Admin: powershell -ExecutionPolicy Bypass -File install.ps1 -Admin"
    Write-Host ""
    Write-Host "For all users (ProgramData):" -ForegroundColor Cyan
    Write-Host "  Run as Admin: powershell -ExecutionPolicy Bypass -File install.ps1 -System"
}
