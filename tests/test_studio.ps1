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
    if ($ui.Profiles.Items.Count -ne 12 -or $rows[0].Five.Value -ne 55) { throw "Rows: $($ui.Note.Text)" }
    $win.UpdateLayout()
    if (!$ui.Profiles.ItemContainerGenerator.ContainerFromIndex(0)) { throw 'WPF template' }
    function Press($control) {
        if (!$control -or !$control.IsEnabled) { throw 'Missing/disabled control' }
        $event = if ($control -is [Windows.Controls.MenuItem]) { [Windows.Controls.MenuItem]::ClickEvent } else { [Windows.Controls.Button]::ClickEvent }
        $control.RaiseEvent([Windows.RoutedEventArgs]::new($event))
    }
    function Find-RowButton($node,$tag) {
        if ($node -is [Windows.Controls.Button] -and $node.Tag -eq $tag) { return $node }
        for($k=0; $k -lt [Windows.Media.VisualTreeHelper]::GetChildrenCount($node); $k++) {
            $found = Find-RowButton ([Windows.Media.VisualTreeHelper]::GetChild($node,$k)) $tag
            if ($found) { return $found }
        }
    }
    $win.Width = $win.MinWidth; $win.Height = $win.MinHeight; $win.UpdateLayout()
    Press $ui.Settings
    $win.UpdateLayout()
    if ($ui.Options.Visibility -ne 'Visible' -or $ui.Main.IsEnabled -or !$ui.Apply.IsVisible -or !$ui.StopAll.IsVisible -or !$ui.Terminal.IsVisible) { throw 'Settings not accessible' }
    if ($ui.StopAll.TranslatePoint([Windows.Point]::new(0,0),$win.Content).Y + $ui.StopAll.ActualHeight -gt $win.Content.ActualHeight) { throw 'Settings do not fit' }
    Press $ui.Dismiss
    if ($ui.Options.Visibility -ne 'Collapsed' -or !$ui.Main.IsEnabled) { throw 'Settings did not close' }
    $slots[1].Running=$true
    $slots[1].Limits.windows=@(@{minutes=10080;remaining_percent=79},@{minutes=300;remaining_percent=18})
    Show-StudioRows -Rebuild
    if ($rows[1].Status -ne 'В фоне' -or $rows[1].Five.Value -ne 18 -or $rows[1].Week.Value -ne 79) {throw 'Meter order or background status'}
    Press $ui.Filter.ContextMenu.Items[3]
    if ($ui.Profiles.Items.Count -ne 1 -or $ui.Profiles.SelectedItem.Id -ne 2) {throw 'Running servers filter'}
    $win.UpdateLayout()
    $btn=Find-RowButton ($ui.Profiles.ItemContainerGenerator.ContainerFromIndex(0)) 'actions'
    Press $btn
    if (!$rowMenu.IsOpen -or !$rowMenu.Items[3].IsEnabled -or $script:actionSlot -ne 2) { throw 'Wrong profile menu' }
    $rowMenu.IsOpen=$false
    Press $ui.Filter.ContextMenu.Items[0]
    Show-StudioRows -Rebuild -SelectId 4
    if ((Get-RowActionTarget).Slot -ne 2 -or $ui.Profiles.SelectedItem.Id -ne 4) {throw 'Action target changed during redraw'}
    $win.UpdateLayout()
    Press (Find-RowButton ($ui.Profiles.ItemContainerGenerator.ContainerFromIndex(0)) 'actions')
    if ($rowMenu.Items[3].IsEnabled -or $script:actionSlot -ne 1) {throw 'Stop should be disabled'}
    $rowMenu.IsOpen=$false
    $win.Width=992; $win.Height=696; $win.UpdateLayout()
    $readyLimits = $slots[3].Limits
    Invoke-Quick
    if (!$script:pendingReady -or $jobPS) {throw 'Launch was not deferred'}
    Invoke-Quick
    if ($script:pendingReady) {throw 'Cancelled pending launch was not cleared'}
    Update-StudioTick
    if ($slots[0].Limits.state -ne 'denied') { throw 'Refresh' }
    $ui.Search.Text='#12'
    if ($ui.Profiles.Items.Count -ne 1 -or $ui.Profiles.SelectedItem.Id -ne 12) { throw 'Search' }
    $ui.Auto.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
    if ($script:AutoLimits) { throw 'Pause' }
    $slots[3].Limits = $readyLimits
    Invoke-Quick
    if (!$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Launch timeout' }
    Complete-StudioWork
    if ($ui.Note.Text -ne 'mock 4 smart') { throw 'Quick' }

    # Exercise the actual routed menu commands; none may touch a live profile.
    $script:events = @()
    function Open-StudioSlot($item) { $script:events += "open:$($item.Slot)" }
    function Start-StudioConsole([int]$LinkId) { $script:events += "console:$LinkId" }
    function Request-Stop($target) { $script:events += "stop:$target" }
    function Save-Config($Path,$Cfg) { $script:events += "mode:$($Cfg.default_mode)" }
    function Confirm-Studio($question) { return $true }
    $slots[1].Running = $true
    Show-StudioRows -Rebuild
    $win.UpdateLayout()
    Press (Find-RowButton ($ui.Profiles.ItemContainerGenerator.ContainerFromIndex(1)) 'actions')
    $rowMenu.IsOpen = $false
    $ui.Profiles.SelectedIndex = 0
    foreach ($index in 0,1,3) { Press $rowMenu.Items[$index] }
    Press $ui.Settings
    Press $ui.Mode.ContextMenu.Items[2]
    Press $ui.Terminal
    Press $ui.Settings
    Press $ui.StopAll
    if (($events -join ',') -ne 'open:2,console:2,stop:2,mode:browser,console:0,stop:all') {
        throw "Incorrect actions: $events"
    }
    Press $ui.Settings
    Press $ui.Batch
    if (!$queue.Count -or $ui.Options.IsVisible) {throw 'Batch launch was not queued'}
    Press $ui.Settings
    Press $ui.Batch
    if ($queue.Count) {throw 'Batch launch was not cancelled'}

} finally { $win.Close() }
'@
    $copy = Join-Path $dir 'studio.ps1'
    Set-Content $copy ($source.Replace($marker,"`n$probe`n")) -Encoding UTF8
    & $copy -ConfigPath (Join-Path $dir 'demo.json')
    'OK: Studio WPF (isolated)'
} finally { Remove-Item -LiteralPath $dir -Recurse -Force }
