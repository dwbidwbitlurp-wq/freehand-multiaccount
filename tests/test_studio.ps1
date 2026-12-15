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
        $_.Name -in 'Format-LimitsSummary','Format-WindowLabel','Format-ResetLeft','Update-ProfileWindows','Has-LinkedLimits','Test-LimitsDue','Receive-BackgroundLimits','Test-SlotAvailable','Test-EmptySlot','Test-CanLinkLimits','Get-NextReadySlot'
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
    if (Test-Path "$ConfigPath.fail") { throw 'Mock WSL error' }
    $script:SlotCount=$Count
    foreach ($n in 1..$Count) {
        if (($n -eq 4 -and (Test-Path "$ConfigPath.cleared")) -or $n -gt 12 -or ($n -eq 11 -and (Test-Path "$ConfigPath.empty"))) {
            [pscustomobject]@{Slot=$n;Configured=$false;Running=$false;SignedIn=$false;WindowState='closed';Email='';Limits=@{state='unlinked'}}
            continue
        }
        [pscustomobject]@{Slot=$n;ResetStamp='3-0-4-10';Configured=$true;Running=$false;SignedIn=$true;WindowState='closed';Email="demo$n@example.com";
        Limits=@{state='ok';stale=($n -ne 4);checked=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds();windows=@(@{remaining_percent=55;minutes=300;resets_at=0})}}
    }
}
function Start-BackgroundLimitsRefresh {
    $script:LimitsOutput=[Threading.Tasks.Task]::FromResult('[{"slot":1,"limits":{"state":"denied"}}]')
    $script:RefreshDeadline=[datetime]::UtcNow.AddSeconds(10)
    [pscustomobject]@{HasExited=$true;ExitCode=0}
}
function Reset-MenuProfile($Target) {
    if ($Target.Slot -ne 4) { throw 'Wrong reset target' }
    Set-Content -LiteralPath "$ConfigPath.cleared" -Value '1'
    return 'cleared:4'
}
function Stop-BackgroundProcess {}
function Sync-WslSlotCount {}
function Save-Config($Path,$Cfg) { $script:saved = $Cfg | ConvertTo-Json | ConvertFrom-Json }
function Get-NextReadySlot { param($Slots,$After) $Slots[3] }
function Open-Slot { param($Slot,$Mode,$AlreadyRunning,$SignedIn) "mock $Slot $Mode" }
'@
    Set-Content (Join-Path $dir 'freehand-manager.ps1') ($mock + "`n" + ($safe.Extent.Text -join "`n")) -Encoding UTF8
    $source = Get-Content (Join-Path $root 'freehand-studio.ps1') -Raw -Encoding UTF8
    $marker = '[void]$win.ShowDialog()'
    if (!$source.Contains($marker)) { throw 'Missing dialog marker' }
    $probe = @'
$win.ShowActivated=$false; $win.ShowInTaskbar=$false; $win.Opacity=0
if ($ui.BlankTitle.Text -ne 'Загружаем профили…' -or $ui.Found.Text -or $ui.NewSlot.IsEnabled) { throw 'False empty state before first frame' }
Set-Content "$path.fail" '1'
$win.Show()
try {
    $timer.Stop()
    if (!$jobPS) { Invoke-StudioWork opening }
    if (!$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Worker timeout' }
    Complete-StudioWork
    if ($ui.BlankTitle.Text -ne 'Не удалось загрузить профили' -or $ui.Found.Text) { throw 'Failed loading is not an empty list' }
    Remove-Item "$path.fail"
    Request-Refresh
    if ($ui.BlankTitle.Text -ne 'Загружаем профили…' -or !$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Retry loading' }
    Complete-StudioWork
    if ($ui.Blank.Visibility -ne 'Collapsed' -or !$ui.NewSlot.IsEnabled -or $ui.Found.Text -ne '12') { throw 'Loaded state' }
    $ui.Search.Text = 'not-in-the-list'
    if ($ui.BlankTitle.Text -ne 'Ничего не найдено' -or $ui.Blank.Visibility -ne 'Visible') { throw 'Empty search' }
    $ui.Search.Clear()
    if ($ui.Profiles.Items.Count -ne 12 -or $rows[0].Five.Value -ne 55) { throw "Rows: $($ui.Note.Text)" }
    $win.UpdateLayout()
    if ($win.Background.ToString() -ne '#FF10131A' -or $script:Cfg.studio_theme -ne 'dark') { throw 'Default theme' }
    if (!$ui.RefreshGlyph.RenderTransform.HasAnimatedProperties -or $ui.Refresh.Tag -ne 'busy') { throw 'No opening animation' }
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
    Press $ui.Theme
    if ($script:saved.studio_theme -ne 'light' -or $win.Background.ToString() -ne '#FFF7F8FA' -or $rows[0].AccountColor.ToString() -ne '#FF202633') { throw 'Light theme' }
    Press $ui.Theme
    if ($script:saved.studio_theme -ne 'dark' -or $rows[0].AccountColor.ToString() -ne '#FFF0F3FC') { throw 'Dark theme' }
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
    if ($rowMenu.Items[1].IsEnabled -or $rowMenu.Items[1].Visibility -ne 'Collapsed') {throw 'Duplicate link menu'}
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
    if ($ui.RefreshGlyph.RenderTransform.HasAnimatedProperties -or $ui.Refresh.Tag) { throw 'Refresh did not stop' }
    Press $ui.Refresh
    $firstJob = $jobPS
    Press $ui.Refresh
    if (!$ui.RefreshGlyph.RenderTransform.HasAnimatedProperties -or $jobPS -ne $firstJob) { throw 'Duplicate refresh' }
    if (!$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Manual refresh timeout' }
    Complete-StudioWork
    Request-Refresh
    if ($jobPS -or !$refreshProc) { throw 'Repeated F5' }
    $script:RefreshDeadline=[datetime]::MinValue
    Update-StudioTick
    if ($ui.Refresh.Tag -or $refreshProc -or $script:LimitsWarning -notmatch 'Тайм-аут') {throw 'Timeout animation'}
    $script:NextLimitsAt=[datetime]::MinValue
    Update-StudioTick
    if (!$ui.RefreshGlyph.RenderTransform.HasAnimatedProperties) {throw 'No auto animation'}
    Update-StudioTick
    if ($ui.Refresh.Tag -or $script:LimitsWarning) {throw 'Automatic completion'}
    $ui.Search.Text='#12'
    if ($ui.Profiles.Items.Count -ne 1 -or $ui.Profiles.SelectedItem.Id -ne 12) { throw 'Search' }
    $ui.Auto.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
    if ($script:AutoLimits) { throw 'Pause' }
    $slots[3].Limits = $readyLimits
    Invoke-Quick
    if (!$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Launch timeout' }
    Complete-StudioWork
    if ($ui.Note.Text -ne 'mock 4 smart') { throw 'Quick' }

    $labels = @{banned='заблокирован'; suspended='приостановлено'; deactivated='деактивирован'; subscription_expired='подписки истёк';
        denied='Нет доступа'; throttled='пауза'; error='временно недоступны'; signed_out='повторный вход'; unlinked='не подключены'}
    $item = $slots[0]
    foreach ($state in $labels.Keys) {
        $item.Limits = @{state=$state}
        $row = New-StudioRow $item
        Update-RowMenu $item
        if ($row.Quotas -ne 'Collapsed' -or $row.Message -notmatch $labels[$state]) {throw "Status missing: $state"}
        if ($state -ne 'banned' -and $row.Message -match 'заблокирован') {throw 'False ban label'}
        if ($rowMenu.Items[1].IsEnabled -ne ($state -in 'signed_out','unlinked')) {throw "Link eligibility: $state"}
    }
    $item.SignedIn=$false; $item.Limits=@{state='unlinked'}
    if (Test-CanLinkLimits $item) {throw 'Not signed in'}
    $item.SignedIn=$true
    $item.Limits=@{state='error';last_ok=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds();detail='timeout';windows=$readyLimits.windows}
    $row = New-StudioRow $item
    if ($row.Plan -notmatch 'Сбой' -or $row.Details -notmatch 'время ожидания' -or $row.Five.Color -ne $win.Resources['Stale']) {throw 'Cached error visibility'}
    $item.Limits=@{state='ok';windows=@(@{minutes=300;remaining_percent=0})}
    $row = New-StudioRow $item
    if ($row.Five.Percent -ne '0%' -or $row.Message -or (Test-CanLinkLimits $item)) {throw 'Zero is not a ban or logout'}

    # '+' only uses unconfigured slots; recheck on the worker and never open a changed profile.
    function Confirm-Studio($question) {return $script:confirmAdd}
    function Finish-TestWork {
        if (!$jobPS -or !$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'Empty slot worker timeout' }
        Complete-StudioWork
    }
    $script:confirmAdd=$false
    Press $ui.NewSlot
    if ($jobPS -or $script:SlotCount -ne 12) {throw 'Confirmation ignored'}
    $slots[10].Email=''; $slots[10].SignedIn=$false; $slots[10].Configured=$false; $slots[10].Limits=@{state='unlinked'}
    Press $ui.NewSlot
    Finish-TestWork
    if ($ui.Note.Text -notmatch 'не подтверждён') {throw 'Opened a stale empty slot'}
    Set-Content -LiteralPath "$ConfigPath.empty" -Value '1'
    Invoke-StudioWork cache
    Finish-TestWork
    Press $ui.NewSlot
    Finish-TestWork
    if ($ui.Note.Text -ne 'mock 11 smart' -or $script:SlotCount -ne 12) { throw "Existing empty slot: $($ui.Note.Text)" }
    Remove-Item -LiteralPath "$ConfigPath.empty"
    Invoke-StudioWork cache
    Finish-TestWork
    $script:confirmAdd=$true
    Press $ui.NewSlot
    Finish-TestWork
    if ($ui.Note.Text -ne 'mock 13 smart' -or $script:SlotCount -ne 13 -or $script:saved.slot_count -ne 13) {throw "Add and open: $($ui.Note.Text)"}

    # Exercise the actual routed menu commands; none may touch a live profile.
    $script:events = @()
    function Open-StudioSlot($item) { $script:events += "open:$($item.Slot)" }
    function Start-StudioConsole([int]$LinkId) { $script:events += "console:$LinkId" }
    function Request-Stop($target) { $script:events += "stop:$target" }
    function Save-Config($Path,$Cfg) { $script:events += "mode:$($Cfg.default_mode)" }
    function Confirm-Studio($question) { return $true }
    $slots[1].Running = $true
    $slots[1].Limits = @{state='unlinked'}
    Show-StudioRows -Rebuild
    $win.UpdateLayout()
    Press (Find-RowButton ($ui.Profiles.ItemContainerGenerator.ContainerFromIndex(1)) 'actions')
    $rowMenu.IsOpen = $false
    $slots[1].Limits = @{state='pending'}
    Show-StudioRows -Rebuild
    $rowMenu.Items[1].RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.MenuItem]::ClickEvent))
    if ($script:events.Count) {throw 'Stale menu could connect twice'}
    $slots[1].Limits = @{state='unlinked'}
    Update-RowMenu $slots[1]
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

    function Confirm-Studio($question) { $script:resetQuestion=$question; return $script:approveReset }
    $script:approveReset=$false
    $script:actionSlot=4
    $slots[3].WindowState='closed'
    $slots[1].WindowState='open'
    Update-RowMenu $slots[3]
    Press $rowMenu.Items[4]
    if ($jobPS -or $resetQuestion) {throw 'Must close the browser group first'}
    $slots[1].WindowState='closed'
    Press $rowMenu.Items[4]
    if ($jobPS -or $resetQuestion -notmatch '#4' -or $resetQuestion -notmatch 'demo4@example.com') {throw "Reset cancellation or target: note=$($ui.Note.Text) question=$resetQuestion job=$jobPS refresh=$refreshProc"}
    $script:approveReset=$true
    $slots[3].Running=$true
    Press $rowMenu.Items[4]
    if ($jobPS) {throw 'Clearing active profile allowed'}
    $slots[3].Running=$false
    $ui.Profiles.SelectedIndex=0
    Press $rowMenu.Items[4]
    Finish-TestWork
    if ($ui.Note.Text -ne 'cleared:4' -or !(Test-EmptySlot $slots[3]) -or !$slots[0].Configured) { throw 'Wrong slot cleared' }
    Update-RowMenu $slots[3]
    if ($rowMenu.Items[4].IsEnabled -or $rowMenu.Items[4].Visibility -ne 'Collapsed') { throw 'Empty profile reset available' }
    Write-Output 'OK: reset confirmation, cancellation, active slot and selected profile isolation'

} finally { $win.Close() }
'@
    $copy = Join-Path $dir 'studio.ps1'
    Set-Content $copy ($source.Replace($marker,"`n$probe`n")) -Encoding UTF8
    & $copy -ConfigPath (Join-Path $dir 'demo.json')
    'OK: Studio WPF (isolated)'
} finally { Remove-Item -LiteralPath $dir -Recurse -Force }
