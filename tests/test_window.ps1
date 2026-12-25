$Manager = Join-Path (Split-Path -Parent $PSScriptRoot) 'windows\freehand-manager.ps1'
$ErrorActionPreference = 'Stop'
# Загружаем только чистые вспомогательные функции, не запускаем менеджер.
$source = [IO.File]::ReadAllText($Manager)
$ast = [Management.Automation.Language.Parser]::ParseInput($source,[ref]$null,[ref]$null)
foreach ($fn in $ast.EndBlock.Statements) {
    if ($fn -is [Management.Automation.Language.FunctionDefinitionAst] -and
        $fn.Name -in 'Get-FhText','Get-LinkResultNote','Format-WindowLabel','Format-ResetLeft','Test-QuotaDisplayStale','Format-LimitsSummary','Write-SafeLine','Get-PageCount','Get-PageSlice',
            'Write-SlotLine','Write-SlotHeader','Get-SlotAccountWidth','Get-LimitLayout','Write-QuotaMeter','Write-QuotaColumns','Render-MetaLine','Render-FullScreen','Render-NoteLine',
            'Render-PromptLine','Get-ProfileWindows','Update-ServerStartup','Update-ProfileWindows','Test-SlotAvailable','Open-Slot','Test-LimitsDue','Has-LinkedLimits','Receive-BackgroundLimits') {
        . ([scriptblock]::Create($fn.Extent.Text.Replace('[Console]::SetCursorPosition(', '$script:cursor = @(')))
    }
}
function Initialize-FhMemorySaver { }
function Clear-Host { $script:screen = '' }
function Get-SafeWidth { $script:w }
function Write-Host {
    param([string]$Object,[switch]$NoNewline,[ConsoleColor]$ForegroundColor,[ConsoleColor]$BackgroundColor)
    if ($PSBoundParameters.ContainsKey('BackgroundColor')) { $script:paints += @(@{Color=[string]$BackgroundColor; Text=$Object}) }
    $script:screen += $Object
    if (!$NoNewline) { $script:screen += "`n" }
}
function Check($ok,$msg) { if (!$ok) { throw "${w}: $msg" } }
$script:Cfg = @{ui_language='ru'}
$lastUpdated = '12:34:56'; $freeRam = 123.45; $pageSize = 10; $script:SlotCount = 101
$slots = @(foreach ($i in 1..101) {
    [pscustomobject]@{ Slot=$i; WindowState=@('open','closed','closed','starting','unknown')[($i-1)%5]
        Running=($i%5 -in 0,1,3); SignedIn=$true; Email=('a'*50+'@example.com'); Limits=@{state='pending'} }
})
foreach ($script:w in 79..124) {
    Render-FullScreen $slots smart $false '|' "Готово`nOK" 'S 101' -1
    $lines = $screen.Split("`n")
    Check ($lines.Count -eq 24 -and $RowPrompt -eq 23) 'Высота'
    foreach ($line in $lines) { Check ($line.Length -eq $w) "Ширина: $line" }
    Check ($lines[$RowMeta] -match 'Стр. 1/11.*12:34:56') 'Метаданные'
    Check ($lines[$RowNote - 3].Contains('[Q]') -and !$lines[$RowNote - 2].Trim() -and $lines[$RowNote - 1].Contains('ФОН')) 'Пустая строка после команд'
    Check ($lines[$RowNote].Trim() -eq '> Готово OK') 'Сообщение'
    Check ($lines[$RowPrompt].Trim() -eq 'Команда > S 101' -and $cursor[0] -eq 16 -and $cursor[1] -eq 23) 'Ввод'
    $states = 'открыто +ВКЛ','закрыто +-','закрыто +ФОН','запуск +-','неизвестно +ВКЛ'
    for ($i=0;$i -lt 5;$i++) { Check ($lines[$RowSlotsStart+$i] -match $states[$i]) $states[$i] }
    $summary = Format-LimitsSummary $slots[0]
    Check ($lines[4].IndexOf($summary.Text) -eq $lines[3].IndexOf('Тариф')) 'Колонка лимитов'
    Render-FullScreen $slots browser $true '/' '' '' 100
    $lines = $screen.Split("`n")
    Check ($lines[1].Contains('11/11') -and $lines[4].StartsWith('101 ') -and $lines[4].Contains('[обн. /]')) 'Последняя страница'
    Check (($lines[5..13] -join '').Trim().Length -eq 0) 'Очистка строк'
}
$script:Cfg.ui_language = 'en'
foreach ($script:w in 79..124) {
    foreach ($mode in 'smart','both','browser') {
        Render-FullScreen $slots $mode $false '|' (Get-LinkResultNote 73) 'L3' 0
        $lines = $screen.Split("`n")
        Check ($lines.Count -eq 24 -and $screen -cnotmatch '[А-Яа-яЁё]') 'English screen'
        foreach ($line in $lines) { Check ($line.Length -eq $w) "English width: $line" }
        Check ($lines[3].IndexOf('Plan') -eq $lines[4].IndexOf('Limits: pending')) 'English alignment'
        Check ($screen.Contains('[L] Language') -and $screen.Contains('[L3] Link') -and $screen.Contains('[Q]')) 'English commands'
        Check ($lines[$RowPrompt].Trim() -eq 'Command > L3' -and $lines[$RowNote].Contains('already linked')) 'English prompt and note'
    }
}
$script:screen = ''
Render-NoteLine 'Профиль пользователя' 79
Check ($screen.Contains('Профиль пользователя')) 'User text not translated'
$script:Cfg.ui_language = 'ru'
'OK: Windows PowerShell ' + $PSVersionTable.PSVersion + ', 80..125 x 25'

$script:StartingSlots = @{}
$now = [datetime]::UtcNow
$script:StartingSlots[1] = $now.AddSeconds(10)
[void](Update-ProfileWindows $slots @{ 2 = $true } $now)
Check ($slots[0].WindowState -eq 'starting' -and !(Test-SlotAvailable $slots[0])) 'Ожидание запуска'
Check ($slots[1].WindowState -eq 'open' -and !(Test-SlotAvailable $slots[1])) 'Активное окно'
[void](Update-ProfileWindows $slots @{ 1 = $true } $now)
Check ($slots[0].WindowState -eq 'open' -and (Test-SlotAvailable $slots[1])) 'Переключение окна'
[void](Update-ProfileWindows $slots @{} $now)
Check ($slots[0].WindowState -eq 'closed' -and $slots[0].Running -and (Test-SlotAvailable $slots[0])) 'Закрыто с фоновым сервером'
[void](Update-ProfileWindows $slots $null $now)
Check ($slots[0].WindowState -eq 'unknown' -and !(Test-SlotAvailable $slots[0])) 'Не удалось прочитать список окон'
$ChromeExe = $Manager
$WslDistro = 'Ubuntu'
$script:actions = @()
function wsl.exe { $script:actions += ($args -join ' '); $global:LASTEXITCODE = 0 }
function Start-Process { throw 'Unexpected new process' }
$note = Open-Slot -Slot 1 -AlreadyRunning:$true -SignedIn:$true
Check ($script:actions.Count -eq 1 -and $script:actions[0] -match 'fh-slot 1 reopen' -and $note -like '*задачи*') 'Повторное открытие без остановки'
'OK: live window states, fallback, background selection, reopen'

$script:StartingServers = @{ 1=$now.AddSeconds(15); 2=$now.AddSeconds(15) }
Update-ServerStartup $slots $now
Check ($script:StartingServers.Count -eq 1 -and $script:RecheckServersAt -eq $now.AddSeconds(3)) 'Медленный запуск'
Update-ServerStartup $slots $now.AddSeconds(18)
Check ($script:StartingServers.Count -eq 0 -and $script:RecheckServersAt -eq [datetime]::MaxValue) 'Таймаут запуска'
'OK: bounded refresh for slow server launch'

$script:LimitsWarning = ''; $script:InitialCache = $false
$lim = [pscustomobject]@{ state='ok'; plan='plus'; checked=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); windows=@(
    [pscustomobject]@{minutes=10080; remaining_percent=4; resets_at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+350000},
    [pscustomobject]@{minutes=300; remaining_percent=75; resets_at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+7500}
)}
$slots[0].Limits = $lim
foreach ($script:w in 79..124) {
    $script:paints = @(); $script:screen = ''
    Write-SlotHeader $w
    Write-SlotLine $slots[0] $false '/' $w
    $lines=$screen.Split("`n")
    Check ($lines[0].Length -eq $w -and $lines[1].Length -eq $w) 'Two meters fit row'
    Check ($lines[1] -match 'PLUS +75% +2ч [45]м +4% +4д 1ч') 'Column order and reset timers'
    Check ($paints.Count -eq 4 -and $paints[0].Color -eq 'Green' -and $paints[2].Color -eq 'Red') 'Background colors'
    Check ($lines[0].IndexOf('Тариф') -eq $lines[1].IndexOf('PLUS')) 'Alignment of plan'
}
# Source marked the snapshot stale even though it was checked moments ago.
$lim | Add-Member -NotePropertyName stale -NotePropertyValue $true
$script:screen=''; $script:paints=@()
Write-QuotaColumns $slots[0] 60 $false '|'
Check ($screen.Contains('~PLUS') -and $paints[0].Color -eq 'Gray') 'Explicit cache flag survives a recent timestamp'
$lim.stale = $false
foreach ($rem in 0,0.1,5,6,25,26,50,99.9,100) {
    $script:paints=@(); $script:screen=''
    Write-QuotaMeter @{remaining_percent=$rem} 14 $false
    $label = (($paints | ForEach-Object {$_.Text}) -join '')
    Check ($label.Length -eq 14 -and $label.Contains('%')) 'Percentage on meter'
    Check ([math]::Abs($label.IndexOf($label.Trim())-(14-$label.Trim().Length)/2) -le 0.5) 'Label centered'
    if ($rem -gt 5 -and $rem -le 25) { Check ($paints[0].Color -eq 'Yellow') 'Low balance' }
    if ($rem -eq 0) { Check ($paints.Count -eq 1 -and $label.Trim() -eq '0%') 'Empty' }
}
$script:screen='';$script:paints=@();$script:InitialCache=$true
Write-QuotaColumns $slots[0] 60 $true '|'
Check ($screen.Contains('~PLUS') -and $paints[0].Color -eq 'Gray') 'Cache is visible until live result'
$script:AutoLimits=$true; $script:NextLimitsAt=$now.AddSeconds(60)
Check (!(Test-LimitsDue $slots $null $now)) 'Not before deadline'
Check (Test-LimitsDue $slots $null $now.AddSeconds(60)) 'Minute reached'
Check (!(Test-LimitsDue $slots 1 $now.AddSeconds(63))) 'No duplicate worker'
$script:AutoLimits=$false
Check (!(Test-LimitsDue $slots $null $now.AddSeconds(120))) 'Pause'
$reply = New-Object System.Threading.Tasks.TaskCompletionSource[string]
$reply.SetResult('[{"slot":1,"limits":{"state":"denied"}}]')
Receive-BackgroundLimits $slots 0 $reply.Task
Check ($slots[0].Limits.state -eq 'denied' -and !$script:LimitsWarning -and !$script:InitialCache) 'Receive asynchronous response'
Receive-BackgroundLimits $slots 1 $null
Check ($slots[0].Limits.state -eq 'denied' -and $script:LimitsWarning) 'Retain data on transport failure'
'OK: meters, countdown labels, pause, async response, failure and cache fallback'

$script:LimitsWarning = ''; $script:InitialCache = $false; $script:paints = @(); $script:screen = ''
$slotError = [pscustomobject]@{Email=''; Slot=9; Limits=@{state='error'; detail='connection failed';
    last_ok=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-130; windows=$lim.windows}}
Write-QuotaColumns $slotError 48 $false '|'
Check ($screen -match '~сеть 2м +75%.*4%' -and $paints[0].Color -eq 'Gray') 'Recent quota labeled stale on transport error'
$script:screen = ''; $slotError.Limits.last_ok -= 3600
Write-QuotaColumns $slotError 48 $false '|'
Check ($screen -notmatch '%' -and $screen -match 'нет связи') 'Never show expired cache'
$reply = New-Object System.Threading.Tasks.TaskCompletionSource[string]
$reply.SetResult("startup notice`r`n" + '[{"slot":1,"limits":{"state":"throttled"}}]')
Receive-BackgroundLimits $slots 0 $reply.Task
Check ($slots[0].Limits.state -eq 'throttled' -and !$script:LimitsWarning) 'Skip WSL startup banner'
'OK: stale meter fallback, expiry and WSL output handling'
