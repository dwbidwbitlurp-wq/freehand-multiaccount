<#
.SYNOPSIS
    Installs Freehand Multi-Account Manager on Windows + WSL2.
.DESCRIPTION
    Sets up isolated Freehand homes (~/.freehand-1..N), isolated Chromium browser profiles,
    official OpenAI Codex CLI (for 5-hour & weekly rate limits), and the non-blocking Windows console manager.
.PARAMETER DataDir
    Windows directory for isolated browser profiles, config.json, and manager scripts.
    Defaults to "$env:USERPROFILE\Freehand".
.PARAMETER SlotCount
    Initial number of account slots (default: 10, can be changed anytime inside the manager with + or S N).
.PARAMETER WslDistro
    Target WSL2 Linux distribution (auto-detected if omitted).
.PARAMETER BrowserExe
    Path to Chrome / Edge / Brave executable (auto-detected if omitted).
.PARAMETER ChatMode
    Keep (default; Shared on a fresh install), Isolated, Agents or Shared.
    Shared enables agents and a common chat history for ALL FH Menu slots in this distro.
    Chat content, attachments, command results, archiving and deletion are shared.
.PARAMETER ChromeMemorySaver
    Request balanced Memory Saver once for FH Menu's Chrome, leaving existing preferences alone.
.PARAMETER SkipWslBinaries
    Skip installing Freehand and Codex binaries inside WSL2 (updates scripts & config only).
#>
param(
    [string]$DataDir = "",
    [int]$SlotCount = 10,
    [string]$WslDistro = "",
    [string]$BrowserExe = "",
    [switch]$SkipWslBinaries,
    [ValidateSet("Keep", "Isolated", "Agents", "Shared")]
    [string]$ChatMode = "Keep",
    [switch]$ChromeMemorySaver
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ($SlotCount -lt 1 -or $SlotCount -gt 500) {
    throw "SlotCount must be between 1 and 500."
}

$RepoRoot = $PSScriptRoot
if (-not $DataDir) {
    $DataDir = Join-Path $env:USERPROFILE "Freehand"
}

function Find-Browser {
    $candidates = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\BraveSoftware\Brave-Browser\Application\brave.exe"
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return ""
}

function Find-WslDistro {
    $raw = & wsl.exe -l -q 2>$null
    if ($LASTEXITCODE -ne 0) { return "" }
    foreach ($line in $raw) {
        $name = ($line -replace "[\x00\uFEFF]", "").Trim()
        if ($name -and ($name -notmatch "^docker-desktop")) {
            return $name
        }
    }
    return ""
}

function Convert-WinPathToWsl {
    param([string]$WinPath)
    $full = [System.IO.Path]::GetFullPath($WinPath)
    if ($full -match '^([A-Za-z]):\\(.*)$') {
        $drive = $Matches[1].ToLowerInvariant()
        $rest = $Matches[2] -replace '\\', '/'
        return "/mnt/$drive/$rest"
    }
    throw "Unsupported Windows path format: $WinPath"
}

Write-Host "=== Freehand Multi-Account Installer ===" -ForegroundColor Cyan

# 1. Check WSL2 distro
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw "WSL2 is not installed. Run 'wsl --install -d Ubuntu' in an elevated terminal, reboot, and re-run this script."
}
if (-not $WslDistro) {
    $WslDistro = Find-WslDistro
}
if (-not $WslDistro) {
    throw "No Linux WSL2 distribution found (only Docker internal distros or none). Install Ubuntu first with: wsl --install -d Ubuntu"
}
Write-Host "[1/5] WSL2 distro: $WslDistro" -ForegroundColor Green

# 2. Detect Chromium browser
if (-not $BrowserExe) {
    $BrowserExe = Find-Browser
}
if (-not $BrowserExe -or -not (Test-Path $BrowserExe)) {
    throw "No Chromium browser found (Chrome, Edge, or Brave). Install Google Chrome or pass -BrowserExe <path>."
}
Write-Host "[2/5] Browser: $BrowserExe" -ForegroundColor Green

# 3. Create Windows data directory & config.json
$ChromeDataDir = Join-Path $DataDir "browsers\chrome"
New-Item -ItemType Directory -Path $DataDir, $ChromeDataDir -Force | Out-Null

$CfgPath = Join-Path $DataDir "config.json"
$existingMode = "smart"
$studioTheme = "dark"
if (Test-Path $CfgPath) {
    try {
        $old = Get-Content $CfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($old.studio_theme -eq "light") { $studioTheme = "light" }
        if ($old.default_mode -in @("smart", "both", "browser")) { $existingMode = [string]$old.default_mode }
        if ($old.slot_count -and -not $PSBoundParameters.ContainsKey("SlotCount")) {
            $n = [int]$old.slot_count
            if ($n -ge 1 -and $n -le 500) { $SlotCount = $n }
        }
    } catch {}
}

$cfgObj = [ordered]@{
    wsl_distro           = $WslDistro
    data_dir             = $DataDir
    browser_exe          = $BrowserExe
    chrome_user_data_dir = $ChromeDataDir
    slot_count           = $SlotCount
    default_mode         = $existingMode
    studio_theme         = $studioTheme
}
[System.IO.File]::WriteAllText($CfgPath, ($cfgObj | ConvertTo-Json -Depth 4) + "`r`n", (New-Object System.Text.UTF8Encoding($false)))

# Save a pointer in %USERPROFILE%\.freehand-multi\config.json if DataDir is custom
$UserCfgDir = Join-Path $env:USERPROFILE ".freehand-multi"
New-Item -ItemType Directory -Path $UserCfgDir -Force | Out-Null
[System.IO.File]::WriteAllText((Join-Path $UserCfgDir "config.json"), ($cfgObj | ConvertTo-Json -Depth 4) + "`r`n", (New-Object System.Text.UTF8Encoding($false)))

# Copy freehand-manager.ps1 with UTF-8 BOM (required for Windows PowerShell 5.1 UTF-8 parsing)
$ManagerSrc = Join-Path $RepoRoot "windows\freehand-manager.ps1"
$ManagerDst = Join-Path $DataDir "freehand-manager.ps1"
$ManagerContent = Get-Content $ManagerSrc -Raw -Encoding UTF8
[System.IO.File]::WriteAllText($ManagerDst, $ManagerContent, (New-Object System.Text.UTF8Encoding($true)))

# A separate, optional WPF surface over the same manager and config.
$StudioDst = Join-Path $DataDir 'freehand-studio.ps1'
$StudioText = Get-Content (Join-Path $RepoRoot 'windows\freehand-studio.ps1') -Raw -Encoding UTF8
[IO.File]::WriteAllText($StudioDst, $StudioText, (New-Object System.Text.UTF8Encoding($true)))
$StudioLauncher = "@echo off`r`nchcp 65001 >nul`r`nstart `"`" powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$StudioDst`" -ConfigPath `"$CfgPath`""

$LauncherCmd = "@echo off`r`nchcp 65001 >nul`r`nmode con cols=125 lines=30 >nul 2>&1`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"$ManagerDst`" -ConfigPath `"$CfgPath`" %*"
Set-Content -Path (Join-Path $DataDir "Freehand-Manager.cmd") -Value $LauncherCmd -Encoding Ascii
Write-Host "[3/5] Data & manager installed in: $DataDir (slots: $SlotCount)" -ForegroundColor Green

# 4. Write WSL config & install WSL scripts + binaries
$BrowserLinux = Convert-WinPathToWsl $BrowserExe
$WslRepoDir = Convert-WinPathToWsl (Join-Path $RepoRoot "wsl")

$wslEnvContent = @(
    "FH_BROWSER_LINUX='$($BrowserLinux -replace "'", "'\''")'"
    "FH_CHROME_USER_DATA_WIN='$($ChromeDataDir -replace "'", "'\''")'"
    "FH_SLOT_COUNT=$SlotCount"
) -join "`n"
$wslEnvB64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($wslEnvContent + "`n"))

$skipFlag = if ($SkipWslBinaries) { "1" } else { "0" }
$chatFlag = @("Keep", "Isolated", "Agents", "Shared") | Where-Object { $_ -eq $ChatMode }
$wslSetup = @"
set -eu
CFG_DIR="`${XDG_CONFIG_HOME:-`$HOME/.config}/freehand-multi"
mkdir -p "`$CFG_DIR"
chmod 700 "`$CFG_DIR"
echo '$wslEnvB64' | base64 -d > "`$CFG_DIR/config.env"
chmod 600 "`$CFG_DIR/config.env"
FH_CHAT_MODE='$chatFlag' FH_SKIP_BINARIES='$skipFlag' FH_SLOT_COUNT='$SlotCount' sh '$WslRepoDir/install-wsl.sh'
"@ -replace "`r`n", "`n"
$wslSetupB64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($wslSetup))

Write-Host "[4/5] Configuring WSL2 environment..." -ForegroundColor Cyan
& wsl.exe -d $WslDistro -- sh -c "echo '$wslSetupB64' | base64 -d | sh"
if ($LASTEXITCODE -ne 0) {
    throw "WSL2 setup failed with exit code $LASTEXITCODE."
}

# No changes to the user's regular browser, Windows or WSL configuration.
if ($ChromeMemorySaver) {
    if ([IO.Path]::GetFileName($BrowserExe) -eq 'chrome.exe') {
        $pending = Join-Path $DataDir '.fh-memory-pending'
        if (![IO.File]::Exists($pending)) { [IO.File]::Open($pending, 'CreateNew', 'Write').Dispose() }
        Write-Host 'Balanced Chrome Memory Saver requested for the next clean start with an existing profile.'
    } else { Write-Warning 'Memory Saver option skipped: requires Google Chrome.' }
}

# 5. Create Windows PATH CLI launchers in %USERPROFILE%\.local\bin
$WslHome = (& wsl.exe -d $WslDistro -- sh -c 'printf %s $HOME').Trim()
if (-not $WslHome -or -not $WslHome.StartsWith("/")) {
    throw "Could not determine WSL home directory for distro '$WslDistro'."
}
$BinDir = Join-Path $env:USERPROFILE ".local\bin"
New-Item -ItemType Directory -Path $BinDir -Force | Out-Null

[IO.File]::WriteAllText((Join-Path $DataDir 'Freehand-Studio.cmd'), $StudioLauncher + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
[IO.File]::WriteAllText((Join-Path $BinDir 'fh-studio.cmd'), $StudioLauncher + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
Set-Content -Path (Join-Path $BinDir "fh-menu.cmd") -Value $LauncherCmd -Encoding Ascii
Set-Content -Path (Join-Path $BinDir "fh-next.cmd") -Value "@echo off`r`nchcp 65001 >nul`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"$ManagerDst`" -ConfigPath `"$CfgPath`" -Next %*" -Encoding Ascii
Set-Content -Path (Join-Path $BinDir "fh-new.cmd") -Value "@echo off`r`nchcp 65001 >nul`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"$ManagerDst`" -ConfigPath `"$CfgPath`" -NextEmpty %*" -Encoding Ascii
Set-Content -Path (Join-Path $BinDir "fh-all.cmd") -Value "@echo off`r`nchcp 65001 >nul`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"$ManagerDst`" -ConfigPath `"$CfgPath`" -LoadConfigured %*" -Encoding Ascii
Set-Content -Path (Join-Path $BinDir "fh-status.cmd") -Value "@echo off`r`nchcp 65001 >nul`r`nwsl -d $WslDistro -- $WslHome/.local/bin/fh-status %*" -Encoding Ascii
Set-Content -Path (Join-Path $BinDir "fh-slot.cmd") -Value "@echo off`r`nchcp 65001 >nul`r`nwsl -d $WslDistro -- $WslHome/.local/bin/fh-slot %*" -Encoding Ascii

foreach ($i in 1..10) {
    Set-Content -Path (Join-Path $BinDir "fh$i.cmd") -Value "@echo off`r`ntitle Freehand #$i`r`nwsl -d $WslDistro -- $WslHome/.local/bin/fh-slot $i web %*" -Encoding Ascii
    Set-Content -Path (Join-Path $BinDir "fh$i-cli.cmd") -Value "@echo off`r`ntitle Freehand #$i CLI`r`nwsl -d $WslDistro -- $WslHome/.local/bin/fh-slot $i cli %*" -Encoding Ascii
    Set-Content -Path (Join-Path $BinDir "fh$i-login.cmd") -Value "@echo off`r`ntitle Freehand #$i Login`r`nwsl -d $WslDistro -- $WslHome/.local/bin/fh-slot $i login %*" -Encoding Ascii
    Set-Content -Path (Join-Path $BinDir "fh$i-limits.cmd") -Value "@echo off`r`nchcp 65001 >nul`r`ntitle Freehand #$i Limits Login`r`nwsl -d $WslDistro -- $WslHome/.local/bin/fh-slot $i limits %*" -Encoding Ascii
    Set-Content -Path (Join-Path $BinDir "fh$i-browser.cmd") -Value "@echo off`r`nstart `"`" `"$BrowserExe`" --user-data-dir=`"$ChromeDataDir`" --profile-directory=`"Freehand-$i`" --no-first-run --no-default-browser-check https://chatgpt.com" -Encoding Ascii
}

# Add %USERPROFILE%\.local\bin to User PATH if missing
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$parts = @($userPath -split ';' | Where-Object { $_ })
if (-not ($parts | Where-Object { $_.TrimEnd('\') -ieq $BinDir.TrimEnd('\') })) {
    $newPath = ($parts + $BinDir) -join ';'
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    Write-Host "[5/5] Added $BinDir to User PATH (restart terminal to pick up)." -ForegroundColor Yellow
} else {
    Write-Host "[5/5] Launchers installed in $BinDir (already on PATH)." -ForegroundColor Green
}

Write-Host ""
Write-Host "Installation complete!" -ForegroundColor Green
Write-Host "  Open the graphical manager: fh-studio (or double-click $DataDir\Freehand-Studio.cmd)" -ForegroundColor White
Write-Host "  Open interactive manager:  fh-menu   (or double-click $DataDir\Freehand-Manager.cmd)" -ForegroundColor White
Write-Host "  Check all account status:  fh-status" -ForegroundColor White
Write-Host "  Open any slot N (1..500):  fh-slot <N> web | limits | browser | cli" -ForegroundColor White
