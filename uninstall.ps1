<#
.SYNOPSIS
    Removes Freehand Multi-Account Manager launchers and helper scripts.
.DESCRIPTION
    By default preserves your saved accounts (~/.freehand-*) and browser profiles (browsers/).
    Pass -RemoveData to also delete browser profiles and config.json (never deletes WSL ~/.freehand-* automatically).
#>
param(
    [string]$DataDir = "",
    [string]$WslDistro = "",
    [switch]$RemoveData
)

$ErrorActionPreference = "Stop"

$UserCfg = Join-Path $env:USERPROFILE ".freehand-multi\config.json"
if ((-not $DataDir -or -not $WslDistro) -and (Test-Path $UserCfg)) {
    try {
        $cfg = Get-Content $UserCfg -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $DataDir -and $cfg.data_dir) { $DataDir = [string]$cfg.data_dir }
        if (-not $WslDistro -and $cfg.wsl_distro) { $WslDistro = [string]$cfg.wsl_distro }
    } catch {}
}
if (-not $DataDir) { $DataDir = Join-Path $env:USERPROFILE "Freehand" }
if (-not $WslDistro) { $WslDistro = "Ubuntu" }

$BinDir = Join-Path $env:USERPROFILE ".local\bin"
$cmdPatterns = @("fh-studio.cmd", "fh-menu.cmd", "fh-next.cmd", "fh-new.cmd", "fh-all.cmd", "fh-status.cmd", "fh-slot.cmd")
foreach ($i in 1..10) {
    $cmdPatterns += @("fh$i.cmd", "fh$i-cli.cmd", "fh$i-login.cmd", "fh$i-limits.cmd", "fh$i-browser.cmd")
}
foreach ($name in $cmdPatterns) {
    $p = Join-Path $BinDir $name
    if (Test-Path $p) { Remove-Item $p -Force }
}

foreach ($f in @("freehand-studio.ps1", "Freehand-Studio.cmd", "freehand-manager.ps1", "Freehand-Manager.cmd", ".fh-memory-pending")) {
    $p = Join-Path $DataDir $f
    if (Test-Path $p) { Remove-Item $p -Force }
}

if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
    # Remove only extension-owned links and code, never WSL conversations.
    & wsl.exe -d $WslDistro -- sh -c 'ext="$HOME/.local/share/fh-agents"; if [ -f "$ext/.fh-menu-mode" ] && [ -f "$ext/install-chat.py" ]; then python3 "$ext/install-chat.py" Isolated; fi'
    if ($LASTEXITCODE -ne 0) { Write-Warning "Could not remove the optional WSL chat extension." }
    & wsl.exe -d $WslDistro -- sh -c 'dir="$HOME/.local/share/fh-studio"; rm -f "$dir/studio.py" "$dir/studio.css" "$dir/studio.js" "$dir/web_language.py"; rmdir "$dir" 2>/dev/null || true'
    & wsl.exe -d $WslDistro -- sh -c 'rm -f "$HOME/.local/bin/fh-freehand-web" "$HOME/.local/bin/fh-open-browser" "$HOME/.local/bin/fh-slot" "$HOME/.local/bin/fh-slots-json" "$HOME/.local/bin/fh-refresh-limits" "$HOME/.local/bin/fh-status" "$HOME/.local/bin/fh-stop" "$HOME/.local/bin/fh-reset" "$HOME/.local/bin/fh-profile" "$HOME/.local/bin/fh-usage-stats" "$HOME/.local/bin"/fh[0-9]* "$HOME/.local/bin"/chrome-fh[0-9]*' 2>$null
}

if ($RemoveData) {
    $browsersDir = Join-Path $DataDir "browsers"
    if (Test-Path $browsersDir) { Remove-Item $browsersDir -Recurse -Force }
    $cfgInData = Join-Path $DataDir "config.json"
    if (Test-Path $cfgInData) { Remove-Item $cfgInData -Force }
    if (Test-Path $UserCfg) { Remove-Item $UserCfg -Force }
    Write-Host "Removed launchers, config, and browser profiles. WSL ~/.freehand-* folders were kept intact." -ForegroundColor Yellow
} else {
    Write-Host "Removed launchers and manager scripts. Your accounts (~/.freehand-*) and browser profiles were preserved." -ForegroundColor Green
}
