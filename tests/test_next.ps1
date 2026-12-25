$ErrorActionPreference = 'Stop'
function wsl.exe { if ($args[0] -ne '-l') { throw 'Unexpected WSL call' }; 'TestDistro' }
function Start-Process { throw 'Unexpected launch' }
. (Join-Path $PSScriptRoot '..\windows\freehand-manager.ps1') -LibraryOnly -ConfigPath (Join-Path $PSScriptRoot 'nonexistent-test-config.json')

function New-TestSlot([int]$Id) {
    [pscustomobject]@{
        Slot=$Id; SignedIn=$true; Email='test@example.com'; WindowState='closed'; Running=$false
        Limits=@{
            state='ok'; checked=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); stale=$false
            codex_email=' TEST@example.com '
            windows=@(@{minutes=300; remaining_percent=10.1}, @{minutes=10080; remaining_percent=100})
        }
    }
}
function Assert-Next($Items, $After, $Expected, $Label) {
    $actual = Get-NextReadySlot -Slots $Items -After $After
    if ($actual.Slot -ne $Expected) { throw "${Label}: expected '$Expected', got '$($actual.Slot)'" }
}

$items = @((New-TestSlot 11), (New-TestSlot 2), (New-TestSlot 7))
Assert-Next $items 0 2 'numeric sort'
Assert-Next $items 2 7 'rotation'
Assert-Next $items 8 11 'gap'
Assert-Next $items 11 2 'wrap'
$items[1].WindowState = 'starting'
$items[2].WindowState = 'open'
$items[0].Running = $true
Assert-Next $items 11 11 'closed window with running server'
$items[0].WindowState = 'unknown'
Assert-Next $items 0 $null 'none available'
Assert-Next @() 0 $null 'empty'

foreach ($index in 0,1) {
    $s = New-TestSlot 1
    $s.Limits.windows = @($s.Limits.windows[$index])
    Assert-Next $s 0 1 'single available window'
    foreach ($value in 0,10,9.9,-1,101,'bad',$null) {
        $s = New-TestSlot 1
        $s.Limits.windows[$index].remaining_percent = $value
        Assert-Next $s 0 $null "invalid quota $index / $value"
    }
}
foreach ($change in @(
    { $s.SignedIn = $false }, { $s.Limits = $null }, { $s.Limits.windows = @() },
    { $s.Limits.windows = @(@{minutes=60; remaining_percent=90}) },
    { $s.Limits.state = 'pending' }, { $s.Limits.state = 'error'; $s.Limits.last_ok = $s.Limits.checked },
    { $s.Limits.stale = $true }, { $s.Limits.checked -= 120 }, { $s.Limits.checked += 60 },
    { $s.Limits.checked = $null }, { $s.Limits.checked = 'bad' },
    { $s.Limits.codex_email = 'other@example.com' }
)) {
    $s = New-TestSlot 1
    & $change
    Assert-Next @($s, (New-TestSlot 2)) 0 2 $change
}
# Simulate a completed check superseding the initial cache.
$items = @((New-TestSlot 1), (New-TestSlot 2))
$items[1].Limits.state = 'pending'
$rows = @(@{slot=1; limits=@{state='error'}}, @{slot=2; limits=(New-TestSlot 2).Limits})
$reply = New-Object System.Threading.Tasks.TaskCompletionSource[string]
$reply.SetResult(($rows | ConvertTo-Json -Depth 6 -Compress))
Receive-BackgroundLimits $items 0 $reply.Task
Assert-Next $items 0 2 'use refreshed quotas'

function Assert-Any($Items, $After, $Expected, $Label) {
    $actual = Get-AnyLaunchSlot -Slots $Items -After $After
    $got = if ($actual) { $actual.Slot } else { $null }
    if ($got -ne $Expected) { throw "${Label}: expected '$Expected', got '$got'" }
}
$empty = [pscustomobject]@{ Slot=1; SignedIn=$false; Disabled=$false; Email=''; WindowState='closed'; Running=$false; Limits=@{state='unlinked'} }
$openLow = [pscustomobject]@{ Slot=2; SignedIn=$true; Disabled=$false; Email='a@example.com'; WindowState='open'; Running=$true; Limits=@{state='ok'; windows=@(@{minutes=300;remaining_percent=100},@{minutes=10080;remaining_percent=0})} }
$closedLow = [pscustomobject]@{ Slot=3; SignedIn=$true; Disabled=$false; Email='b@example.com'; WindowState='closed'; Running=$false; Limits=@{state='ok'; windows=@(@{minutes=300;remaining_percent=100},@{minutes=10080;remaining_percent=1})} }
$closedOver10 = [pscustomobject]@{ Slot=4; SignedIn=$true; Disabled=$false; Email='c@example.com'; WindowState='closed'; Running=$false; Limits=@{state='ok'; windows=@(@{minutes=300;remaining_percent=50},@{minutes=10080;remaining_percent=20})} }
$unlinked = [pscustomobject]@{ Slot=7; SignedIn=$true; Disabled=$false; Email='d@example.com'; WindowState='closed'; Running=$false; Limits=@{state='unlinked'} }
$unlinked2 = [pscustomobject]@{ Slot=8; SignedIn=$true; Disabled=$false; Email='e@example.com'; WindowState='closed'; Running=$false; Limits=@{state='unlinked'} }
$disabledOk = [pscustomobject]@{ Slot=5; SignedIn=$true; Disabled=$true; Email='f@example.com'; WindowState='closed'; Running=$false; Limits=@{state='ok'; windows=@(@{minutes=300;remaining_percent=100},@{minutes=10080;remaining_percent=100})} }
$banned = [pscustomobject]@{ Slot=6; SignedIn=$true; Disabled=$false; Email='g@example.com'; WindowState='closed'; Running=$false; Limits=@{state='banned'} }

Assert-Any @($empty, $openLow, $closedLow, $closedOver10, $disabledOk, $banned, $unlinked) 0 4 'any: >10% displayed limits first'
Assert-Any @($empty, $openLow, $closedLow, $disabledOk, $banned, $unlinked) 0 3 'any: displayed limits (even <=10%) beat unlinked'
Assert-Any @($empty, $openLow, $disabledOk, $banned, $unlinked, $unlinked2) 0 7 'any: unlinked picked when no closed displayed limits'
Assert-Any @($empty, $openLow, $disabledOk, $banned, $unlinked, $unlinked2) 7 8 'any: unlinked rotates after last'
Assert-Any @($empty, $openLow, $disabledOk, $banned) 0 2 'any: fallback to already-open enabled profile'
Assert-Any @($empty, $disabledOk, $banned) 0 $null 'any: skips empty, disabled, banned'
'OK: next slot, any-launch priority, rotation, availability, quota and freshness'
