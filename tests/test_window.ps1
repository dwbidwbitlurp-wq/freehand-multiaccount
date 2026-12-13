$Manager = Join-Path (Split-Path -Parent $PSScriptRoot) 'windows\freehand-manager.ps1'
$ErrorActionPreference = 'Stop'
# Загружаем только чистые вспомогательные функции, не запускаем менеджер.
$source = [IO.File]::ReadAllText($Manager)
$ast = [Management.Automation.Language.Parser]::ParseInput($source,[ref]$null,[ref]$null)
foreach ($fn in $ast.EndBlock.Statements) {
    if ($fn -is [Management.Automation.Language.FunctionDefinitionAst] -and
        $fn.Name -in 'Format-WindowLabel','Format-ResetLeft','Format-LimitsSummary','Write-SafeLine','Get-PageCount','Get-PageSlice',
            'Write-SlotLine','Write-SlotHeader','Get-SlotAccountWidth','Render-MetaLine','Render-FullScreen','Render-NoteLine',
            'Render-PromptLine','Get-ProfileWindows','Update-ServerStartup','Update-ProfileWindows','Test-SlotAvailable','Open-Slot') {
        . ([scriptblock]::Create($fn.Extent.Text.Replace('[Console]::SetCursorPosition(', '$script:cursor = @(')))
    }
}
function Clear-Host { $script:screen = '' }
function Get-SafeWidth { $script:w }
function Write-Host {
    param([string]$Object,[switch]$NoNewline,[ConsoleColor]$ForegroundColor)
    $script:screen += $Object
    if (!$NoNewline) { $script:screen += "`n" }
}
function Check($ok,$msg) { if (!$ok) { throw "${w}: $msg" } }
$lastUpdated = '12:34:56'; $freeRam = 123.45; $pageSize = 10; $script:SlotCount = 101
$slots = @(foreach ($i in 1..101) {
    [pscustomobject]@{ Slot=$i; WindowState=@('open','closed','closed','starting','unknown')[($i-1)%5]
        Running=($i%5 -in 0,1,3); SignedIn=$true; Email=('a'*50+'@example.com'); Limits=@{state='pending'} }
})
foreach ($script:w in 79..124) {
    Render-FullScreen $slots smart $false '|' "Готово`nOK" 'S 101' -1
    $lines = $screen.Split("`n")
    Check ($lines.Count -eq 23 -and $RowPrompt -eq 22) 'Высота'
    foreach ($line in $lines) { Check ($line.Length -eq $w) "Ширина: $line" }
    Check ($lines[$RowMeta] -match 'Стр. 1/11.*12:34:56') 'Метаданные'
    Check ($lines[$RowNote].Trim() -eq '> Готово OK') 'Сообщение'
    Check ($lines[$RowPrompt].Trim() -eq 'Команда > S 101' -and $cursor[0] -eq 16 -and $cursor[1] -eq 22) 'Ввод'
    $states = 'открыто +ВКЛ','закрыто +-','закрыто +ФОН','запуск +-','неизвестно +ВКЛ'
    for ($i=0;$i -lt 5;$i++) { Check ($lines[$RowSlotsStart+$i] -match $states[$i]) $states[$i] }
    $summary = Format-LimitsSummary $slots[0]
    Check ($lines[4].IndexOf($summary.Text) -eq $lines[3].IndexOf('Лимиты')) 'Колонка лимитов'
    Render-FullScreen $slots browser $true '/' '' '' 100
    $lines = $screen.Split("`n")
    Check ($lines[1].Contains('11/11') -and $lines[4].StartsWith('101 ') -and $lines[4].Contains('[обн. /]')) 'Последняя страница'
    Check (($lines[5..13] -join '').Trim().Length -eq 0) 'Очистка строк'
}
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
