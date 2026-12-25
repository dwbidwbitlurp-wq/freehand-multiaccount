<#
.SYNOPSIS
    Automated tests for Windows PowerShell scripts (AST parse, formatting, pagination, config).
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Assert-Eq {
    param($Actual, $Expected, [string]$Msg)
    if ($Actual -ne $Expected) {
        throw "ASSERT FAILED ($Msg): expected '$Expected', got '$Actual'"
    }
}

Write-Host "[1/4] Parsing all PowerShell scripts..." -ForegroundColor Cyan
$psFiles = @(
    (Join-Path $RepoRoot "install.ps1"),
    (Join-Path $RepoRoot "uninstall.ps1"),
    (Join-Path $RepoRoot "windows\freehand-manager.ps1"),
    (Join-Path $RepoRoot "windows\freehand-studio.ps1")
)
foreach ($f in $psFiles) {
    $tokens = $null; $errors = $null
    [System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$tokens, [ref]$errors) | Out-Null
    if ($errors.Count -gt 0) {
        $errors | Format-List
        throw "Syntax error in $f"
    }
    Write-Host "  OK: $(Split-Path -Leaf $f)" -ForegroundColor Green
}

Write-Host "[2/4] Testing limit & countdown formatters..." -ForegroundColor Cyan
$src = Get-Content (Join-Path $RepoRoot "windows\freehand-manager.ps1") -Raw -Encoding UTF8
$sIdx = $src.IndexOf("function Format-WindowLabel")
$eIdx = $src.IndexOf("function Get-SlotsState")
Invoke-Expression ($src.Substring($sIdx, $eIdx - $sIdx))

Assert-Eq (Format-WindowLabel 300) "5ч" "300 mins -> 5ч"
Assert-Eq (Format-WindowLabel 10080) "Нед" "10080 mins -> Нед"
Assert-Eq (Format-WindowLabel 1440) "1д" "1440 mins -> 1д"
Assert-Eq (Format-WindowLabel 45) "45м" "45 mins -> 45м"

$now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
Assert-Eq (Format-ResetLeft ($now - 5)) "сброшен" "past reset"

$okSlot = [PSCustomObject]@{
    Slot = 1; SignedIn = $true; Email = "user@example.com"
    Limits = [PSCustomObject]@{
        state = "ok"; checked = $now; plan = "plus"; codex_email = "user@example.com"
        windows = @(
            [PSCustomObject]@{ id = "primary"; minutes = 300; used_percent = 12.0; remaining_percent = 88.0; resets_at = ($now + 3 * 3600 + 25 * 60) },
            [PSCustomObject]@{ id = "secondary"; minutes = 10080; used_percent = 35.0; remaining_percent = 65.0; resets_at = ($now + 4 * 86400 + 6 * 3600) }
        )
    }
}
$rOk = Format-LimitsSummary -SlotObj $okSlot -IsRefreshing:$false
Assert-Eq $rOk.Color "Green" "healthy color"
if ($rOk.Text -notmatch "^\[plus\] 5ч: ост\.88% \(3ч 2[45]м\) \| Нед: ост\.65% \(4д [56]ч\)$") {
    throw "Unexpected healthy summary: $($rOk.Text)"
}

foreach ($sample in @(
    @{checked=$now; stale=$true}, @{checked=($now - 120)}, @{checked=($now + 60)},
    @{checked='invalid'}, @{checked=$null}, @{checked=$now; disabled=$true}
)) {
    $sampleSlot = @{ Disabled=$sample.disabled; Limits=@{state='ok'; checked=$sample.checked; stale=$sample.stale; windows=$okSlot.Limits.windows} }
    $summary = Format-LimitsSummary $sampleSlot
    Assert-Eq $summary.Color 'DarkGray' 'cached quota cannot look healthy'
    if (!$summary.Text.StartsWith('Кэш · ')) { throw 'Missing cache label' }
}

$rRef = Format-LimitsSummary -SlotObj $okSlot -IsRefreshing:$true -Spinner "/"
if ($rRef.Text -notmatch "\[обн\. /\]$") { throw "Missing refresh indicator: $($rRef.Text)" }

$pendingSlot = [PSCustomObject]@{ Slot = 2; SignedIn = $true; Email = "u@example.com"; Limits = [PSCustomObject]@{ state = "pending" } }
$rPend = Format-LimitsSummary -SlotObj $pendingSlot -IsRefreshing:$true -Spinner "-"
Assert-Eq $rPend.Text "Лимиты: [обн. -]" "pending refreshing text"

$limitSlot = [PSCustomObject]@{
    Slot = 3; SignedIn = $true; Email = "u@example.com"
    Limits = [PSCustomObject]@{
        state = "ok"; checked = $now; plan = "pro"; codex_email = "u@example.com"
        windows = @([PSCustomObject]@{ id = "primary"; minutes = 300; used_percent = 100.0; remaining_percent = 0.0; resets_at = ($now + 42 * 60) })
    }
}
$rLim = Format-LimitsSummary -SlotObj $limitSlot
Assert-Eq $rLim.Color "Red" "exhausted color"
if ($rLim.Text -notmatch "ЛИМИТ") { throw "Missing LIMIT tag: $($rLim.Text)" }

$mismatchSlot = [PSCustomObject]@{
    Slot = 4; SignedIn = $true; Email = "one@example.com"
    Limits = [PSCustomObject]@{
        state = "ok"; plan = "plus"; codex_email = "other@example.com"
        windows = @([PSCustomObject]@{ id = "primary"; minutes = 300; used_percent = 1.0; remaining_percent = 99.0; resets_at = ($now + 3600) })
    }
}
$rMis = Format-LimitsSummary -SlotObj $mismatchSlot
Assert-Eq $rMis.Color "Red" "mismatch color"
if ($rMis.Text -notmatch "другая почта") { throw "Missing mismatch warning: $($rMis.Text)" }
& {
    # Exercise LibraryOnly with an isolated config and no real WSL calls.
    $fixture = Join-Path $PSScriptRoot ('.language-' + [guid]::NewGuid().ToString('N') + '.json')
    function wsl.exe {
        if ($args[0] -eq '-l') { return 'Synthetic' }
        $script:syncCommand = $args[-1]
    }
    try {
        . (Join-Path $RepoRoot 'windows\freehand-manager.ps1') -ConfigPath $fixture -LibraryOnly
        Assert-Eq $script:Cfg.ui_language 'ru' 'language default'
        foreach ($lang in 'en','ru') {
            Set-FhLanguage -Language $lang
            Assert-Eq (Load-Config $fixture).ui_language $lang 'saved language'
            if (!$script:syncCommand.EndsWith("sh -s -- $lang")) { throw 'Incorrect WSL language' }
            if ($lang -eq 'en') {
                Assert-Eq (Format-WindowLabel 300) '5h' 'English hours'
                Assert-Eq (Format-ResetLeft ($now - 5)) 'reset' 'English reset'
                foreach ($state in 'denied','signed_out','unlinked','error','pending','missing','banned','deactivated','suspended','subscription_expired','throttled') {
                    $summary = Format-LimitsSummary @{Slot=2; SignedIn=$true; Limits=@{state=$state}}
                    if (!$summary.Text -or $summary.Text -match '[А-Яа-яЁё]') { throw "Not localized: $state" }
                }
                if ((Format-LimitsSummary $okSlot).Text -notmatch '5h: 88% left.*Week: 65% left') { throw 'English quota' }
            }
        }
        $rejected = $false
        try { Set-FhLanguage -Language 'en;bad' } catch { $rejected = $true }
        Assert-Eq $rejected $true 'reject invalid language'
        [IO.File]::WriteAllText($fixture, '{"ui_language":"bad"}')
        Assert-Eq (Load-Config $fixture).ui_language 'ru' 'invalid config fallback'
    } finally { [IO.File]::Delete($fixture) }
}
Write-Host "  OK: all formatter cases passed." -ForegroundColor Green

Write-Host "[3/4] Testing pagination helpers..." -ForegroundColor Cyan
$pIdx = $src.IndexOf("function Get-PageCount")
$pEnd = $src.IndexOf("function Render-MetaLine")
Invoke-Expression ($src.Substring($pIdx, $pEnd - $pIdx))

Assert-Eq (Get-PageCount -Total 10 -Size 10) 1 "10 slots -> 1 page"
Assert-Eq (Get-PageCount -Total 11 -Size 10) 2 "11 slots -> 2 pages"
Assert-Eq (Get-PageCount -Total 25 -Size 10) 3 "25 slots -> 3 pages"
$arr = 1..25
Assert-Eq (Get-PageSlice -AllSlots $arr -Page 0 -Size 10).Count 10 "page 0 count"
Assert-Eq (Get-PageSlice -AllSlots $arr -Page 2 -Size 10).Count 5 "page 2 count"
Assert-Eq (Get-PageSlice -AllSlots $arr -Page 2 -Size 10)[0] 21 "page 2 starts at 21"
Write-Host "  OK: pagination passed." -ForegroundColor Green

Write-Host "[4/4] Scanning repository for accidental secrets or hardcoded user paths..." -ForegroundColor Cyan
$allTracked = Get-ChildItem $RepoRoot -Recurse -File | Where-Object { $_.FullName -notmatch '\\\.git\\' -and $_.Name -ne 'test_manager.ps1' }
$badPatterns = @(
    '(?i)C:\\Users\\(?!(<User>|User|Name)\b)[A-Za-z0-9._-]+',
    '(?i)/home/(?!(<user>|user|alice|bob)\b)[A-Za-z0-9._-]+',
    'gh[opsu]_[A-Za-z0-9]{20,}',
    'sk-[A-Za-z0-9_-]{20,}',
    'eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}',
    '[A-Za-z0-9._%+-]+@(?!example\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
)
foreach ($file in $allTracked) {
    $txt = Get-Content $file.FullName -Raw -Encoding UTF8
    foreach ($rx in $badPatterns) {
        if ($txt -match $rx) {
            throw "Potential secret/PII match '$($Matches[0])' found in $($file.FullName)"
        }
    }
}
Write-Host "  OK: zero secrets, personal emails, or hardcoded user paths found." -ForegroundColor Green
Write-Host "All Windows tests passed!" -ForegroundColor Green
