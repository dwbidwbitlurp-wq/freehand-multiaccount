param(
    [string]$ConfigPath = "",
    [int]$SlotCount = 0,
    [switch]$Next,
    [switch]$NextEmpty,
    [switch]$LoadConfigured,
    [switch]$BrowserOnly,
    [switch]$ListOnly,
    [switch]$Fresh
)

[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Find-DefaultBrowser {
    $candidates = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\BraveSoftware\Brave-Browser\Application\brave.exe"
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return ""
}

function Find-DefaultWslDistro {
    try {
        $raw = & wsl.exe -l -q 2>$null
        foreach ($line in $raw) {
            $name = ($line -replace "[\x00\uFEFF]", "").Trim()
            if ($name -and ($name -notmatch "^docker-desktop")) {
                return $name
            }
        }
    } catch {}
    return "Ubuntu"
}

function Resolve-ConfigPath {
    param([string]$Explicit)
    if ($Explicit) { return $Explicit }
    if ($env:FREEHAND_MULTI_CONFIG) { return $env:FREEHAND_MULTI_CONFIG }
    $beside = Join-Path $PSScriptRoot "config.json"
    if (Test-Path $beside) { return $beside }
    $userCfg = Join-Path $env:USERPROFILE ".freehand-multi\config.json"
    if (Test-Path $userCfg) { return $userCfg }
    return $beside
}

function Load-Config {
    param([string]$Path)
    $defaultDataDir = Split-Path -Parent $Path
    if (-not $defaultDataDir) { $defaultDataDir = Join-Path $env:USERPROFILE "Freehand" }
    $cfg = [ordered]@{
        wsl_distro           = Find-DefaultWslDistro
        data_dir             = $defaultDataDir
        browser_exe          = Find-DefaultBrowser
        chrome_user_data_dir = (Join-Path $defaultDataDir "browsers\chrome")
        slot_count           = 10
        default_mode         = "smart"
    }
    if (Test-Path $Path) {
        try {
            $loaded = Get-Content $Path -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($loaded.wsl_distro) { $cfg.wsl_distro = [string]$loaded.wsl_distro }
            if ($loaded.data_dir) { $cfg.data_dir = [string]$loaded.data_dir }
            if ($loaded.browser_exe -and (Test-Path $loaded.browser_exe)) { $cfg.browser_exe = [string]$loaded.browser_exe }
            if ($loaded.chrome_user_data_dir) { $cfg.chrome_user_data_dir = [string]$loaded.chrome_user_data_dir }
            if ($loaded.slot_count) {
                $n = [int]$loaded.slot_count
                if ($n -ge 1 -and $n -le 500) { $cfg.slot_count = $n }
            }
            if ($loaded.default_mode -in @("smart", "both", "browser")) { $cfg.default_mode = [string]$loaded.default_mode }
        } catch {}
    }
    if (-not $cfg.browser_exe) { $cfg.browser_exe = Find-DefaultBrowser }
    return $cfg
}

function Save-Config {
    param([string]$Path, $Cfg)
    try {
        $dir = Split-Path -Parent $Path
        if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        $json = $Cfg | ConvertTo-Json -Depth 4
        [System.IO.File]::WriteAllText($Path, $json + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
    } catch {}
}

function Sync-WslSlotCount {
    param([string]$Distro, [int]$Count)
    try {
        $sh = @"
CFG="`${XDG_CONFIG_HOME:-`$HOME/.config}/freehand-multi/config.env"
mkdir -p "`$(dirname "`$CFG")"
chmod 700 "`$(dirname "`$CFG")"
if [ -f "`$CFG" ]; then
  grep -v '^FH_SLOT_COUNT=' "`$CFG" > "`$CFG.tmp" || true
  mv "`$CFG.tmp" "`$CFG"
fi
printf 'FH_SLOT_COUNT=%s\n' '$Count' >> "`$CFG"
chmod 600 "`$CFG"
"@ -replace "`r`n", "`n"
        $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($sh))
        & wsl.exe -d $Distro -- sh -c "echo $b64 | base64 -d | sh" 2>$null | Out-Null
    } catch {}
}

$script:CfgFile = Resolve-ConfigPath -Explicit $ConfigPath
$script:Cfg = Load-Config -Path $script:CfgFile
if ($SlotCount -ge 1 -and $SlotCount -le 500) {
    $script:Cfg.slot_count = $SlotCount
}

$WslDistro = [string]$script:Cfg.wsl_distro
$ChromeExe = [string]$script:Cfg.browser_exe
$UserDataDir = [string]$script:Cfg.chrome_user_data_dir
$script:SlotCount = [int]$script:Cfg.slot_count

function Format-WindowLabel {
    param($Minutes)
    if (-not $Minutes) { return "окно" }
    $m = [int]$Minutes
    if ($m -eq 10080) { return "Нед" }
    if (($m % 1440) -eq 0) { return "$([int]($m / 1440))д" }
    if (($m % 60) -eq 0) { return "$([int]($m / 60))ч" }
    return "${m}м"
}

function Format-ResetLeft {
    param($ResetsAt)
    if (-not $ResetsAt) { return "?" }
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $sec = [int]([double]$ResetsAt - $now)
    if ($sec -le 0) { return "сброшен" }
    $days = [int][Math]::Floor($sec / 86400)
    $rem = $sec % 86400
    $hrs = [int][Math]::Floor($rem / 3600)
    $mins = [int][Math]::Floor(($rem % 3600) / 60)
    if ($days -gt 0) { return "${days}д ${hrs}ч" }
    if ($hrs -gt 0) { return "${hrs}ч ${mins}м" }
    if ($mins -lt 1) { return "<1м" }
    return "${mins}м"
}

function Format-LimitsSummary {
    param(
        $SlotObj,
        [bool]$IsRefreshing = $false,
        [string]$Spinner = "|"
    )
    $lim = $SlotObj.Limits
    if (-not $lim) { return @{ Text = ""; Color = "DarkGray" } }
    $state = [string]$lim.state

    if ($state -eq "pending") {
        if ($IsRefreshing) {
            return @{ Text = "Лимиты: [обн. $Spinner]"; Color = "DarkCyan" }
        }
        return @{ Text = "Лимиты: ожидание (R)"; Color = "DarkCyan" }
    }

    if ($state -eq "ok") {
        $parts = @()
        $minRem = 100.0
        foreach ($w in @($lim.windows)) {
            $lbl = Format-WindowLabel $w.minutes
            $rem = [double]$w.remaining_percent
            if ($rem -lt $minRem) { $minRem = $rem }
            $rst = Format-ResetLeft $w.resets_at
            if ($rem -le 0) {
                $parts += "${lbl}: ЛИМИТ (сброс $rst)"
            } else {
                $pct = [int][Math]::Round($rem)
                $parts += "${lbl}: ост.${pct}% ($rst)"
            }
        }
        $text = ($parts -join " | ")
        if ($lim.plan) { $text = "[$($lim.plan)] $text" }
        $ce = ([string]$lim.codex_email).Trim().ToLowerInvariant()
        $fe = ([string]$SlotObj.Email).Trim().ToLowerInvariant()
        $mismatch = ($ce -and $fe -and ($ce -ne $fe))
        if ($mismatch) { $text += " [!] другая почта ($ce)" }
        if ($IsRefreshing) { $text += " [обн. $Spinner]" }

        $col = if ($mismatch -or $minRem -le 5) { "Red" } elseif ($minRem -le 25) { "Yellow" } else { "Green" }
        return @{ Text = $text; Color = $col }
    }

    if ($state -eq "unlinked") {
        if ($SlotObj.SignedIn) {
            return @{ Text = "Лимиты: не подкл. (L$($SlotObj.Slot))"; Color = "DarkYellow" }
        }
        return @{ Text = ""; Color = "DarkGray" }
    }

    if ($state -eq "signed_out") {
        $suffix = if ($IsRefreshing) { " [обн. $Spinner]" } else { "" }
        return @{ Text = "Лимиты: нужен вход (L$($SlotObj.Slot))$suffix"; Color = "Yellow" }
    }

    if ($state -eq "error") {
        if ($IsRefreshing) {
            return @{ Text = "Лимиты: [обн. $Spinner]"; Color = "DarkCyan" }
        }
        $det = [string]$lim.detail
        if ($det.Length -gt 40) { $det = $det.Substring(0, 40) + "..." }
        return @{ Text = "Лимиты: ошибка ($det)"; Color = "Red" }
    }

    return @{ Text = ""; Color = "DarkGray" }
}

function Initialize-WindowReader {
    if ('FHMenuWindows' -as [type]) { return }
    Add-Type -ErrorAction Stop -TypeDefinition @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public static class FHMenuWindows {
    // Chromium exposes an AppUserModelID for each top-level taskbar window.
    [StructLayout(LayoutKind.Sequential, Pack=4)] struct Key { public Guid fmt; public uint id; }
    [StructLayout(LayoutKind.Explicit, Size=24)] struct Value {
        [FieldOffset(0)] public ushort vt;
        [FieldOffset(8)] public IntPtr ptr;
    }
    [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        void GetCount(out uint count);
        void GetAt(uint index, out Key key);
        void GetValue(ref Key key, out Value result);
    }
    [DllImport("shell32.dll")] static extern int SHGetPropertyStoreForWindow(IntPtr hwnd, ref Guid iid, [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref Value value);
    delegate bool Callback(IntPtr hwnd, IntPtr x);
    [DllImport("user32.dll")] static extern bool EnumWindows(Callback callback, IntPtr x);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd, StringBuilder cls, int size);
    public static List<string> Profiles() {
        var names=new List<string>();
        var cls=new StringBuilder(128);
        bool failed=false;
        bool scanned=EnumWindows(delegate(IntPtr hwnd, IntPtr x) {
            if(!IsWindowVisible(hwnd) || GetClassName(hwnd,cls,cls.Capacity)==0 || cls.ToString()!="Chrome_WidgetWin_1") return true;
            var key=new Key{fmt=new Guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"),id=5};
            Guid iid=typeof(IPropertyStore).GUID;
            IPropertyStore store=null;
            Value v=new Value();
            try {
                if(SHGetPropertyStoreForWindow(hwnd,ref iid,out store)==0) {
                    store.GetValue(ref key,out v);
                    if(v.vt==31 && v.ptr!=IntPtr.Zero) names.Add(Marshal.PtrToStringUni(v.ptr));
                } else { failed=true; }
            } catch(COMException) { failed=true; } finally {
                PropVariantClear(ref v);
                if(store!=null) Marshal.ReleaseComObject(store);
            }
            return true;
        },IntPtr.Zero);
        if(!scanned || (failed && names.Count == 0)) throw new InvalidOperationException("Window list unavailable");
        return names;
    }
}
'@
}

$script:StartingSlots = @{}
$script:WindowReaderFailed = $false
$script:RecheckServersAt = [datetime]::MaxValue
$script:StartingServers = @{}

function Get-ProfileWindows {
    if ($script:WindowReaderFailed) { return $null }
    try {
        Initialize-WindowReader
        $windows = @{}
        $tag = (Split-Path -Leaf $UserDataDir) -replace '[^a-zA-Z0-9.]', ''
        $pattern = '\.' + [regex]::Escape($tag) + '\.Freehand-?([1-9][0-9]{0,2})$'
        foreach ($appId in [FHMenuWindows]::Profiles()) {
            if ($appId -match $pattern) { $windows[[int]$Matches[1]] = $true }
        }
        return $windows
    } catch {
        # Retry transient window enumeration errors. A blocked Add-Type is permanent for this menu.
        $script:WindowReaderFailed = -not ('FHMenuWindows' -as [type])
        return $null
    }
}

function Update-ProfileWindows {
    param($AllSlots, $Windows, [datetime]$Now = [datetime]::UtcNow)
    $changed = $false
    foreach ($s in $AllSlots) {
        $id = [int]$s.Slot
        if ($null -ne $Windows -and $Windows.ContainsKey($id)) {
            $state = 'open'
            $script:StartingSlots.Remove($id)
        } elseif ($script:StartingSlots.ContainsKey($id) -and $Now -lt $script:StartingSlots[$id]) {
            $state = 'starting'
        } else {
            $script:StartingSlots.Remove($id)
            $state = if ($null -eq $Windows) { 'unknown' } else { 'closed' }
        }
        if ($s.WindowState -ne $state) { $s.WindowState = $state; $changed = $true }
    }
    return $changed
}

function Update-ServerStartup {
    param($AllSlots, [datetime]$Now = [datetime]::UtcNow)
    foreach ($s in $AllSlots) {
        $id = [int]$s.Slot
        if (-not $script:StartingServers.ContainsKey($id)) { continue }
        if ($s.Running -or $Now -ge $script:StartingServers[$id]) { $script:StartingServers.Remove($id) }
    }
    if ($script:StartingServers.Count -gt 0) {
        $script:RecheckServersAt = $Now.AddSeconds(3)
    } else {
        $script:RecheckServersAt = [datetime]::MaxValue
    }
}

function Test-SlotAvailable {
    param($Item)
    return ($Item.WindowState -eq 'closed' -or ($Item.WindowState -eq 'unknown' -and -not $Item.Running))
}

function Get-SlotsState {
    param(
        [int]$Count = 10,
        [switch]$ForceFresh,
        [switch]$CacheOnly
    )

    $extra = "--count $Count"
    if ($CacheOnly) {
        $extra += " --cache-only"
    } elseif ($ForceFresh) {
        $extra += " --fresh"
    }
    $rawJson = & wsl.exe -d $WslDistro -- sh -c "exec `$HOME/.local/bin/fh-slots-json $extra" 2>$null
    $fhSlots = @()
    if ($rawJson) {
        try { $fhSlots = ($rawJson -join "`n") | ConvertFrom-Json } catch { $fhSlots = @() }
    }

    $maxSlot = $Count
    foreach ($f in $fhSlots) {
        if ($f -and [int]$f.slot -gt $maxSlot) { $maxSlot = [int]$f.slot }
    }
    $script:SlotCount = $maxSlot

    $localState = $null
    $localStatePath = Join-Path $UserDataDir "Local State"
    if (Test-Path $localStatePath) {
        try { $localState = Get-Content $localStatePath -Raw -Encoding UTF8 | ConvertFrom-Json } catch {}
    }

    $byIndex = @{}
    foreach ($f in $fhSlots) { if ($f) { $byIndex[[int]$f.slot] = $f } }
    $result = @(for ($i = 1; $i -le $maxSlot; $i++) {
        $fh = $byIndex[$i]
        $profDir = Join-Path $UserDataDir "Freehand-$i"
        $hasChrome = (Test-Path (Join-Path $profDir "Preferences"))
        $cookiesPath = Join-Path $profDir "Network\Cookies"
        $hasCookies = (Test-Path $cookiesPath) -and ((Get-Item $cookiesPath).Length -gt 8192)
        $chromeName = ""
        if ($localState -and $localState.profile -and $localState.profile.info_cache) {
            $info = $localState.profile.info_cache."Freehand-$i"
            if ($info -and $info.user_name) { $chromeName = $info.user_name }
        }

        $signedIn = if ($fh) { [bool]$fh.signed_in } else { $false }
        $email = if ($fh -and $fh.email) { [string]$fh.email } elseif ($chromeName) { [string]$chromeName } else { "" }
        $running = if ($fh) { [bool]$fh.running } else { $false }
        $configured = $signedIn -or $hasChrome

        [PSCustomObject]@{
            Slot       = $i
            Configured = $configured
            HasChrome  = $hasChrome
            HasCookies = $hasCookies
            SignedIn   = $signedIn
            Email      = $email
            Running    = $running
            WindowState = "unknown"
            Limits     = if ($fh) { $fh.limits } else { $null }
            ApiKeys    = if ($fh -and $fh.api_keys) { @($fh.api_keys) } else { @() }
        }
    })
    [void](Update-ProfileWindows $result (Get-ProfileWindows))
    Update-ServerStartup $result
    return $result
}

function Start-BackgroundLimitsRefresh {
    param([int]$Count)
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "wsl.exe"
    $psi.Arguments = "-d $WslDistro -- sh -c `"exec `$HOME/.local/bin/fh-refresh-limits --count $Count`""
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    [void]$p.Start()
    return $p
}

function Stop-BackgroundProcess {
    param($Proc)
    if ($null -eq $Proc) { return }
    try {
        if (-not $Proc.HasExited) {
            $Proc.Kill()
            $Proc.WaitForExit(2000) | Out-Null
        }
    } catch {}
    try { $Proc.Dispose() } catch {}
}

function Has-LinkedLimits {
    param($Slots)
    foreach ($s in $Slots) {
        if ($s.Limits -and ($s.Limits.state -notin @("unlinked", "missing", ""))) {
            return $true
        }
    }
    return $false
}

function Needs-AutoRefresh {
    param($Slots)
    foreach ($s in $Slots) {
        if ($s.Limits -and ($s.Limits.state -eq "pending" -or $s.Limits.stale -eq $true)) {
            return $true
        }
    }
    return $false
}

function Open-Slot {
    param(
        [int]$Slot,
        [string]$Mode = "smart",
        [bool]$AlreadyRunning = $false,
        [bool]$SignedIn = $false
    )

    if (-not $ChromeExe -or -not (Test-Path $ChromeExe)) {
        return "Ошибка: не найден браузер Chromium (Chrome / Edge / Brave). Проверьте config.json."
    }

    if ($script:StartingSlots.ContainsKey($Slot) -and [datetime]::UtcNow -lt $script:StartingSlots[$Slot]) {
        return "Дождитесь открытия окна #$Slot."
    }
    $openChatGptTab = ($Mode -eq "browser") -or ($Mode -eq "both") -or (($Mode -eq "smart") -and (-not $SignedIn))
    $startFreehand = ($Mode -ne "browser")

    try {
        if ($openChatGptTab) {
            $chromeArgs = @(
                "--user-data-dir=`"$UserDataDir`"",
                "--profile-directory=`"Freehand-$Slot`"",
                "--no-first-run",
                "--no-default-browser-check",
                "https://chatgpt.com"
            )
            Start-Process -FilePath $ChromeExe -ArgumentList $chromeArgs -ErrorAction Stop | Out-Null
            if ($startFreehand -and -not $AlreadyRunning) {
                Start-Sleep -Seconds 2
            }
        }

        $note = "Открываю профиль #$Slot."
        if ($startFreehand -and $AlreadyRunning) {
            # Request a fresh window from the owner. Never copy a login URL or restart a live turn.
            & wsl.exe -d $WslDistro -- sh -c "exec `$HOME/.local/bin/fh-slot $Slot reopen" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
                $note = "Открываю окно #$Slot. Сервер и текущие задачи продолжают работу."
            } else {
                $server = Get-SlotsState -Count $script:SlotCount -CacheOnly | Where-Object { $_.Slot -eq $Slot } | Select-Object -First 1
                if ($null -eq $server -or $server.Running) {
                    return "Старый сервер #$Slot. После завершения задач один раз введите X$Slot, затем $Slot."
                }
                $AlreadyRunning = $false
            }
        }
        if ($startFreehand -and -not $AlreadyRunning) {
            Start-Process -FilePath 'wsl.exe' -ArgumentList "-d $WslDistro -- sh -c `"exec `$HOME/.local/bin/fh-slot $Slot web`"" -WindowStyle Hidden -ErrorAction Stop | Out-Null
            $script:StartingServers[$Slot] = [datetime]::UtcNow.AddSeconds(15)
            $script:RecheckServersAt = [datetime]::UtcNow.AddSeconds(3)
        }
    } catch {
        return "Не удалось открыть профиль #${Slot}: $($_.Exception.Message)"
    }
    $script:StartingSlots[$Slot] = [datetime]::UtcNow.AddSeconds(10)
    return $note
}

function Link-SlotLimits {
    param([int]$Slot)
    try { Clear-Host } catch {}
    Write-Host "Подключаю чтение лимитов для слота #$Slot..." -ForegroundColor Cyan
    Write-Host "Сейчас откроется окно браузера (Freehand-$Slot) — подтвердите вход в тот же аккаунт ChatGPT." -ForegroundColor Gray
    Write-Host "(Для отмены нажмите Ctrl+C)" -ForegroundColor DarkGray
    Write-Host ""
    & wsl.exe -d $WslDistro -- sh -c "exec `$HOME/.local/bin/fh-slot $Slot limits"
}

function Stop-FreehandSlot {
    param([string]$Target)
    & wsl.exe -d $WslDistro -- sh -c "exec `$HOME/.local/bin/fh-stop $Target" 2>$null | Out-Null
}

function Get-SafeWidth {
    try {
        $w = [Console]::WindowWidth
        if ($w -gt 20) { return ($w - 1) }
    } catch {}
    return 118
}

function Write-SafeLine {
    param([string]$Text, [int]$MaxWidth, [ConsoleColor]$Color = [ConsoleColor]::Gray)
    if ($Text.Length -gt $MaxWidth) {
        if ($MaxWidth -gt 3) { $Text = $Text.Substring(0, $MaxWidth - 3) + "..." }
        else { $Text = $Text.Substring(0, $MaxWidth) }
    }
    Write-Host $Text.PadRight($MaxWidth) -ForegroundColor $Color
}

function Get-SlotAccountWidth {
    param([int]$MaxWidth)
    # Номер, окно и сервер занимают 19 знаков. Остаток отдаём лимитам.
    return [Math]::Max(16, [Math]::Min(34, $MaxWidth - 68))
}

function Write-SlotHeader {
    param([int]$MaxWidth)
    $account = 'Профиль'.PadRight((Get-SlotAccountWidth $MaxWidth))
    Write-SafeLine "  № Окно       СРВ $account Лимиты и время до сброса" $MaxWidth Cyan
}

function Write-SlotLine {
    param($SlotObj, [bool]$IsRefreshing, [string]$Spinner, [int]$MaxWidth)

    switch ($SlotObj.WindowState) {
        'open'     { $window = 'открыто';    $color = 'Green' }
        'closed'   { $window = 'закрыто';    $color = 'Gray' }
        'starting' { $window = 'запуск';     $color = 'Yellow' }
        default    { $window = 'неизвестно'; $color = 'DarkYellow' }
    }
    $server = if (-not $SlotObj.Running) { '-' }
              elseif ($SlotObj.WindowState -eq 'closed') { 'ФОН' }
              else { 'ВКЛ' }
    $serverColor = if ($SlotObj.Running) { 'Cyan' } else { 'DarkGray' }

    if ($SlotObj.SignedIn) {
        $account = [string]$SlotObj.Email -replace '\p{Cc}', ' '
        $accountColor = 'White'
    } elseif ($SlotObj.HasChrome) {
        $account = if ($SlotObj.HasCookies) { 'Chrome: сессия' } else { 'Chrome: профиль' }
        $accountColor = 'Cyan'
    } else {
        $account = 'Пустой слот'
        $accountColor = 'DarkGray'
    }
    $width = Get-SlotAccountWidth $MaxWidth
    if ($account.Length -gt $width) {
        $account = $account.Substring(0, $width - 7) + '…' + $account.Substring($account.Length - 6)
    }
    $limits = Format-LimitsSummary -SlotObj $SlotObj -IsRefreshing:$IsRefreshing -Spinner $Spinner
    $prefix = '{0,3} ' -f $SlotObj.Slot
    $window = $window.PadRight(11)
    $server = $server.PadRight(4)
    $account = $account.PadRight($width + 1)
    $left = $prefix + $window + $server + $account
    if ($MaxWidth -le $left.Length) {
        Write-SafeLine $left $MaxWidth Gray
        return
    }
    Write-Host $prefix -NoNewline -ForegroundColor White
    Write-Host $window -NoNewline -ForegroundColor $color
    Write-Host $server -NoNewline -ForegroundColor $serverColor
    Write-Host $account -NoNewline -ForegroundColor $accountColor
    Write-SafeLine ($limits.Text -replace '\p{Cc}', ' ') ($MaxWidth - $left.Length) $limits.Color
}


$initialMode = if ($BrowserOnly) { "browser" } else { [string]$script:Cfg.default_mode }

if ($Next) {
    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
    $candidate = $slots | Where-Object { $_.Configured -and (Test-SlotAvailable $_) } | Select-Object -First 1
    if (-not $candidate) {
        $candidate = $slots | Where-Object { -not $_.Configured -and (Test-SlotAvailable $_) } | Select-Object -First 1
    }
    if ($candidate) {
        Write-Host (Open-Slot -Slot $candidate.Slot -Mode $initialMode -AlreadyRunning:([bool]$candidate.Running) -SignedIn:([bool]$candidate.SignedIn)) -ForegroundColor Green
    } else {
        Write-Host "Все $($script:SlotCount) слотов уже заняты или запущены. Увеличьте число слотов в пульте (+ или S N)." -ForegroundColor Yellow
    }
    exit 0
}

if ($NextEmpty) {
    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
    $candidate = $slots | Where-Object { -not $_.Configured -and (Test-SlotAvailable $_) } | Select-Object -First 1
    if ($candidate) {
        Write-Host (Open-Slot -Slot $candidate.Slot -Mode $initialMode -AlreadyRunning:([bool]$candidate.Running) -SignedIn:([bool]$candidate.SignedIn)) -ForegroundColor Green
    } else {
        Write-Host "Свободных пустых слотов больше нет (все $($script:SlotCount) заняты). Увеличьте число слотов (+ или S N)." -ForegroundColor Yellow
    }
    exit 0
}

if ($LoadConfigured) {
    $all = @(Get-SlotsState -Count $script:SlotCount -CacheOnly)
    $slots = @($all | Where-Object { $_.Configured -and (Test-SlotAvailable $_) })
    if (-not $slots) {
        if ($all | Where-Object { $_.Configured }) { Write-Host 'Все настроенные окна уже открыты.' -ForegroundColor Yellow }
        elseif (Test-SlotAvailable $all[0]) { Write-Host (Open-Slot -Slot 1 -Mode $initialMode -AlreadyRunning:([bool]$all[0].Running)) -ForegroundColor Yellow }
        exit 0
    }
    foreach ($s in $slots) {
        Write-Host "Подгружаю слот #$($s.Slot)..." -ForegroundColor Cyan
        [void](Open-Slot -Slot $s.Slot -Mode $initialMode -AlreadyRunning:([bool]$s.Running) -SignedIn:([bool]$s.SignedIn))
        Start-Sleep -Seconds 4
    }
    exit 0
}

if ($ListOnly) {
    $slots = Get-SlotsState -Count $script:SlotCount -ForceFresh:$Fresh -CacheOnly:(-not $Fresh)
    $freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)
    $nowStr = (Get-Date).ToString("HH:mm:ss")
    $maxW = Get-SafeWidth
    $bar = "=" * [Math]::Min($maxW, 118)
    Write-SafeLine -Text $bar -MaxWidth $maxW -Color ([ConsoleColor]::Cyan)
    Write-SafeLine -Text "  Freehand + ChatGPT: пульт на $($script:SlotCount) слотов (лимиты 5ч / Нед и сброс)" -MaxWidth $maxW -Color ([ConsoleColor]::Cyan)
    Write-SafeLine -Text $bar -MaxWidth $maxW -Color ([ConsoleColor]::Cyan)
    Write-SafeLine -Text "  Свободно RAM: $freeRam ГБ   |   Обновлено: $nowStr   |   Профили: $UserDataDir" -MaxWidth $maxW -Color ([ConsoleColor]::DarkGray)
    Write-SlotHeader $maxW
    foreach ($s in $slots) {
        Write-SlotLine -SlotObj $s -IsRefreshing:$false -Spinner "|" -MaxWidth $maxW
    }
    exit 0
}

$mode = $initialMode
$refreshProc = $null
$statusNote = ""
$spinnerFrames = @("|", "/", "-", "\")
$spinIdx = 0
$pageSize = 10
$pageIdx = 0
$interactiveTty = $true
try {
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) { $interactiveTty = $false }
} catch { $interactiveTty = $false }

$slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
$lastUpdated = (Get-Date).ToString("HH:mm:ss")
$freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)

if ($Fresh -or (Needs-AutoRefresh $slots)) {
    if (Has-LinkedLimits $slots) {
        $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount
    }
}

$script:RowMeta = 4
$script:RowSlotsStart = 4
$script:RowNote = 23
$script:RowPrompt = 24
$script:LastWidth = Get-SafeWidth


function Get-PageCount {
    param([int]$Total, [int]$Size)
    return [Math]::Max(1, [int][Math]::Ceiling($Total / [double]$Size))
}

function Get-PageSlice {
    param($AllSlots, [int]$Page, [int]$Size)
    $start = $Page * $Size
    $end = [Math]::Min($AllSlots.Count - 1, $start + $Size - 1)
    if ($start -gt $end) { return @() }
    return @($AllSlots[$start..$end])
}

function Render-MetaLine {
    param([bool]$IsRefreshing, [string]$Spinner, [int]$MaxWidth, [int]$Page, [int]$TotalPages)
    $sync = if ($IsRefreshing) { "Обновление [$Spinner]" } else { "Обновлено $lastUpdated" }
    $color = if ($IsRefreshing) { 'Cyan' } else { 'Gray' }
    $line = " Слотов: $script:SlotCount  |  Стр. $($Page + 1)/$TotalPages  |  Свободно: $freeRam ГБ  |  $sync"
    Write-SafeLine $line $MaxWidth $color
}

function Render-NoteLine {
    param([string]$Note, [int]$MaxWidth)
    $text = if ($Note) { ' > ' + ($Note -replace '\p{Cc}', ' ') } else { '' }
    Write-SafeLine $text $MaxWidth Yellow
}

function Render-PromptLine {
    param([string]$InputBuf, [int]$MaxWidth)
    $prefix = ' Команда > '
    $room = $MaxWidth - $prefix.Length
    if ($InputBuf.Length -gt $room) { $InputBuf = $InputBuf.Substring($InputBuf.Length - $room) }
    Write-Host $prefix -NoNewline -ForegroundColor Cyan
    Write-Host $InputBuf.PadRight($room) -NoNewline -ForegroundColor White
    try { [Console]::SetCursorPosition(($prefix.Length + $InputBuf.Length), $script:RowPrompt) } catch {}
}

function Update-PromptInput {
    param([string]$InputBuf)
    try {
        if ($script:RowPrompt -ge [Console]::BufferHeight) { $script:LastWidth = -1; return }
        [Console]::SetCursorPosition(0, $script:RowPrompt)
        Render-PromptLine -InputBuf $InputBuf -MaxWidth (Get-SafeWidth)
    } catch { $script:LastWidth = -1 }
}

function Render-FullScreen {
    param($AllSlots, [string]$Mode, [bool]$IsRefreshing, [string]$Spinner, [string]$Note, [string]$InputBuf, [int]$Page)
    $maxW = Get-SafeWidth
    $script:LastWidth = $maxW
    $totalPages = Get-PageCount $AllSlots.Count $pageSize
    $Page = [Math]::Max(0, [Math]::Min($Page, $totalPages - 1))
    $slice = @(Get-PageSlice $AllSlots $Page $pageSize)
    $label = switch ($Mode) {
        'smart'   { 'Умный: Freehand, для новых также ChatGPT' }
        'both'    { 'Freehand и ChatGPT' }
        'browser' { 'Только ChatGPT в Chrome' }
        default   { $Mode }
    }

    try { Clear-Host } catch {}
    # Координаты после очистки; ввод без перевода строки.
    $script:RowMeta = 1
    $script:RowSlotsStart = 4
    $script:RowNote = $script:RowSlotsStart + $pageSize + 7
    $script:RowPrompt = $script:RowNote + 1
    Write-SafeLine " Freehand  |  Режим: $label" $maxW White
    Render-MetaLine $IsRefreshing $Spinner $maxW $Page $totalPages
    Write-SafeLine '' $maxW
    Write-SlotHeader $maxW
    for ($row = 0; $row -lt $pageSize; $row++) {
        if ($row -lt $slice.Count) {
            Write-SlotLine $slice[$row] $IsRefreshing $Spinner $maxW
        } else {
            Write-SafeLine '' $maxW
        }
    }
    Write-SafeLine ('-' * $maxW) $maxW DarkGray
    Write-SafeLine " [1..$script:SlotCount] Открыть слот     [N/Enter] Следующий настроенный    [E] Пустой" $maxW
    Write-SafeLine ' [A] Все настроенные       [M] Сменить режим                [R] Обновить' $maxW
    Write-SafeLine ' [L/L3] Подключить лимиты  [X] Стоп всех серверов           [X3] Стоп №3' $maxW
    Write-SafeLine ' [+/+3] Добавить 5 или 3   [S 25] Задать число слотов       [Esc] Стереть' $maxW
    Write-SafeLine ' [← →] или [< >] Страницы  [Q] Выйти, оставив окна открытыми' $maxW Cyan
    Write-SafeLine ' ФОН = окно закрыто, сервер работает. Введите номер, чтобы вернуться.' $maxW DarkGray
    Render-NoteLine $Note $maxW
    Render-PromptLine $InputBuf $maxW
}


function Update-InPlace {
    param($AllSlots, [bool]$IsRefreshing, [string]$Spinner, [string]$Note, [string]$InputBuf, [int]$Page)
    $maxW = Get-SafeWidth
    if ($maxW -ne $script:LastWidth) {
        Render-FullScreen -AllSlots $AllSlots -Mode $mode -IsRefreshing:$IsRefreshing -Spinner $Spinner -Note $Note -InputBuf $InputBuf -Page $Page
        return
    }
    $totalPages = Get-PageCount -Total $AllSlots.Count -Size $pageSize
    if ($Page -ge $totalPages) { $Page = $totalPages - 1 }
    if ($Page -lt 0) { $Page = 0 }
    $slice = @(Get-PageSlice -AllSlots $AllSlots -Page $Page -Size $pageSize)
    try {
        [Console]::CursorVisible = $false
        [Console]::SetCursorPosition(0, $script:RowMeta)
        Render-MetaLine -IsRefreshing:$IsRefreshing -Spinner $Spinner -MaxWidth $maxW -Page $Page -TotalPages $totalPages
        for ($idx = 0; $idx -lt $pageSize; $idx++) {
            [Console]::SetCursorPosition(0, $script:RowSlotsStart + $idx)
            if ($idx -lt $slice.Count) {
                Write-SlotLine -SlotObj $slice[$idx] -IsRefreshing:$IsRefreshing -Spinner $Spinner -MaxWidth $maxW
            } else {
                Write-SafeLine -Text "" -MaxWidth $maxW -Color ([ConsoleColor]::Gray)
            }
        }
        [Console]::SetCursorPosition(0, $script:RowNote)
        Render-NoteLine -Note $Note -MaxWidth $maxW
        [Console]::SetCursorPosition(0, $script:RowPrompt)
        Render-PromptLine -InputBuf $InputBuf -MaxWidth $maxW
        [Console]::CursorVisible = $true
    } catch {
        try { [Console]::CursorVisible = $true } catch {}
    }
}

try {
    $isRef = ($null -ne $refreshProc -and -not $refreshProc.HasExited)
    Render-FullScreen -AllSlots $slots -Mode $mode -IsRefreshing:$isRef -Spinner $spinnerFrames[0] -Note $statusNote -InputBuf "" -Page $pageIdx

    $inputBuf = ""
    $lastPollCache = [DateTime]::UtcNow
    $lastSpinTick = [DateTime]::UtcNow
    $lastWindowCheck = [DateTime]::MinValue

    while ($true) {
        $choice = $null

        if ($interactiveTty) {
            while ($null -eq $choice) {
                $nowUtc = [DateTime]::UtcNow
                $wasRefreshing = ($null -ne $refreshProc)
                $stillRefreshing = $false
                $justFinished = $false

                if ($wasRefreshing) {
                    if ($refreshProc.HasExited) {
                        Stop-BackgroundProcess $refreshProc
                        $refreshProc = $null
                        $justFinished = $true
                    } else {
                        $stillRefreshing = $true
                    }
                }

                if ($justFinished) {
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                    $freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)
                    $lastUpdated = (Get-Date).ToString("HH:mm:ss")
                    Update-InPlace -AllSlots $slots -IsRefreshing:$false -Spinner "|" -Note $statusNote -InputBuf $inputBuf -Page $pageIdx
                    $lastPollCache = $nowUtc
                } elseif ($stillRefreshing) {
                    if (($nowUtc - $lastPollCache).TotalMilliseconds -ge 1200) {
                        $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                        $lastPollCache = $nowUtc
                    }
                    if (($nowUtc - $lastSpinTick).TotalMilliseconds -ge 200) {
                        $spinIdx = ($spinIdx + 1) % $spinnerFrames.Count
                        Update-InPlace -AllSlots $slots -IsRefreshing:$true -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf $inputBuf -Page $pageIdx
                        $lastSpinTick = $nowUtc
                    }
                }

                # Window checks are native to Windows. Only recheck the WSL cache while
                # waiting for a newly launched server (bounded to 15 seconds).
                if (($nowUtc - $lastWindowCheck).TotalMilliseconds -ge 900) {
                    $lastWindowCheck = $nowUtc
                    if ($nowUtc -ge $script:RecheckServersAt) {
                        $script:RecheckServersAt = [datetime]::MaxValue
                        $slots = @(Get-SlotsState -Count $script:SlotCount -CacheOnly)
                        $changed = $true
                    } else {
                        $changed = Update-ProfileWindows $slots (Get-ProfileWindows) $nowUtc
                    }
                    if ($changed -or (Get-SafeWidth) -ne $script:LastWidth) {
                        Update-InPlace -AllSlots $slots -IsRefreshing:$stillRefreshing -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf $inputBuf -Page $pageIdx
                    }
                }
                if ([Console]::KeyAvailable) {
                    $k = [Console]::ReadKey($true)
                    if ($k.Key -eq [ConsoleKey]::Enter) {
                        $choice = $inputBuf.Trim()
                        $inputBuf = ""
                        break
                    } elseif ($k.Key -eq [ConsoleKey]::LeftArrow -and $inputBuf.Length -eq 0) {
                        $totalP = Get-PageCount -Total $slots.Count -Size $pageSize
                        if ($totalP -gt 1) {
                            $pageIdx = ($pageIdx - 1 + $totalP) % $totalP
                            $isR = ($null -ne $refreshProc -and -not $refreshProc.HasExited)
                            Update-InPlace -AllSlots $slots -IsRefreshing:$isR -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf "" -Page $pageIdx
                        }
                    } elseif ($k.Key -eq [ConsoleKey]::RightArrow -and $inputBuf.Length -eq 0) {
                        $totalP = Get-PageCount -Total $slots.Count -Size $pageSize
                        if ($totalP -gt 1) {
                            $pageIdx = ($pageIdx + 1) % $totalP
                            $isR = ($null -ne $refreshProc -and -not $refreshProc.HasExited)
                            Update-InPlace -AllSlots $slots -IsRefreshing:$isR -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf "" -Page $pageIdx
                        }
                    } elseif ($k.Key -eq [ConsoleKey]::Backspace) {
                        if ($inputBuf.Length -gt 0) {
                            $inputBuf = $inputBuf.Substring(0, $inputBuf.Length - 1)
                            Update-PromptInput $inputBuf
                        }
                    } elseif ($k.Key -eq [ConsoleKey]::Escape) {
                        $inputBuf = ""
                        Update-PromptInput $inputBuf
                    } elseif (-not [char]::IsControl($k.KeyChar) -and $inputBuf.Length -lt 16) {
                        $inputBuf += $k.KeyChar
                        Update-PromptInput $inputBuf
                    }
                } else {
                    Start-Sleep -Milliseconds 60
                }
            }
        } else {
            $rawChoice = Read-Host "Команда"
            if ($null -eq $rawChoice) { break }
            $choice = $rawChoice.Trim()
        }

        if ([string]::IsNullOrWhiteSpace($choice)) { $choice = "N" }
        [void](Update-ProfileWindows $slots (Get-ProfileWindows))
        $up = $choice.ToUpperInvariant()
        if ($up -match '[0-9]{4,}') { $up = 'INVALID' }
        $needFullRedraw = $false
        $statusNote = ""

        switch -Regex ($up) {
            '^\d+$' {
                $n = [int]$up
                if ($n -lt 1 -or $n -gt $script:SlotCount) {
                    $statusNote = "Слот #$n вне диапазона 1..$($script:SlotCount). Увеличьте слоты командой + или S $n."
                } else {
                    $targetSlot = $slots | Where-Object { $_.Slot -eq $n } | Select-Object -First 1
                    $statusNote = Open-Slot -Slot $n -Mode $mode -AlreadyRunning:([bool]($targetSlot -and $targetSlot.Running)) -SignedIn:([bool]($targetSlot -and $targetSlot.SignedIn))
                    $pageIdx = [int][Math]::Floor(($n - 1) / $pageSize)
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                }
            }
            '^<$' {
                $totalP = Get-PageCount -Total $slots.Count -Size $pageSize
                $pageIdx = ($pageIdx - 1 + $totalP) % $totalP
            }
            '^>$' {
                $totalP = Get-PageCount -Total $slots.Count -Size $pageSize
                $pageIdx = ($pageIdx + 1) % $totalP
            }
            '^\+(\d*)$' {
                $add = if ($Matches[1]) { [int]$Matches[1] } else { 5 }
                if ($add -lt 1) { $add = 1 }
                $newCount = [Math]::Min(500, $script:SlotCount + $add)
                $script:SlotCount = $newCount
                $script:Cfg.slot_count = $newCount
                Save-Config -Path $script:CfgFile -Cfg $script:Cfg
                Sync-WslSlotCount -Distro $WslDistro -Count $newCount
                $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                $statusNote = "Количество слотов увеличено до $($script:SlotCount)."
                $needFullRedraw = $true
            }
            '^S\s*(\d+)$' {
                $want = [int]$Matches[1]
                if ($want -lt 1 -or $want -gt 500) {
                    $statusNote = "Допустимое количество слотов: от 1 до 500."
                } else {
                    $highestActive = 0
                    foreach ($s in $slots) { if ($s.SignedIn -or $s.Running -or $s.WindowState -in 'open','starting') { $highestActive = $s.Slot } }
                    if ($want -lt $highestActive) {
                        $want = $highestActive
                        $statusNote = "Нельзя уменьшить ниже активного слота #$highestActive; установлено $want."
                    } else {
                        $statusNote = "Количество слотов установлено: $want."
                    }
                    $script:SlotCount = $want
                    $script:Cfg.slot_count = $want
                    Save-Config -Path $script:CfgFile -Cfg $script:Cfg
                    Sync-WslSlotCount -Distro $WslDistro -Count $want
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                    $totalP = Get-PageCount -Total $slots.Count -Size $pageSize
                    if ($pageIdx -ge $totalP) { $pageIdx = $totalP - 1 }
                    $needFullRedraw = $true
                }
            }
            '^N$' {
                $nextSlot = $slots | Where-Object { $_.Configured -and (Test-SlotAvailable $_) } | Select-Object -First 1
                if ($nextSlot) {
                    $statusNote = Open-Slot -Slot $nextSlot.Slot -Mode $mode -AlreadyRunning:([bool]$nextSlot.Running) -SignedIn:([bool]$nextSlot.SignedIn)
                    $pageIdx = [int][Math]::Floor(($nextSlot.Slot - 1) / $pageSize)
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                } else {
                    $emptySlot = $slots | Where-Object { -not $_.Configured -and (Test-SlotAvailable $_) } | Select-Object -First 1
                    if ($emptySlot) {
                        $statusNote = "Все настроенные уже открыты. Нажмите E, чтобы открыть пустой слот #$($emptySlot.Slot)."
                    } else {
                        $statusNote = "Все $($script:SlotCount) слотов уже открыты. Нажмите +, чтобы добавить новые слоты."
                    }
                }
            }
            '^E$' {
                $emptySlot = $slots | Where-Object { -not $_.Configured -and (Test-SlotAvailable $_) } | Select-Object -First 1
                if ($emptySlot) {
                    $statusNote = Open-Slot -Slot $emptySlot.Slot -Mode $mode -AlreadyRunning:([bool]$emptySlot.Running) -SignedIn:$false
                    $pageIdx = [int][Math]::Floor(($emptySlot.Slot - 1) / $pageSize)
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                } else {
                    $statusNote = "Пустых слотов больше нет (все $($script:SlotCount) заняты). Нажмите + чтобы добавить слоты."
                }
            }
            '^A$' {
                $toOpen = @($slots | Where-Object { $_.Configured -and (Test-SlotAvailable $_) })
                if ($toOpen.Count -eq 0) {
                    $statusNote = "Все настроенные слоты уже открыты."
                } else {
                    foreach ($slotItem in $toOpen) {
                        $statusNote = "Подгружаю слот #$($slotItem.Slot)..."
                        $isRefNow = ($null -ne $refreshProc -and -not $refreshProc.HasExited)
                        Update-InPlace -AllSlots $slots -IsRefreshing:$isRefNow -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf "" -Page $pageIdx
                        [void](Open-Slot -Slot $slotItem.Slot -Mode $mode -AlreadyRunning:([bool]$slotItem.Running) -SignedIn:([bool]$slotItem.SignedIn))
                        Start-Sleep -Seconds 3
                        $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                    }
                    $statusNote = "Подгружено слотов: $($toOpen.Count)."
                }
            }
            '^L$' {
                $needLim = $slots | Where-Object { $_.SignedIn -and ($_.Limits.state -ne "ok") } | Select-Object -First 1
                if ($needLim) {
                    Stop-BackgroundProcess $refreshProc
                    $refreshProc = $null
                    Link-SlotLimits -Slot $needLim.Slot
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                    if (Has-LinkedLimits $slots) { $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount }
                    $pageIdx = [int][Math]::Floor(($needLim.Slot - 1) / $pageSize)
                    $statusNote = "Лимиты слота #$($needLim.Slot) подключены, идёт обновление..."
                    $needFullRedraw = $true
                } else {
                    $statusNote = "У всех вошедших слотов лимиты уже подключены (для перепривязки: L1..L$($script:SlotCount))."
                }
            }
            '^L(\d+)$' {
                $n = [int]$Matches[1]
                if ($n -lt 1 -or $n -gt $script:SlotCount) {
                    $statusNote = "Слот #$n вне диапазона 1..$($script:SlotCount)."
                } else {
                    Stop-BackgroundProcess $refreshProc
                    $refreshProc = $null
                    Link-SlotLimits -Slot $n
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                    if (Has-LinkedLimits $slots) { $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount }
                    $pageIdx = [int][Math]::Floor(($n - 1) / $pageSize)
                    $statusNote = "Лимиты слота #$n подключены, идёт обновление..."
                    $needFullRedraw = $true
                }
            }
            '^M$' {
                $mode = switch ($mode) {
                    "smart"   { "both" }
                    "both"    { "browser" }
                    default   { "smart" }
                }
                $script:Cfg.default_mode = $mode
                Save-Config -Path $script:CfgFile -Cfg $script:Cfg
                $needFullRedraw = $true
            }
            '^X$' {
                Stop-FreehandSlot -Target "all"
                $script:StartingSlots.Clear()
                $script:StartingServers.Clear()
                $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                $freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)
                $statusNote = "Все фоновые серверы Freehand остановлены."
            }
            '^X(\d+)$' {
                $n = [int]$Matches[1]
                if ($n -lt 1 -or $n -gt $script:SlotCount) {
                    $statusNote = "Слот #$n вне диапазона 1..$($script:SlotCount)."
                } else {
                    Stop-FreehandSlot -Target "$n"
                    $script:StartingSlots.Remove($n)
                    $script:StartingServers.Remove($n)
                    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                    $freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)
                    $statusNote = "Сервер Freehand слота #$n остановлен."
                }
            }
            '^R$' {
                $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                $freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)
                $lastUpdated = (Get-Date).ToString("HH:mm:ss")
                if (Has-LinkedLimits $slots) {
                    if ($null -eq $refreshProc -or $refreshProc.HasExited) {
                        Stop-BackgroundProcess $refreshProc
                        $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount
                    }
                    $statusNote = "Статусы обновлены; лимиты подгружаются в фоне..."
                } else {
                    $statusNote = "Статусы обновлены (лимиты не подключены — нажмите L)."
                }
            }
            '^Q$' {
                break
            }
            default {
                $statusNote = "Неизвестная команда: $choice"
            }
        }
        if ($up -eq "Q") { break }

        $isRefNow = ($null -ne $refreshProc -and -not $refreshProc.HasExited)
        if ($needFullRedraw) {
            Render-FullScreen -AllSlots $slots -Mode $mode -IsRefreshing:$isRefNow -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf "" -Page $pageIdx
        } else {
            Update-InPlace -AllSlots $slots -IsRefreshing:$isRefNow -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf "" -Page $pageIdx
        }
    }
} finally {
    try { [Console]::CursorVisible = $true } catch {}
    Stop-BackgroundProcess $refreshProc
    Write-Host ""
}
