#requires -Version 5.1
param([string]$ConfigPath = '')

if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Запустите Studio через powershell.exe -STA.' }
Add-Type -AssemblyName PresentationFramework,PresentationCore,WindowsBase
$path = $ConfigPath
$managerFile = Join-Path $PSScriptRoot 'freehand-manager.ps1'
if (-not (Get-Command $managerFile).Parameters.ContainsKey('LibraryOnly')) { throw 'Обновите FH Menu: требуется -LibraryOnly.' }
. (Join-Path $PSScriptRoot "freehand-manager.ps1") -ConfigPath $path -LibraryOnly

[xml]$layout = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
 Title="Freehand Studio" Width="1180" Height="760" MinWidth="1010" MinHeight="610" WindowStartupLocation="CenterScreen"
 Background="#F4F6FA" Foreground="#18233B" FontFamily="Segoe UI" FontSize="14" UseLayoutRounding="True">
 <Window.Resources>
  <Style TargetType="Button">
   <Setter Property="Background" Value="White"/><Setter Property="Foreground" Value="#263657"/>
   <Setter Property="Padding" Value="14,9"/><Setter Property="Cursor" Value="Hand"/><Setter Property="FontWeight" Value="SemiBold"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="Button">
    <Border x:Name="face" CornerRadius="8" Background="{TemplateBinding Background}" Padding="{TemplateBinding Padding}">
     <ContentPresenter VerticalAlignment="Center" HorizontalAlignment="Center"/>
    </Border>
    <ControlTemplate.Triggers>
     <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="face" Property="BorderBrush" Value="#818CF8"/><Setter TargetName="face" Property="BorderThickness" Value="1"/><Setter TargetName="face" Property="Margin" Value="-1"/></Trigger>
     <Trigger Property="IsPressed" Value="True"><Setter Property="Opacity" Value="0.65"/></Trigger>
     <Trigger Property="IsEnabled" Value="False"><Setter Property="Opacity" Value="0.45"/></Trigger>
    </ControlTemplate.Triggers>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <Style x:Key="nav" TargetType="Button" BasedOn="{StaticResource {x:Type Button}}">
   <Setter Property="Background" Value="#17213B"/><Setter Property="Foreground" Value="#E3E9FB"/><Setter Property="Margin" Value="0,2"/>
  </Style>
  <Style TargetType="TextBox"><Setter Property="BorderThickness" Value="0"/><Setter Property="Padding" Value="6"/><Setter Property="VerticalContentAlignment" Value="Center"/></Style>
  <Style x:Key="small" TargetType="TextBlock"><Setter Property="FontSize" Value="12"/><Setter Property="Foreground" Value="#64748B"/></Style>
  <Style TargetType="ListBoxItem">
   <Setter Property="HorizontalContentAlignment" Value="Stretch"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="ListBoxItem">
    <Border x:Name="row" BorderThickness="1" BorderBrush="#E5EAF2" Background="White" Margin="1,3,5,3" CornerRadius="10" Padding="14,10"><ContentPresenter/></Border>
    <ControlTemplate.Triggers>
     <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="row" Property="Background" Value="#F9FAFF"/></Trigger>
     <Trigger Property="IsSelected" Value="True"><Setter TargetName="row" Property="Background" Value="#EEF2FF"/><Setter TargetName="row" Property="BorderBrush" Value="#6366F1"/></Trigger>
    </ControlTemplate.Triggers>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
 </Window.Resources>
 <Grid><Grid.ColumnDefinitions><ColumnDefinition Width="204"/><ColumnDefinition/></Grid.ColumnDefinitions>
  <DockPanel Background="#17213B" LastChildFill="False">
   <StackPanel DockPanel.Dock="Top" Margin="16,26,16,0">
    <StackPanel Orientation="Horizontal" Margin="3,0,0,30">
     <Border Background="#6366F1" CornerRadius="11" Width="42" Height="42"><TextBlock Text="FH" FontSize="19" FontWeight="Bold" Foreground="White" HorizontalAlignment="Center" VerticalAlignment="Center"/></Border>
     <StackPanel Margin="11,0"><TextBlock Text="Freehand" Foreground="White" FontSize="18" FontWeight="SemiBold"/><TextBlock Text="S T U D I O" Foreground="#AFBCDC" FontSize="11"/></StackPanel>
    </StackPanel>
    <TextBlock Text="ПРОФИЛИ" Foreground="#A6B5D6" FontSize="11" Margin="10,0,0,9"/>
    <Button Name="All" Style="{StaticResource nav}"/>
    <Button Name="Configured" Style="{StaticResource nav}"/>
    <Button Name="Opened" Style="{StaticResource nav}"/>
    <Button Name="Servers" Style="{StaticResource nav}"/>
    <Button Name="Empty" Style="{StaticResource nav}"/>
   </StackPanel>
   <StackPanel DockPanel.Dock="Bottom" Margin="16,0,16,20">
    <TextBlock Text="ЧИСЛО СЛОТОВ  ·  1–500" FontSize="11" Foreground="#A6B5D6" Margin="0,0,0,9"/>
    <DockPanel Margin="0,0,0,14"><Button Name="Apply" Content="Применить" DockPanel.Dock="Right" Background="#344364" Foreground="White" Margin="7,0,0,0"/><Border Background="White" CornerRadius="7"><TextBox Name="Amount" MaxLength="3" TextAlignment="Center" Background="Transparent"/></Border></DockPanel>
    <Button Name="Batch" Content="Открыть настроенные" Style="{StaticResource nav}" Padding="4,9"/>
    <Button Name="StopAll" Content="Остановить серверы" Style="{StaticResource nav}" Foreground="#FDA4AF" Padding="4,9"/>
    <Button Name="Terminal" Content="›_   Терминал FH" Style="{StaticResource nav}" Background="#293653"/>
   </StackPanel>
  </DockPanel>
  <Grid Grid.Column="1" Margin="24,22,24,16">
   <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
   <DockPanel>
    <Button DockPanel.Dock="Right" Name="Quick" Content="▶   Быстрый запуск    ↵" FontSize="15" Background="#4F46E5" Foreground="White" Padding="20,12" ToolTip="Enter · следующий доступный слот с актуальным остатком больше 10%"/>
    <Button DockPanel.Dock="Right" Name="NewSlot" Content="＋  Пустой слот" Margin="0,0,10,0"/>
    <TextBlock Name="Heading" FontSize="26" FontWeight="SemiBold" VerticalAlignment="Center"/>
   </DockPanel>
   <DockPanel Grid.Row="1" Margin="0,20,0,12">
    <Button DockPanel.Dock="Right" Name="Refresh" Content="↻  Обновить" ToolTip="F5 · статусы и лимиты" Margin="8,0,0,0"/>
    <Button DockPanel.Dock="Right" Name="Auto" Content="Ⅱ  Авто · 60 с" Width="138" Margin="8,0,0,0"/>
    <Button DockPanel.Dock="Right" Name="Mode" Width="182" Margin="8,0,0,0">
     <Button.ContextMenu><ContextMenu><MenuItem Name="Smart" Header="Умный режим"/><MenuItem Name="Both" Header="Freehand + ChatGPT"/><MenuItem Name="Browser" Header="Только браузер"/></ContextMenu></Button.ContextMenu>
    </Button>
    <Border Background="White" CornerRadius="8" Padding="8,0"><Grid>
     <TextBlock Name="Hint" Text="Поиск по номеру или почте    Ctrl+F" Foreground="#78869F" VerticalAlignment="Center" Margin="7,0" TextTrimming="CharacterEllipsis"/>
     <TextBox Name="Search" Background="Transparent"/>
    </Grid></Border>
   </DockPanel>
   <DockPanel Grid.Row="2" Margin="2,0,4,7"><TextBlock Name="Sync" DockPanel.Dock="Right" Style="{StaticResource small}"/><TextBlock Name="Found" Style="{StaticResource small}"/></DockPanel>
   <Grid Grid.Row="3">
    <ListBox Name="Profiles" BorderThickness="0" Background="Transparent" ScrollViewer.HorizontalScrollBarVisibility="Disabled" VirtualizingPanel.VirtualizationMode="Recycling">
     <ListBox.ItemTemplate><DataTemplate>
      <Grid><Grid.ColumnDefinitions><ColumnDefinition Width="56"/><ColumnDefinition Width="1.25*"/><ColumnDefinition Width="125"/><ColumnDefinition Width="1.45*"/></Grid.ColumnDefinitions>
       <Border Width="46" Height="38" Background="#E1E7FF" CornerRadius="8" HorizontalAlignment="Left"><TextBlock Text="{Binding Number}" Foreground="#4338CA" FontWeight="SemiBold" HorizontalAlignment="Center" VerticalAlignment="Center"/></Border>
       <StackPanel Grid.Column="1" VerticalAlignment="Center" Margin="0,0,12,0">
        <TextBlock Text="{Binding Account}" ToolTip="{Binding Account}" FontWeight="SemiBold" TextTrimming="CharacterEllipsis"/>
        <TextBlock Text="{Binding Login}" Style="{StaticResource small}" Margin="0,3,0,0"/>
       </StackPanel>
       <StackPanel Grid.Column="2" VerticalAlignment="Center"><TextBlock Text="{Binding Window}" Foreground="{Binding Ink}" FontWeight="SemiBold"/><TextBlock Text="{Binding Server}" Style="{StaticResource small}" Margin="0,3,0,0"/></StackPanel>
       <StackPanel Grid.Column="3" VerticalAlignment="Center" ToolTip="{Binding Summary}">
        <TextBlock Text="{Binding Notice}" Foreground="{Binding Tone}" TextWrapping="Wrap" FontSize="13"><TextBlock.Style><Style TargetType="TextBlock"><Style.Triggers><Trigger Property="Text" Value=""><Setter Property="Visibility" Value="Collapsed"/></Trigger></Style.Triggers></Style></TextBlock.Style></TextBlock>
        <ItemsControl ItemsSource="{Binding Meters}"><ItemsControl.ItemTemplate><DataTemplate>
         <DockPanel Margin="0,2"><TextBlock Width="36" Text="{Binding Label}" Style="{StaticResource small}"/><TextBlock DockPanel.Dock="Right" Width="104" Text="{Binding Reset}" TextAlignment="Right" Style="{StaticResource small}"/><TextBlock DockPanel.Dock="Right" Width="46" TextAlignment="Right" Text="{Binding Percent}" FontSize="12" FontWeight="SemiBold"/>
          <ProgressBar Height="7" Value="{Binding Value, Mode=OneWay}" Foreground="{Binding Color}" Background="#E2E8F0" BorderThickness="0"/>
         </DockPanel>
        </DataTemplate></ItemsControl.ItemTemplate></ItemsControl>
       </StackPanel>
      </Grid>
     </DataTemplate></ListBox.ItemTemplate>
    </ListBox>
    <TextBlock Name="Blank" Text="Нет подходящих слотов" HorizontalAlignment="Center" VerticalAlignment="Center" Foreground="#73819A" Visibility="Collapsed"/>
   </Grid>
   <DockPanel Grid.Row="4" Margin="0,14,0,10">
    <Button DockPanel.Dock="Right" Name="StopOne" Content="Остановить" Foreground="#BE123C" Margin="8,0,0,0"/>
    <Button DockPanel.Dock="Right" Name="Link" Content="Подключить лимиты" Margin="8,0,0,0"/>
    <Button DockPanel.Dock="Right" Name="Launch" Content="Открыть" Background="#293653" Foreground="White"/>
    <TextBlock Name="Selection" VerticalAlignment="Center" FontWeight="SemiBold"/>
   </DockPanel>
   <TextBlock Grid.Row="5" Name="Note" Style="{StaticResource small}" TextTrimming="CharacterEllipsis" ToolTip="{Binding Text, RelativeSource={RelativeSource Self}}" Text="Enter — быстрый запуск   ·   Двойной щелчок — открыть слот   ·   Esc — сбросить поиск"/>
  </Grid>
 </Grid>
</Window>
'@
$win = [Windows.Markup.XamlReader]::Load([Xml.XmlNodeReader]::new($layout))
$ui = @{}
foreach ($node in $layout.SelectNodes('//*[@Name]')) { $ui[$node.Name] = $win.FindName($node.Name) }
$script:AutoLimits = $true
$script:NextLimitsAt = [datetime]::UtcNow.AddSeconds(60)
$script:InitialCache = $true
$script:LimitsWarning = ''
$script:LimitsOutput = $null
$script:refreshProc = $null
$script:slots = @()
$script:last = 0
$script:pendingReady = $false
$script:filter = 'All'
$script:stamp = 'Кэш'
$script:linkProcess = $null
$script:queue = [Collections.Queue]::new()
$script:batchAt = [datetime]::MaxValue
$names = [ordered]@{All='Все слоты';Configured='Настроенные';Opened='Окна';Servers='Серверы';Empty='Пустые'}
$modes = @{smart='Умный режим';both='Freehand + ChatGPT';browser='Только браузер'}
$ui.Amount.Text = [string]$script:SlotCount

function New-StudioRow($s) {
    $lim = $s.Limits
    $info = Format-LimitsSummary $s
    $mismatch = $s.Email -and $lim.codex_email -and ([string]$s.Email).Trim() -ne ([string]$lim.codex_email).Trim()
    $age = if ($lim.last_ok) {[DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [double]$lim.last_ok} else {3600}
    $recent = $lim.state -eq 'error' -and $age -ge 0 -and $age -lt 3600
    $meters = @(if (!$mismatch -and ($lim.state -eq 'ok' -or $recent)) {
        foreach ($w in $lim.windows) {
            $v = [double]$w.remaining_percent
            [pscustomobject]@{
                Label = Format-WindowLabel $w.minutes
                Value = $v
                Percent = '{0:0}%' -f $v
                Reset = 'сброс ' + (Format-ResetLeft $w.resets_at)
                Color = if ($lim.stale -or $recent -or $script:InitialCache) {'#94A3B8'} elseif ($v -le 10) {'#E34D66'} elseif ($v -le 25) {'#F59E0B'} else {'#10B981'}
            }
        }
    })
    $login = if ($s.SignedIn) {'Выполнен вход'} elseif ($s.Configured) {'Профиль браузера'} else {'Не настроен'}
    if ($lim.plan) { $login += "  ·  $($lim.plan)" }
    $notice = if ($mismatch) { 'Другая почта Codex' }
    elseif ($recent) { 'Сбой · кэш ' + [math]::Floor($age / 60) + ' мин' }
    elseif (!$meters.Count) {
        if ($info.Text) { $info.Text } else { 'Нет данных о лимитах' }
    } elseif ($lim.stale -or $script:InitialCache) { 'Данные устарели' } else { '' }
    [pscustomobject]@{
        Source = $s; Number = "#$($s.Slot)"; Login = $login
        Account = if ($s.Email) {$s.Email} elseif ($s.Configured) {"Профиль $($s.Slot)"} else {'Пустой слот'}
        Window = switch ($s.WindowState) {open {'●  Открыто'} starting {'◌  Запуск'} closed {'○  Закрыто'} default {'?  Неизвестно'}}
        Ink = if ($s.WindowState -in 'open','starting') {'#047857'} else {'#64748B'}
        Server = if ($s.Running) {'Сервер активен'} else {'Сервер выкл.'}
        Summary = $info.Text; Notice = $notice; Meters = $meters
        Tone = switch ($info.Color) {Red {'#BE123C'} Yellow {'#A16207'} default {'#64748B'}}
    }
}
function Show-StudioRows([int]$SelectId, [switch]$Rebuild) {
    if (!$SelectId) { $SelectId = $ui.Profiles.SelectedItem.Source.Slot }
    if ($Rebuild) {
        $script:rows = @(foreach ($s in $slots) { New-StudioRow $s })
    }
    $term = $ui.Search.Text.Trim().TrimStart('#')
    $ui.Hint.Visibility = if ($ui.Search.Text) {'Collapsed'} else {'Visible'}
    $counts = @{All=$slots.Count;Configured=0;Opened=0;Servers=0;Empty=0}
    $idx = 0; $i = 0
    $items = @(foreach ($row in $rows) {
        $s = $row.Source
        $opened = $s.WindowState -in 'open','starting'
        if ($opened) { $counts.Opened++ }
        if ($s.Running) { $counts.Servers++ }
        if ($s.Configured) { $counts.Configured++ } else { $counts.Empty++ }
        if (($filter -eq 'Opened' -and !$opened) -or ($filter -eq 'Servers' -and !$s.Running) -or
            ($filter -eq 'Configured' -and !$s.Configured) -or ($filter -eq 'Empty' -and $s.Configured)) { continue }
        if ($term -match '^\d+$') { if ([string]$s.Slot -ne $term) { continue } }
        elseif ($term -and $row.Account.IndexOf($term,[StringComparison]::OrdinalIgnoreCase) -lt 0) { continue }
        if ($s.Slot -eq $SelectId) { $idx = $i }
        $i++; $row
    })
    foreach ($key in $names.Keys) {
        $ui[$key].Content = "$($names[$key])   $($counts[$key])"
        $ui[$key].Background = if ($key -eq $filter) {'#4F46E5'} else {'#17213B'}
    }
    $ui.Heading.Text = $names[$filter]
    $ui.Found.Text = "Показано: $i из $($slots.Count)   ·   Остаток лимитов"
    $ui.Blank.Visibility = if ($i) {'Collapsed'} else {'Visible'}
    $ui.Profiles.ItemsSource = $items
    if ($i) { $ui.Profiles.SelectedIndex = $idx; if ($script:focusId -or $term) { $ui.Profiles.ScrollIntoView($items[$idx]) } }
    Update-Selection
}
function Update-Selection {
    $item = $ui.Profiles.SelectedItem.Source
    $ui.Selection.Text = if ($item) { "Слот #$($item.Slot)" } else { 'Нет выбора' }
    $ui.Launch.IsEnabled = $ui.Link.IsEnabled = [bool]$item
    $ui.StopOne.IsEnabled = [bool]$item.Running
}
function Stop-Refresh {
    Stop-BackgroundProcess $script:refreshProc
    $script:refreshProc = $script:LimitsOutput = $null
}
function Start-Refresh([string]$Kind) {
    if ($refreshProc -or $linkProcess) { return }
    $script:NextLimitsAt = [datetime]::UtcNow.AddSeconds(60)
    if (Has-LinkedLimits $slots) {
        $script:refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount -Automatic:($Kind -eq 'auto') -Opening:($Kind -eq 'opening')
    } else { $script:LimitsWarning = 'Лимиты не подключены' }
}

# Keep synchronous WSL calls, including the delay in Open-Slot, off the dispatcher.
# Only one operation runs at a time; the UI consumes the startup maps on completion.
$script:jobPS = $null
$worker = {
    param($file,$cfgPath,$operation,$target,$modeName,$count,$windowsMap,$serversMap)
    . $file -ConfigPath $cfgPath -LibraryOnly
    $script:SlotCount = $count
    $script:StartingSlots = $windowsMap
    $script:StartingServers = $serversMap
    $message = ''
    switch ($operation) {
        open { $message = Open-Slot -Slot $target.Slot -Mode $modeName -AlreadyRunning $target.Running -SignedIn $target.SignedIn }
        stop {
            Stop-FreehandSlot -Target $target
            if ($LASTEXITCODE) { throw 'fh-stop' }
            if ($target -eq 'all') { $windowsMap.Clear(); $serversMap.Clear() }
            else { $windowsMap.Remove([int]$target); $serversMap.Remove([int]$target) }
            $message = 'Серверы остановлены: ' + $target
        }
        resize { Sync-WslSlotCount -Distro $WslDistro -Count $count }
    }
    $data = @(Get-SlotsState -Count $count -CacheOnly)
    [pscustomobject]@{Data=$data; Message=$message; Recheck=$script:RecheckServersAt; Count=$script:SlotCount}
}
function Invoke-StudioWork($operation, $target) {
    if ($jobPS) { return }
    if ($operation -notin 'cache','manual','opening') { $script:pendingReady = $false }
    $script:operationName = $operation
    $script:jobPS = [PowerShell]::Create()
    [void]$jobPS.AddScript($worker.ToString()).AddArgument($managerFile).AddArgument($script:CfgFile).AddArgument($operation).AddArgument($target).AddArgument($script:Cfg.default_mode).AddArgument($script:SlotCount).AddArgument($script:StartingSlots).AddArgument($script:StartingServers)
    $script:pending = $jobPS.BeginInvoke()
    $ui.Sync.Text = 'Обновление статусов…'
}
function Complete-StudioWork {
    try {
        $result = $jobPS.EndInvoke($pending)[-1]
        if (!$result.Data) { throw 'Нет данных FH Menu' }
        $script:slots = @($result.Data)
        $script:SlotCount = $result.Count
        $script:RecheckServersAt = $result.Recheck
        if ($result.Message) { $ui.Note.Text = $result.Message }
        Show-StudioRows -Rebuild -SelectId $script:focusId
        $script:focusId = 0
        if ($operationName -in 'manual','opening','resize') { Start-Refresh $operationName }
        $script:batchAt = [datetime]::UtcNow.AddSeconds(3)
    } catch {
        $script:pendingReady=$false
        $ui.Note.Text = 'Ошибка FH Menu. Проверьте WSL в терминале.'
        $queue.Clear()
        $script:RecheckServersAt = [datetime]::MaxValue
    } finally { $jobPS.Dispose(); $script:jobPS = $null }
}
function Test-Busy {
    if ($jobPS -or $linkProcess) { $ui.Note.Text = 'Дождитесь завершения операции.'; return $true }
    return $false
}
function Open-StudioSlot($item) {
    if (!$item -or (Test-Busy)) { return }
    $script:last = $script:focusId = [int]$item.Slot
    $ui.Note.Text = "Запуск слота #$last…"
    Invoke-StudioWork open $item
}
function Invoke-Quick([switch]$EmptySlot) {
    if (!$EmptySlot -and ($refreshProc -or ($jobPS -and $operationName -in 'manual','opening'))) {
        $script:pendingReady = !$script:pendingReady
        $ui.Note.Text = if ($script:pendingReady) {'Сначала проверю лимиты, потом открою профиль. Esc — отмена.'} else {'Быстрый запуск отменён.'}
        return
    }
    if (Test-Busy) { return }
    if (!$EmptySlot -and ($script:InitialCache -or $script:LimitsWarning)) {
        $ui.Note.Text = 'Свежие лимиты не подтверждены. Нажмите «Обновить» или откройте профиль вручную.'
        return
    }
    [void](Update-ProfileWindows $slots (Get-ProfileWindows))
    if ($EmptySlot) { $item = $slots | Where-Object { !$_.Configured -and (Test-SlotAvailable $_) } | Select-Object -First 1 }
    else { $item = Get-NextReadySlot -Slots $slots -After $last }
    if (!$item) {
        $ui.Note.Text = if ($EmptySlot) {'Нет свободных пустых слотов.'} else {'Нет свободного профиля с подтверждённым остатком больше 10% по всем доступным лимитам.'}
        return
    }
    $script:filter = 'All'; $ui.Search.Clear()
    Open-StudioSlot $item
}
function Confirm-Studio($question) {
    return [Windows.MessageBox]::Show($win,$question,'Freehand Studio','YesNo','Warning','No') -eq 'Yes'
}
function Request-Stop($target) {
    if (Test-Busy) { return }
    $what = if ($target -eq 'all') {'все серверы'} else {"сервер #$target"}
    if (Confirm-Studio "Остановить $what Freehand? Текущие задачи могут прерваться.") {
        $queue.Clear(); Invoke-StudioWork stop $target
    }
}
function Start-StudioConsole([int]$LinkId) {
    $file = $managerFile.Replace("'","''")
    $cfgPath = $script:CfgFile.Replace("'","''")
    $cmd = "& '$file' -ConfigPath '$cfgPath'"
    if ($LinkId) {
        if (Test-Busy) { return }
        Stop-Refresh
        $cmd = ". '$file' -ConfigPath '$cfgPath' -LibraryOnly; Link-SlotLimits -Slot $LinkId"
    }
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    $proc = Start-Process "$PSHOME\powershell.exe" -ArgumentList "-NoProfile -ExecutionPolicy Bypass -EncodedCommand $encoded" -PassThru -ErrorAction Stop
    if ($LinkId) { $script:linkProcess = $proc } else { $proc.Dispose() }
}
function Update-StudioTick {
    $now = [datetime]::UtcNow
    if ($jobPS) { if ($pending.IsCompleted) { Complete-StudioWork }; return }
    if ($linkProcess) {
        $ui.Sync.Text = 'Подключение в терминале…'
        if ($linkProcess.HasExited) { $linkProcess.Dispose(); $script:linkProcess = $null; Invoke-StudioWork manual }
        return
    }
    if ($refreshProc) {
        if ($now -gt $script:RefreshDeadline) {
            Stop-Refresh
            $script:LimitsWarning = 'Тайм-аут · показан кэш'
            $script:NextLimitsAt = $now.AddSeconds(60)
        } elseif ($refreshProc.HasExited -and $script:LimitsOutput.IsCompleted) {
            Receive-BackgroundLimits $slots $refreshProc.ExitCode $script:LimitsOutput
            Stop-Refresh
            if (!$script:LimitsWarning) { $script:stamp = 'Лимиты · ' + (Get-Date -Format HH:mm:ss) }
            Show-StudioRows -Rebuild
        }
    }
    if ($script:pendingReady -and !$refreshProc -and !$jobPS) {
        $script:pendingReady = $false
        Invoke-Quick
        return
    }
    if ($script:AutoLimits -and !$refreshProc -and $now -ge $script:NextLimitsAt) {
        if (Test-LimitsDue $slots $refreshProc $now) { Start-Refresh auto }
        else { $script:NextLimitsAt = $now.AddSeconds(60) }
    }
    $ui.Sync.Text = if ($refreshProc) {'Проверка лимитов…'} elseif ($script:LimitsWarning) {$script:LimitsWarning} else {$stamp}
    if ($now -ge $script:RecheckServersAt) { Invoke-StudioWork cache; return }
    if ($now -ge $script:windowTick) {
        $script:windowTick = $now.AddSeconds(1)
        if (Update-ProfileWindows $slots (Get-ProfileWindows) $now) { Show-StudioRows -Rebuild }
    }
    if ($queue.Count -and $now -ge $script:batchAt) {
        $id = $queue.Dequeue()
        $item = $slots | Where-Object Slot -eq $id | Select-Object -First 1
        if ($item.Configured -and (Test-SlotAvailable $item)) { Open-StudioSlot $item }
    }
    if (!$queue.Count) { $ui.Batch.Content = 'Открыть настроенные' }
}

$timer = [Windows.Threading.DispatcherTimer]::new()
$timer.Interval = [TimeSpan]::FromMilliseconds(250)
$script:windowTick = [datetime]::MinValue
$timer.Add_Tick({
    try { Update-StudioTick } catch { $ui.Note.Text = 'Ошибка обновления: ' + $_.Exception.Message }
})
foreach ($key in $names.Keys) {
    $ui[$key].Add_Click({ $script:filter = $this.Name; Show-StudioRows })
}
$ui.Search.Add_TextChanged({ Show-StudioRows })
$ui.Profiles.Add_SelectionChanged({ Update-Selection })
$ui.Profiles.Add_MouseDoubleClick({
    if ([Windows.Controls.ItemsControl]::ContainerFromElement($ui.Profiles,$_.OriginalSource)) { Open-StudioSlot $ui.Profiles.SelectedItem.Source }
})
$ui.Quick.Add_Click({ Invoke-Quick })
$ui.NewSlot.Add_Click({ Invoke-Quick -EmptySlot })
$ui.Launch.Add_Click({ Open-StudioSlot $ui.Profiles.SelectedItem.Source })
$ui.StopOne.Add_Click({ Request-Stop $ui.Profiles.SelectedItem.Source.Slot })
$ui.StopAll.Add_Click({ Request-Stop 'all' })
$ui.Terminal.Add_Click({ Start-StudioConsole })
$ui.Link.Add_Click({ Start-StudioConsole $ui.Profiles.SelectedItem.Source.Slot })
$ui.Batch.Add_Click({
    if ($queue.Count) { $queue.Clear(); $ui.Batch.Content = 'Открыть настроенные'; return }
    if (Test-Busy) { return }
    $todo = @($slots | Where-Object { $_.Configured -and (Test-SlotAvailable $_) })
    if (!$todo.Count) { $ui.Note.Text = 'Нет настроенных слотов для открытия.'; return }
    if (Confirm-Studio "Открыть настроенные слоты ($($todo.Count)) по очереди?") {
        foreach ($s in $todo) { $queue.Enqueue($s.Slot) }
        $script:batchAt = [datetime]::UtcNow
        $ui.Batch.Content = 'Отменить очередь'
    }
})
$ui.Refresh.Add_Click({ if (!$refreshProc -and !(Test-Busy)) { Invoke-StudioWork manual } })
$ui.Auto.Add_Click({
    $script:AutoLimits = !$script:AutoLimits
    if ($script:AutoLimits) { $script:NextLimitsAt = [datetime]::UtcNow; $ui.Auto.Content = 'Ⅱ  Авто · 60 с' }
    else { $ui.Auto.Content = '▶  На паузе' }
})
$ui.Apply.Add_Click({
    if (Test-Busy) { return }
    if ($ui.Amount.Text -notmatch '^\d{1,3}$' -or [int]$ui.Amount.Text -notin (1..500)) {
        $ui.Note.Text = 'Введите число от 1 до 500.'; return
    }
    $want = [int]$ui.Amount.Text
    [void](Update-ProfileWindows $slots (Get-ProfileWindows))
    foreach ($s in $slots) {
        if ($s.SignedIn -or $s.Running -or $s.WindowState -in 'open','starting') { $want = [Math]::Max($want,[int]$s.Slot) }
    }
    Stop-Refresh
    $script:SlotCount = $script:Cfg.slot_count = $want
    $ui.Amount.Text = [string]$want
    Save-Config -Path $script:CfgFile -Cfg $script:Cfg
    $ui.Note.Text = "Слотов: $want (с учётом активных)."
    Invoke-StudioWork resize
})
$ui.Mode.Content = $modes[$script:Cfg.default_mode] + '  ▾'
$ui.Mode.Add_Click({
    $this.ContextMenu.PlacementTarget = $this
    $this.ContextMenu.Placement = 'Bottom'
    $this.ContextMenu.IsOpen = $true
})
foreach ($option in $ui.Mode.ContextMenu.Items) {
    $option.Add_Click({
        $script:Cfg.default_mode = $this.Name.ToLowerInvariant()
        $ui.Mode.Content = $modes[$script:Cfg.default_mode] + '  ▾'
        Save-Config -Path $script:CfgFile -Cfg $script:Cfg
    })
}
$win.Add_PreviewKeyDown({
    if ($_.Key -eq 'F' -and [Windows.Input.Keyboard]::Modifiers -eq 'Control') { [void]$ui.Search.Focus(); $ui.Search.SelectAll() }
    elseif ($_.Key -eq 'Escape') { if ($script:pendingReady) { $ui.Note.Text='Быстрый запуск отменён.'; $script:pendingReady=$false }; $ui.Search.Clear(); [void]$ui.Profiles.Focus() }
    elseif ($_.Key -eq 'F5') { if (!(Test-Busy)) { Invoke-StudioWork manual } }
    elseif ($_.Key -eq 'Return') {
        if ($ui.Amount.IsKeyboardFocused) { $ui.Apply.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent)) }
        elseif (!$_.IsRepeat) { Invoke-Quick }
    } else { return }
    $_.Handled = $true
})
$win.Add_ContentRendered({ if (!$timer.IsEnabled) { Invoke-StudioWork opening; $timer.Start() } })
Show-StudioRows -Rebuild
try { [void]$win.ShowDialog() }
finally {
    $timer.Stop()
    Stop-Refresh
    if ($jobPS) { $jobPS.Stop(); $jobPS.Dispose() }
    if ($linkProcess) { $linkProcess.Dispose() }
}
