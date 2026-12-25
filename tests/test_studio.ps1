#requires -Version 5.1
param([string]$ScreenshotDir='')
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use powershell.exe -STA' }
$capture = ''
if ($ScreenshotDir) {
    $capture = [IO.Path]::GetFullPath($ScreenshotDir)
    [void](New-Item -Path $capture -ItemType Directory -Force)
    foreach ($name in 'studio-profiles-demo.png','studio-auto-demo.png','studio-auto-advanced-demo.png','studio-stats-demo.png') {
        if (Test-Path -LiteralPath (Join-Path $capture $name)) {throw "Screenshot already exists: $name. Choose a new output directory."}
    }
}
$dir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
[void](New-Item -ItemType Directory -Path $dir)
try {
    # Never import the installed manager. Only copy pure function definitions from its AST.
    $root = Join-Path $PSScriptRoot '..\windows'
    $tokens = $errors = $null
    $ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $root 'freehand-manager.ps1'),[ref]$tokens,[ref]$errors)
    $safe = $ast.EndBlock.Statements | Where-Object {
        $_ -is [Management.Automation.Language.FunctionDefinitionAst] -and
        $_.Name -in 'Test-QuotaDisplayStale','Format-LimitsSummary','Format-WindowLabel','Format-ResetLeft','Update-ProfileWindows','Has-LinkedLimits','Test-LimitsDue','Receive-BackgroundLimits','Test-SlotAvailable','Test-EmptySlot','Test-CanLinkLimits','Get-NextReadySlot','Get-AnyLaunchSlot'
    }
    $mock = @'
param($ConfigPath,[switch]$LibraryOnly)
if (!$LibraryOnly -or !$ConfigPath) { throw 'Library required' }
$script:CfgFile=$ConfigPath
$script:Cfg=@{default_mode='smart';slot_count=12}
if ($ConfigPath -like '*.en.json') { $script:Cfg.ui_language='en' }
$script:SlotCount=12
$script:RecheckServersAt=[datetime]::MaxValue
$script:StartingSlots=@{}; $script:StartingServers=@{}
function Set-FhLanguage([ValidateSet('ru','en')]$Language) {
    $script:Cfg.ui_language=$Language
    Save-Config $script:CfgFile $script:Cfg
}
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
if ($script:Cfg.ui_language -eq 'en') {
    if ($ui.BlankTitle.Text -ne 'Loading profiles…' -or $ui.TabStats.Content -ne 'Statistics' -or $ui.ThemeName.Text -ne 'Dark') {throw 'English startup'}
    $exampleRow = New-StudioRow ([pscustomobject]@{Email='Имя@example.com';SignedIn=$true;Limits=@{state='error';detail='timeout'}})
    if ($exampleRow.Account -cne 'Имя@example.com' -or $exampleRow.Message -notmatch 'timed out.*F5') {throw 'English limits error or user data'}
    $win.Close()
    Write-Output 'OK: English startup and limits error'
    return
}
$win.ShowActivated=$false; $win.ShowInTaskbar=$false; $win.Opacity=0
$script:statsNext=$script:autoNext=[datetime]::MaxValue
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
    # Render the actual WPF client visual, not a hand-drawn reconstruction.
    # A VisualBrush captures the native layout without the OS-specific title bar.
    function Capture-Fixture([string]$Name) {
        if (!$script:FixtureCaptureDir) { return }
        $priorOpacity=$win.Opacity
        $win.Opacity=1
        try {
            $win.UpdateLayout()
            [void]$win.Dispatcher.Invoke([Windows.Threading.DispatcherPriority]::Render,[action]{})
            $content=[Windows.FrameworkElement]$win.Content
            $w=$content.ActualWidth; $h=$content.ActualHeight
            if ($w -lt 1 -or $h -lt 1) {throw 'WPF screenshot has no layout'}
            $visual=[Windows.Media.DrawingVisual]::new()
            $dc=$visual.RenderOpen()
            try {
                $bounds=[Windows.Rect]::new(0,0,$w,$h)
                $dc.DrawRectangle($win.Background,$null,$bounds)
                $brush=[Windows.Media.VisualBrush]::new($content)
                $brush.Stretch=[Windows.Media.Stretch]::Fill
                $dc.DrawRectangle($brush,$null,$bounds)
            } finally {$dc.Close()}
            $bitmap=[Windows.Media.Imaging.RenderTargetBitmap]::new([int][Math]::Ceiling($w),[int][Math]::Ceiling($h),96,96,[Windows.Media.PixelFormats]::Pbgra32)
            $bitmap.Render($visual)
            $png=[Windows.Media.Imaging.PngBitmapEncoder]::new()
            $png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
            $file=Join-Path $script:FixtureCaptureDir $Name
            $stream=[IO.File]::Open($file,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write)
            try {$png.Save($stream)} finally {$stream.Dispose()}
            Write-Output "Synthetic WPF client capture: $file"
        } finally {$win.Opacity=$priorOpacity}
    }
    function Save-FixtureScreenshot([string]$Name) {
        if (!$script:FixtureCaptureDir) { return }
        Capture-Fixture $Name
        Press $ui.LanguageSwitch
        try {
            if($Name -eq 'studio-stats-demo.png'){Show-Stats $example}
            Capture-Fixture ('en-'+$Name)
        } finally {Press $ui.LanguageSwitch}
    }
    # Actual WPF layout on synthetic data only, without provider or WSL requests.
    $slots[0] | Add-Member NoteProperty Disabled $true -Force
    $slots[0] | Add-Member NoteProperty SubscriptionExpiresAt $null -Force
    Show-StudioRows -Rebuild
    if ($rows[0].Status -ne 'Выключен' -or $rows[0].CanOpen -or ($rows[0].PSObject.Properties.Name -contains 'Expiry')) { throw 'Disabled / no expiry label' }
    if ($script:FixtureCaptureDir) {
        $oldCache=$script:InitialCache; $oldWarning=$script:LimitsWarning
        $script:InitialCache=$false; $script:LimitsWarning=''
        $savedLimits=@($slots|ForEach-Object{$_.Limits})
        $now=[DateTimeOffset]::UtcNow
        $slots[1] | Add-Member NoteProperty SubscriptionExpiresAt ($now.AddDays(17).ToUnixTimeSeconds()) -Force
        $slotTwoWindow=$slots[1].WindowState
        $slots[1].WindowState='open'
        for($i=0;$i -lt $slots.Count;$i++){
            $slots[$i].Limits=@{state='ok';plan=$(if($i -eq 2){'PRO'}else{'PLUS'});stale=$false;checked=$now.ToUnixTimeSeconds();last_ok=$now.ToUnixTimeSeconds();
                windows=@(@{minutes=300;remaining_percent=@(84,97,54,18,30,4,100,46,72,36,61,27)[$i%12];resets_at=$now.AddMinutes(30+15*$i).ToUnixTimeSeconds()},@{minutes=10080;remaining_percent=@(64,86,28,72,51,14,97,85,16,33,57,9)[$i%12];resets_at=$now.AddDays(2).AddHours(2*$i).ToUnixTimeSeconds()})}
        }
        Show-StudioRows -Rebuild
        Save-FixtureScreenshot 'studio-profiles-demo.png'
        $slots[2].Limits=@{state='denied'};$slots[3].Limits=@{state='banned'};$slots[4].Limits=@{state='subscription_expired'}
        Show-StudioRows -Rebuild
        Save-FixtureScreenshot 'studio-status.png'
        for($i=0;$i -lt $slots.Count;$i++){$slots[$i].Limits=$savedLimits[$i]}
        $slots[1].WindowState=$slotTwoWindow
        $slots[1].SubscriptionExpiresAt=$null
        $script:InitialCache=$oldCache;$script:LimitsWarning=$oldWarning
    }
    $slots[0].Disabled=$false
    Show-StudioRows -Rebuild
    $clock=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    Set-AutoData ([pscustomobject]@{
        Global=[pscustomobject]@{enabled=$false;interval=5;priority='auto';all_profiles=$true;version='demo';order=@();rows=@(
            [pscustomobject]@{n=1;key='a';available=$true;selected=$true;status='ok';ready=$true;signal=$true;left=90;five_hour=100;week=90;resets=@{five_hour=$clock+4200;week=$clock+90000}},
            [pscustomobject]@{n=2;key='b';available=$true;selected=$true;status='unlinked';ready=$true;signal=$false;left=$null},
            [pscustomobject]@{n=3;key='c';available=$true;selected=$true;status='ok';ready=$false;signal=$true;left=0;five_hour=0;week=90;resets=@{five_hour=$clock+600;week=$clock+104400}},
            [pscustomobject]@{n=4;key='d';available=$true;selected=$true;status='ok';ready=$false;signal=$true;stale=$true;left=80;five_hour=80;week=92},
            [pscustomobject]@{n=5;key='e';available=$true;selected=$true;status='error';ready=$false;signal=$true;blocked=$true;left=75}
        )}
        Chats=@([pscustomobject]@{id='synthetic-chat';title='Тестовый чат';source='chat';mode='off';version='chat';interval=0;priority='manual';order=@([pscustomobject]@{n=2;key='b'})})
    })
    Select-StudioTab auto
    if ($ui.AutoPane.Visibility -ne 'Visible' -or $ui.ProfilesPane.Visibility -eq 'Visible' -or $ui.AutoAdvanced.IsExpanded -or !$ui.AutoAll.IsChecked -or @($script:autoRows|Where-Object Selected).Count -ne 5 -or $ui.AutoInterval.SelectedItem.Tag -ne '5') { throw 'Auto defaults / compact tab' }
    if ($ui.AutoPower.Background -is [Windows.Media.LinearGradientBrush]) { throw 'Off state must not glow' }
    if(!$script:autoRows[1].Ready -or $script:autoRows[1].Status -notmatch 'Без счётчика' -or $ui.AutoReadout.Text -notmatch 'Готово: 2'){throw 'Unlinked profile missing'}
    if (@($script:autoRows|Where-Object Status -eq 'Готов').Count -ne 1 -or $script:autoRows[2].Status -notmatch 'Мало лимита' -or $script:autoRows[3].Status -notmatch 'Устаревшие' -or $script:autoRows[4].Status -notmatch 'Временный сбой') {throw 'Unknown, low, stale and temporary rows cannot look ready'}
    Press $ui.AutoPower
    if (!$script:autoDirty -or !$ui.AutoSave.IsEnabled -or $ui.AutoPower.Background -is [Windows.Media.LinearGradientBrush]) { throw 'Unsaved state must not glow' }
    $script:autoDirty=$false
    $script:autoData.Global.enabled=$true
    Set-AutoData $script:autoData
    if ($ui.AutoNote.Text -match 'Несохранённые изменения'){throw 'Stale draft label'}
    if ($ui.AutoPower.Background -isnot [Windows.Media.LinearGradientBrush]) { throw 'Confirmed Auto indicator' }
    foreach($combo in $ui.AutoInterval,$ui.AutoPriority,$ui.AutoTargets){
        $before=$combo.SelectedIndex
        $wheel=[Windows.Input.MouseWheelEventArgs]::new([Windows.Input.Mouse]::PrimaryDevice,0,-120)
        $wheel.RoutedEvent=[Windows.UIElement]::PreviewMouseWheelEvent
        $combo.RaiseEvent($wheel)
        if(!$wheel.Handled -or $before -ne $combo.SelectedIndex -or $script:autoDirty){throw 'Scroll changed policy'}
    }
    Write-Output 'OK: Closed policy selectors ignore wheel changes'
    $ui.AutoInterval.SelectedIndex=1
    if ($ui.AutoReadout.Text -notmatch 'Сохранено: 5 мин'){throw 'Stored interval missing in draft'}
    if (!$script:autoDirty -or $ui.AutoPower.Background -is [Windows.Media.LinearGradientBrush] -or $ui.AutoNote.Text -notmatch 'не подтверждено') {throw 'Edited draft indicator must be neutral until save/read'}
    $script:autoDirty=$false
    Set-AutoData $script:autoData
    if ($script:FixtureCaptureDir) {
        Save-FixtureScreenshot 'studio-auto-demo.png'
        $ui.AutoAdvanced.IsExpanded=$true
        Save-FixtureScreenshot 'studio-auto-advanced-demo.png'
        $ui.AutoAdvanced.IsExpanded=$false
    }
    if($ui.TabAuto.Foreground -isnot [Windows.Media.LinearGradientBrush]){throw 'Global Auto gradient missing'}
    $saved=$script:autoData
    Set-AutoData ([pscustomobject]@{Global=$saved.Global;Chats=@($saved.Chats[0],
      [pscustomobject]@{id='general';title='Shared';source='global';mode='off'},
      [pscustomobject]@{id='custom';title='Personal';source='chat';mode='auto';interval=5;priority='auto';order=@([pscustomobject]@{n=2;key='b'});paused_slots=@(2)})})
    if(($ui.AutoTargets.Items.Id -join ',') -ne ',custom,general,synthetic-chat' -or !$ui.AutoTargets.Items[1].Badge -or !$ui.AutoTargets.Items[2].Badge -or $ui.AutoTargets.Items[3].Badge){throw 'Chat status order'}
    $ui.AutoTargets.SelectedIndex=1
    $paused=@($script:autoRows|Where-Object N -eq 2)[0]
    if(!$paused.Selected -or $paused.Ready -or $paused.Status -notmatch 'Пауза' -or $ui.AutoInterval.SelectedItem.Tag -ne '5'){throw 'Chat hold conflicts with global row'}
    $ui.AutoTargets.SelectedIndex=2
    if(!@($script:autoRows|Where-Object N -eq 2)[0].Ready){throw 'Hold leaked to inherited chat'}
    $ui.AutoTargets.SelectedIndex=0
    Set-AutoData $saved
    # Use unsorted synthetic rows. Auto ranks match the backend; switching
    # to manual via the arrow must not sort the array a second time.
    $savedGlobal=$script:autoData
    $rankData=[pscustomobject]@{Global=[pscustomobject]@{enabled=$true;interval=5;priority='auto';all_profiles=$true;version='test';order=@();rows=@(
        [pscustomobject]@{n=1;key='a';available=$true;selected=$true;signal=$true;ready=$true;left=50;five_hour=70;week=50;ranks=@{auto=1;week=0}},
        [pscustomobject]@{n=2;key='b';available=$true;selected=$true;signal=$true;ready=$true;left=17;five_hour=100;week=17;ranks=@{auto=0;week=2}},
        [pscustomobject]@{n=3;key='c';available=$true;selected=$true;signal=$true;ready=$true;left=30;five_hour=30;week=36;ranks=@{auto=2;week=1}}
    )};Chats=@()}
    Set-AutoData $rankData
    if(($script:autoRows.N -join ',') -ne '2,1,3' -or $script:autoRows[0].Five -ne '100%'){throw 'Auto sort / percentage'}
    Set-AutoCombo $ui.AutoPriority 'week'
    if(($script:autoRows.N -join ',') -ne '1,3,2'){throw 'Week sort'}
    $ui.AutoProfiles.SelectedIndex=1;Press $ui.AutoMoveUp
    if(($script:autoRows.N -join ',') -ne '3,1,2' -or $ui.AutoPriority.SelectedItem.Tag -ne 'manual'){throw 'Manual order lost on arrow'}
    Set-AutoData $savedGlobal
    $ui.AutoTargets.SelectedIndex=1
    if ($ui.AutoInherit.Visibility -ne 'Visible' -or $ui.AutoPower.Background -is [Windows.Media.LinearGradientBrush] -or $ui.AutoInterval.SelectedItem.Tag -ne '0' -or @($script:autoRows|Where-Object Selected).Count -ne 1 -or @($script:autoRows|Where-Object Selected)[0].N -ne 2) { throw 'Independent per-chat override preserves OFF selection and interval' }
    # Global OFF with a custom order must not become all profiles / 5 min in an inherited chat.
    $g=$script:autoData.Global
    $g.enabled=$false;$g.interval=10;$g.all_profiles=$false;$g.order=@([pscustomobject]@{n=1;key='a'})
    foreach($r in $g.rows){$r.selected=$r.n -eq 1}
    Set-AutoData ([pscustomobject]@{Global=$g;Chats=@([pscustomobject]@{id='inheriting';title='Другой тестовый чат';source='global';mode='off';version='g-v1';interval=10;priority='auto';order=$g.order})})
    $ui.AutoTargets.SelectedIndex=1
    if ($ui.AutoInterval.SelectedItem.Tag -ne '10' -or $ui.AutoAll.IsChecked -or @($script:autoRows|Where-Object Selected).Count -ne 1 -or @($script:autoRows|Where-Object Selected)[0].N -ne 1) {throw 'Inherited OFF policy changed on display'}
    Press $ui.AutoPower
    if (!$ui.AutoSave.IsEnabled -or $ui.AutoInterval.SelectedItem.Tag -ne '10' -or @($script:autoRows|Where-Object Selected).Count -ne 1 -or $ui.AutoPower.Background -is [Windows.Media.LinearGradientBrush]) {throw 'Enabling inherited draft must not silently authorize new profiles'}
    $script:autoDirty=$false
    $days=@(foreach($n in 0..364){[pscustomobject]@{date=([datetime]::UtcNow.Date.AddDays($n-364)).ToString('yyyy-MM-dd');tokens=$(if($n -eq 0){$null}elseif($n -eq 364){0}else{42});partial=($n -eq 0)}})
    $script:statsData=[pscustomobject]@{schema=1;timezone='UTC';days=$days;lifetime_tokens=123;partial=$true;stale=$true;accounts=4;accounts_with_usage=3;current_accounts=2;fresh_accounts=1;streak=2;last_seen=$null}
    Show-Stats $script:statsData
    if($ui.StatsCurrent.Text -notmatch 'В архиве: 2' -or $ui.StatsMonths.Children.Count -lt 11 -or $ui.StatsToday.Text -notmatch '0 токенов' -or $ui.StatsKnown.Text -notmatch '3 из 4'){throw 'Statistics calendar or reporting coverage'}
    Select-StudioTab stats
    if($ui.TabAuto.Foreground -is [Windows.Media.LinearGradientBrush]){throw 'Global off has gradient'}
    $sample=$ui.StatsHeatmap.Children[20]
    $move=[Windows.Input.MouseEventArgs]::new([Windows.Input.Mouse]::PrimaryDevice,0)
    $move.RoutedEvent=[Windows.Input.Mouse]::MouseMoveEvent
    $sample.RaiseEvent($move)
    if($ui.StatsToday.Text -notmatch '42 токенов'){throw 'Calendar hover'}
    $leave=[Windows.Input.MouseEventArgs]::new([Windows.Input.Mouse]::PrimaryDevice,0)
    $leave.RoutedEvent=[Windows.Input.Mouse]::MouseLeaveEvent
    $ui.StatsHeatmap.RaiseEvent($leave)
    if($ui.StatsToday.Text -notmatch '0 токенов'){throw 'Calendar restore'}
    if($sample.Tag -notmatch '42 токенов' -or [Windows.Controls.ToolTipService]::GetInitialShowDelay($sample) -gt 100){throw 'Slow or incorrect calendar hover'}
    if ($ui.StatsPane.Visibility -ne 'Visible' -or $ui.StatsHeatmap.Children.Count -ne 365 -or $ui.StatsTokens.Text -ne '123' -or $ui.StatsStatus.Text -notmatch 'неполная' -or $ui.StatsHeatmap.Children[0].ToolTip -notmatch 'нет сведений' -or $ui.StatsHeatmap.Children[364].ToolTip -notmatch '0 токенов') { throw 'Statistics / missing day' }
    if ($script:FixtureCaptureDir) {
        $now=[DateTimeOffset]::UtcNow
        $demoDays=@(foreach($n in 0..364){
            $date=$now.UtcDateTime.Date.AddDays($n-364)
            $tokens=if($n -lt 44 -or ($n%29 -eq 0 -and $n -lt 353)){$null}elseif($n%7 -in 0,1 -and $n -lt 353){0}else{([int64](13000+($n*7919)%487000))*$(if($n -gt 320){2}else{1})}
            [pscustomobject]@{date=$date.ToString('yyyy-MM-dd');tokens=$tokens;partial=($null -eq $tokens -or $n%17 -eq 0)}
        })
        $sum=[long]0;foreach($day in $demoDays){if($null -ne $day.tokens){$sum+=[long]$day.tokens}}
        $example=[pscustomobject]@{schema=1;timezone='UTC';days=$demoDays;lifetime_tokens=([long]$sum+35000000);partial=$true;stale=$true;accounts=12;accounts_with_usage=10;current_accounts=8;fresh_accounts=7;cached_accounts=4;streak=12;streak_partial=$true;last_seen=$now.ToUnixTimeSeconds()}
        Show-Stats $example
        Save-FixtureScreenshot 'studio-stats-demo.png'
        Show-Stats $script:statsData
    }
    Select-StudioTab profiles
    $win.Width = $win.MinWidth; $win.Height = $win.MinHeight; $win.UpdateLayout()
    Press $ui.Settings
    $win.UpdateLayout()
    if ($ui.Options.Visibility -ne 'Visible' -or $ui.Main.IsEnabled -or !$ui.Apply.IsVisible -or !$ui.StopAll.IsVisible -or !$ui.Terminal.IsVisible) { throw 'Settings not accessible' }
    if ($ui.StopAll.TranslatePoint([Windows.Point]::new(0,0),$win.Content).Y + $ui.StopAll.ActualHeight -gt $win.Content.ActualHeight) { throw 'Settings do not fit' }
    $activeRefresh=$refreshProc
    Press $ui.LanguageSwitch
    $win.UpdateLayout()
    if ($saved.ui_language -ne 'en' -or $ui.TabProfiles.Content -ne 'Profiles' -or $ui.Heading.Text -ne 'All profiles' -or $ui.Settings.ToolTip -ne 'Settings and actions' -or $ui.Mode.ContextMenu.Items[0].Header -ne 'Smart mode') {throw 'English settings or resources'}
    if ($refreshProc -ne $activeRefresh -or $ui.Refresh.ToolTip -ne 'Refreshing limits…' -or $rows[0].Account -ne 'demo1@example.com' -or $rows[0].Status -ne 'Closed' -or $rows[0].Five.Tip -notmatch '55% left' -or $rowMenu.Items[0].Header -ne 'Open profile') {throw 'English profile row or refresh state'}
    if ($ui.StatsKnown.Text -notmatch '3 of 4' -or $ui.StatsToday.Text -notmatch '0 tokens' -or $ui.StatsHeatmap.Children[0].ToolTip -notmatch 'no data' -or $ui.StatsFootnote.ToolTip -notmatch 'Link limits') {throw 'English stats'}
    if ($ui.AutoTargets.SelectedItem.Label -ne 'Другой тестовый чат · global' -or $ui.AutoReadout.Text -notmatch '1 selected' -or $autoRows[0].Status -ne 'Ready' -or $ui.AutoInterval.SelectedItem.Tag -ne '10' -or $ui.AutoPriority.Items[0].Content -ne 'Automatic priority') {throw 'English auto settings or chat data'}
    Press $ui.LanguageSwitch
    if ($saved.ui_language -ne 'ru' -or $ui.TabProfiles.Content -ne 'Профили' -or $rows[0].Status -ne 'Закрыто' -or $autoRows[0].Status -ne 'Готов' -or $ui.StatsToday.Text -notmatch '0 токенов') {throw 'Switch back to Russian'}
    Write-Output 'OK: English and Russian Studio resources, profiles, auto and stats'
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
    if ($ui.QuickAny.Visibility -ne 'Visible') { throw 'QuickAny hidden on Profiles tab' }
    Invoke-QuickAny
    if (!$pending.AsyncWaitHandle.WaitOne(5000)) { throw 'QuickAny launch timeout' }
    Complete-StudioWork
    if ($ui.Note.Text -notmatch '^mock \d+ smart$') { throw "QuickAny: $($ui.Note.Text)" }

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

    & {
        function Test-Busy {return $false}
        function Confirm-Studio($question){$script:toggleText=$question;return $script:approveToggle}
        function Invoke-StudioWork($action,$change){$script:toggleWork=$change}
        $stub=[pscustomobject]@{CanToggle=$true;Source=[pscustomobject]@{Slot=7;Email='demo7@example.com';Disabled=$false;ResetStamp='1-2-3-4'}}
        $script:approveToggle=$false
        Request-ProfileToggle $stub
        if($script:toggleWork -or $script:toggleText -notmatch '#7 · demo7@example.com' -or $script:toggleText -notmatch 'Ждать сброса'){throw 'Disable prompt/cancel'}
        $script:approveToggle=$true
        Request-ProfileToggle $stub
        if($script:toggleWork.Slot -ne 7 -or $script:toggleWork.Enabled -or $script:toggleWork.Stamp -ne '1-2-3-4'){throw 'Disable wrong slot'}
        $script:toggleText='';$stub.Source.Disabled=$true
        Request-ProfileToggle $stub
        if(!$script:toggleWork.Enabled -or $script:toggleText){throw 'Enable should not prompt'}
        $script:focusId=$null
        Write-Output 'OK: disable confirmation, cancel and one-click enable'
    }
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
    # Pass the resolved output location as data, so spaces, apostrophes and
    # non-ASCII names cannot become PowerShell syntax in the copied test.
    $encoded=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($capture))
    $setup="`$script:FixtureCaptureDir=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('$encoded'))"
    Set-Content $copy ($source.Replace($marker,"`n$setup`n$probe`n")) -Encoding UTF8
    & $copy -ConfigPath (Join-Path $dir 'demo.en.json')
    & $copy -ConfigPath (Join-Path $dir 'demo.json')
    'OK: Studio WPF (isolated)'
} finally { Remove-Item -LiteralPath $dir -Recurse -Force }
