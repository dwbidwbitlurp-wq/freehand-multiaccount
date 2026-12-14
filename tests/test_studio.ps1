#requires -Version 5.1
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use powershell.exe -STA' }
$dir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
[void](New-Item -ItemType Directory -Path $dir)
try {
    # Never import the installed manager. Only copy pure function definitions from its AST.
    $root = Join-Path $PSScriptRoot '..\windows'
    $tokens = $errors = $null
    $ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $root 'freehand-manager.ps1'),[ref]$tokens,[ref]$errors)
    $safe = $ast.EndBlock.Statements | Where-Object {
        $_ -is [Management.Automation.Language.FunctionDefinitionAst] -and
        $_.Name -in 'Format-LimitsSummary','Format-WindowLabel','Format-ResetLeft','Update-ProfileWindows','Has-LinkedLimits','Test-LimitsDue','Receive-BackgroundLimits','Test-SlotAvailable','Get-NextReadySlot'
    }
    $mock = @'
param($ConfigPath,[switch]$LibraryOnly)
if (!$LibraryOnly -or !$ConfigPath) { throw 'Library required' }
$script:CfgFile=$ConfigPath
$script:Cfg=@{default_mode='smart';slot_count=12}
$script:SlotCount=12
$script:RecheckServersAt=[datetime]::MaxValue
$script:StartingSlots=@{}; $script:StartingServers=@{}
function Get-ProfileWindows { @{2=$true} }
function Get-SlotsState {
    param($Count,[switch]$CacheOnly)
    if (!$CacheOnly) { throw 'Cache only' }
    foreach ($n in 1..$Count) {
        [pscustomobject]@{Slot=$n;Configured=$true;Running=$false;SignedIn=$true;WindowState='closed';Email="demo$n@example.com";
        Limits=@{state='ok';stale=($n -ne 4);checked=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds();windows=@(@{remaining_percent=55;minutes=300;resets_at=0})}}
    }
}
function Start-BackgroundLimitsRefresh {
    $script:LimitsOutput=[Threading.Tasks.Task]::FromResult('[{"slot":1,"limits":{"state":"denied"}}]')
    $script:RefreshDeadline=[datetime]::UtcNow.AddSeconds(10)
    [pscustomobject]@{HasExited=$true;ExitCode=0}
}
function Stop-BackgroundProcess {}
function Get-NextReadySlot { param($Slots,$After) $Slots[3] }
function Open-Slot { param($Slot,$Mode,$AlreadyRunning,$SignedIn) "mock $Slot $Mode" }
'@
    Set-Content (Join-Path $dir 'freehand-manager.ps1') ($mock + "`n" + ($safe.Extent.Text -join "`n")) -Encoding UTF8
    $source = Get-Content (Join-Path $root 'freehand-studio.ps1') -Raw -Encoding UTF8
    $marker = '[void]$win.ShowDialog()'
    if (!$source.Contains($marker)) { throw 'Missing dialog marker' }
    $probe = @'
$win.ShowActivated=$false; $win.ShowInTaskbar=$false; $win.Opacity=0
$win.Show()
try {
    $timer.Stop()
    if (!$jobPS) { Invoke-StudioWork opening }
    if (!$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Worker timeout' }
    Complete-StudioWork
    if ($ui.Profiles.Items.Count -ne 12 -or $rows[0].Meters[0].Value -ne 55) { throw "Rows: $($ui.Note.Text)" }
    $win.UpdateLayout()
    if (!$ui.Profiles.ItemContainerGenerator.ContainerFromIndex(0)) { throw 'WPF template' }
    $readyLimits = $slots[3].Limits
    Invoke-Quick
    if (!$script:pendingReady -or $jobPS) {throw 'Launch was not deferred'}
    Invoke-Quick
    if ($script:pendingReady) {throw 'Cancelled pending launch was not cleared'}
    Update-StudioTick
    if ($slots[0].Limits.state -ne 'denied') { throw 'Refresh' }
    $ui.Search.Text='#12'
    if ($ui.Profiles.Items.Count -ne 1 -or $ui.Profiles.SelectedItem.Number -ne '#12') { throw 'Search' }
    $ui.Auto.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
    if ($script:AutoLimits) { throw 'Pause' }
    $slots[3].Limits = $readyLimits
    Invoke-Quick
    if (!$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Launch timeout' }
    Complete-StudioWork
    if ($ui.Note.Text -ne 'mock 4 smart') { throw 'Quick' }
} finally { $win.Close() }
'@
    $copy = Join-Path $dir 'studio.ps1'
    Set-Content $copy ($source.Replace($marker,"`n$probe`n")) -Encoding UTF8
    & $copy -ConfigPath (Join-Path $dir 'demo.json')
    'OK: Studio WPF (isolated)'
} finally { Remove-Item -LiteralPath $dir -Recurse -Force }
