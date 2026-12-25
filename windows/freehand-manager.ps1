param(
    [string]$ConfigPath = "",
    [int]$SlotCount = 0,
    [switch]$Next,
    [switch]$NextEmpty,
    [switch]$LoadConfigured,
    [switch]$BrowserOnly,
    [switch]$ListOnly,
    [switch]$Fresh,
    [switch]$NoAutoRefresh,
    [switch]$LibraryOnly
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
        studio_theme         = "dark"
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
            if ($loaded.studio_theme -eq "light") { $cfg.studio_theme = "light" }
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

# A new timestamp does not supersede a stale flag from the source.
function Test-QuotaDisplayStale($SlotObj) {
    $lim = $SlotObj.Limits
    if ($SlotObj.Disabled -or $script:InitialCache -or $script:LimitsWarning -or
        $lim.state -ne 'ok' -or $lim.stale -or -not $lim.checked) { return $true }
    try {
        $age = ([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0) - [double]$lim.checked
        return (-not ($age -ge 0 -and $age -lt 120))
    } catch { return $true }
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

    switch ($state) {
        'banned'               { return @{Text='Блокировка аккаунта · ответ сервиса'; Color='Red'} }
        'suspended'            { return @{Text='Действие аккаунта приостановлено'; Color='Red'} }
        'deactivated'          { return @{Text='Аккаунт деактивирован'; Color='Red'} }
        'subscription_expired' { return @{Text='Срок подписки истёк'; Color='Yellow'} }
        'denied'               { return @{Text='Нет доступа к лимитам · причина не указана'; Color='Yellow'} }
        'throttled'            { return @{Text='Слишком много запросов · пауза 5 мин'; Color='Yellow'} }
        'missing'              { return @{Text='Не установлен Codex CLI'; Color='Yellow'} }
    }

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
        if (Test-QuotaDisplayStale $SlotObj) {
            $text = "Кэш · $text"
            if (-not $mismatch) { $col = 'DarkGray' }
        }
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
        $det = switch ([string]$lim.detail) {
            'connection failed' { 'нет связи с сервисом' }
            'timeout' { 'превышено время ожидания' }
            'service unavailable' { 'сервис не отвечает' }
            'client initialization failed' { 'ошибка запуска Codex CLI' }
            'no rate limits returned' { 'сервис не вернул данные' }
            default { 'временно недоступны' }
        }
        return @{ Text = "Лимиты: $det · R — повторить"; Color = 'Yellow' }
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
    return (!$Item.Disabled -and ($Item.WindowState -eq 'closed' -or ($Item.WindowState -eq 'unknown' -and -not $Item.Running)))
}

function Test-EmptySlot($Item) {
    # A closed window alone does not mean a profile is unused.
    return (!$Item.Configured -and !$Item.SignedIn -and !$Item.Running -and !$Item.HasCookies -and
        !$Item.Email -and $Item.Limits.state -eq 'unlinked' -and (Test-SlotAvailable $Item))
}

function Test-CanLinkLimits($Item) {
    # Cache misses, transport failures and quota exhaustion are not sign-outs.
    return ($Item.SignedIn -and $Item.Limits.state -in 'unlinked','signed_out')
}

function Get-NextReadySlot {
    param($Slots, [int]$After = 0)

    $now = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
    # Sort numerically, putting the wrapped part of the cycle last.
    $ordered = $Slots | Sort-Object { [int]$_.Slot -le $After }, { [int]$_.Slot }
    foreach ($s in $ordered) {
        if (-not $s.SignedIn -or -not (Test-SlotAvailable $s)) { continue }
        $lim = $s.Limits
        if ($lim.state -ne 'ok' -or $lim.stale -or -not $lim.checked) { continue }
        $email = ([string]$s.Email).Trim()
        $other = ([string]$lim.codex_email).Trim()
        if ($email -and $other -and $email -ne $other) { continue }

        try {
            $age = $now - [double]$lim.checked
            if (-not ($age -ge 0 -and $age -lt 120)) { continue }
            $ready = $false
            foreach ($w in $lim.windows) {
                if ($w.minutes -notin 300, 10080) { continue }
                $remaining = [double]$w.remaining_percent
                $ready = $remaining -gt 10 -and $remaining -le 100
                if (-not $ready) { break }
            }
            if ($ready) { return $s }
        } catch {
            # Malformed timestamps or percentages cannot confirm a quota.
            continue
        }
    }
    return $null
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
        $configured = $signedIn -or $hasChrome -or $hasCookies -or ($fh -and $fh.api_keys) -or ($fh -and $fh.limits.state -ne 'unlinked')
        $browserStamp = if ([IO.Directory]::Exists($profDir)) { [IO.Directory]::GetCreationTimeUtc($profDir).Ticks } else { 0 }

        [PSCustomObject]@{
            Slot       = $i
            Configured = [bool]$configured
            BrowserStamp = $browserStamp
            ResetStamp = if ($fh) { [string]$fh.reset_stamp } else { '' }
            Disabled   = (!$fh -or [bool]$fh.disabled)
            SubscriptionExpiresAt = if ($fh) { $fh.subscription_expires_at } else { $null }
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

function Set-FhProfileEnabled {
    param([int]$Slot, [bool]$Enabled, [string]$ExpectedStamp)
    if ($Slot -lt 1 -or $Slot -gt 500 -or $ExpectedStamp -notmatch '^[0-9]+-[0-9]+-[0-9]+-[0-9]+$') { return $false }
    $action = if ($Enabled) { 'enable' } else { 'disable' }
    try {
        $result = & wsl.exe -d $WslDistro -- sh -c "exec `$HOME/.local/bin/fh-profile $action $Slot $ExpectedStamp" 2>$null
        if ($LASTEXITCODE -ne 0) { return $false }
        $row = ($result -join "`n") | ConvertFrom-Json -ErrorAction Stop
        return ($row.slot -eq $Slot -and $row.enabled -is [bool] -and $row.enabled -eq $Enabled)
    } catch { return $false }
}

function Start-BackgroundLimitsRefresh {
    param([int]$Count, [switch]$Automatic, [switch]$Opening)
    $extra = if ($Opening) { ' --opening' } elseif ($Automatic) { ' --auto' } else { '' }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'wsl.exe'
    # Older wsl.exe versions treat unnecessary quotes around Ubuntu as literal characters.
    $name = if ($WslDistro -match '\s') { '"' + $WslDistro + '"' } else { $WslDistro }
    $psi.Arguments = "-d $name -- sh -c `"exec `$HOME/.local/bin/fh-refresh-limits --menu --count $Count$extra`""
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    $script:NextLimitsAt = [datetime]::UtcNow.AddSeconds(60)
    $script:RefreshDeadline = [datetime]::UtcNow.AddSeconds(75)
    try {
        [void]$p.Start()
        # Drain the pipe asynchronously even for 500 slots. No WSL cache reads on the UI timer.
        $script:LimitsOutput = $p.StandardOutput.ReadToEndAsync()
        return $p
    } catch {
        $p.Dispose()
        $script:LimitsWarning = 'Не удалось запустить проверку лимитов'
        return $null
    }
}

function Test-LimitsDue {
    param($AllSlots, $Process, [datetime]$Now)
    if (-not $script:AutoLimits -or $null -ne $Process -or $Now -lt $script:NextLimitsAt) { return $false }
    return (Has-LinkedLimits $AllSlots)
}

function Receive-BackgroundLimits {
    param($AllSlots, [int]$ExitCode, $OutputTask)
    if ($ExitCode -eq 75) {
        $script:NextLimitsAt = [datetime]::UtcNow.AddSeconds(8)
        $script:LimitsWarning = 'Лимиты обновляет другое окно'
        return
    }
    try {
        $failure = "WSL: код $ExitCode"
        if ($ExitCode -ne 0 -or $null -eq $OutputTask) { throw 'refresh failed' }
        $failure = 'Неполный ответ WSL'
        # Some versions of WSL print a startup warning before the worker's one-line JSON.
        $text = ($OutputTask.GetAwaiter().GetResult().Trim() -split "`n")[-1].Trim()
        if (-not $text.StartsWith('[')) { throw 'invalid result' }
        $rows = $text | ConvertFrom-Json -ErrorAction Stop
        $updates = @{}
        foreach ($row in $rows) {
            if ($null -eq $row.limits -or -not $row.limits.state) { throw 'invalid row' }
            $updates[[int]$row.slot] = $row.limits
        }
        foreach ($s in $AllSlots) {
            if ($updates.ContainsKey([int]$s.Slot)) { $s.Limits = $updates[[int]$s.Slot] }
            elseif ($s.Limits.state -ne 'missing') { $s.Limits = [pscustomobject]@{ state='unlinked' } }
        }
        $script:LimitsWarning = ''
        $script:InitialCache = $false
        $script:FailedSlots = @($AllSlots | Where-Object { $_.Limits.state -eq 'error' }).Count
    } catch {
        $script:LimitsWarning = "$failure · показан кэш"
    }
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

# Chromium keeps Local State in memory across all windows in this user-data-dir.
# Only the FH Menu browser group needs to exit; never terminate any browser here.
function Test-ManagedBrowserOpen {
    $windows = Get-ProfileWindows
    if ($null -eq $windows -or $windows.Count) { return $true }
    $root = [IO.Path]::GetFullPath($UserDataDir).TrimEnd('\')
    $processes = Get-CimInstance Win32_Process -Filter "Name='chrome.exe' OR Name='msedge.exe' OR Name='brave.exe'" -ErrorAction Stop
    foreach ($p in $processes) {
        if ($p.CommandLine -match '(?i)--user-data-dir(?:=|\s+)(?:"([^"]+)"|([^\s"]+))') {
            $dir = if ($Matches[1]) { $Matches[1] } else { $Matches[2] }
            if ([IO.Path]::GetFullPath($dir).TrimEnd('\') -eq $root) { return $true }
        }
    }
    return $false
}

function Reset-MenuProfile($Target) {
    $n = [int]$Target.Slot
    if ($n -lt 1 -or $n -gt 500 -or $Target.ResetStamp -notmatch '^\d+-\d+-\d+-\d+$') {
        return 'Не удалось проверить профиль. Обновите FH Menu и нажмите F5.'
    }
    $ErrorActionPreference = 'Stop'
    try {
        $root = [IO.Path]::GetFullPath($UserDataDir).TrimEnd('\')
        $expected = [IO.Path]::GetFullPath((Join-Path $script:Cfg.data_dir 'browsers\chrome'))
        if ($root -ne $expected) { return 'Каталог браузера не совпадает с настройками FH Menu.' }
        $current = Get-SlotsState -Count $script:SlotCount -CacheOnly | Where-Object Slot -eq $n | Select-Object -First 1
        if (!$current -or $current.ResetStamp -ne $Target.ResetStamp -or $current.Email -ne $Target.Email -or
            $current.BrowserStamp -ne $Target.BrowserStamp -or $current.SignedIn -ne $Target.SignedIn) {
            return 'Данные профиля изменились. Проверьте список и повторите.'
        }
        if ($current.Running -or $current.WindowState -ne 'closed') { return "Сначала закройте окно и остановите сервер #$n." }
        if (Test-ManagedBrowserOpen) { return 'Закройте окна браузера FH Menu и повторите. Личный браузер закрывать не нужно.' }
        foreach ($path in @($root, (Join-Path $root "Freehand-$n"), (Join-Path $root 'Local State'))) {
            if ([IO.File]::Exists($path) -or [IO.Directory]::Exists($path)) {
                if ([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint) { return 'Очистка перенаправленного каталога запрещена.' }
            }
        }
        $token = [guid]::NewGuid().ToString('N')
        $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($root))
        $stamp = $Target.ResetStamp
        $reply = & wsl.exe -d $WslDistro -- sh -c "exec `$HOME/.local/bin/fh-reset --confirmed $n $stamp $token $encoded" 2>$null
        if ($LASTEXITCODE) { return 'Не удалось выполнить очистку. Проверьте WSL и обновите FH Menu.' }
        $result = [string]($reply | Select-Object -Last 1)
        switch ($result) {
            'busy' { return "Профиль #$n занят. Дождитесь завершения задач, входа и проверки лимитов." }
            'changed' { return 'Данные изменились. Обновите список перед повторной очисткой.' }
            'unsafe' { return 'Не удалось подтвердить безопасные пути профиля. Проверьте настройки FH Menu.' }
        }
        if ($result -notin 'cleared','partial') { return 'Очистка не завершена. Закройте браузер FH Menu и проверьте доступ к файлам.' }
        $stage = Join-Path $root ".fh-clear-$token"
        try {
            if ([IO.Directory]::Exists($stage)) { [IO.Directory]::Delete($stage,$true) }
        } catch { return "Профиль #$n отключён, но остались файлы: $stage" }
        if ($result -eq 'partial') { return "Профиль #$n отключён, но остались файлы WSL: ~/.fh-clear-$token" }
        return "Профиль #$n очищен. Откройте его двойным щелчком для нового входа."
    } catch { return 'Ошибка проверки или очистки. Нажмите F5 и проверьте состояние профиля.' }
}

# Apply Chrome's built-in balanced Memory Saver once, before the first clean launch.
# No browser restart, background service or overrides of subsequent user settings.
function Initialize-FhMemorySaver {
    $pending = Join-Path $PSScriptRoot '.fh-memory-pending'
    if (![IO.File]::Exists($pending)) { return }
    $ErrorActionPreference = 'Stop'
    $tmp = $null
    try {
        $expected = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'browsers\chrome'))
        if ([IO.Path]::GetFileName($ChromeExe) -ne 'chrome.exe' -or [IO.Path]::GetFullPath($UserDataDir).TrimEnd('\') -ne $expected) { return }
        $state = Join-Path $expected 'Local State'
        if (![IO.File]::Exists($state)) { return }
        foreach ($item in @((Join-Path $PSScriptRoot 'browsers'),$expected,$state)) {
            if ([IO.File]::GetAttributes($item) -band [IO.FileAttributes]::ReparsePoint) { return }
        }
        if (Test-ManagedBrowserOpen) { return }
        $utf = [Text.UTF8Encoding]::new($false,$true)
        $raw = [IO.File]::ReadAllText($state,$utf)
        # Insert just one key, without serializing any unrelated Chromium preferences.
        if (!$raw.StartsWith('{') -or $raw.Length -lt 3) { return }
        $data = $raw | ConvertFrom-Json
        if ($data.PSObject.Properties['performance_tuning']) { [IO.File]::Delete($pending); return }
        $prefix = '"performance_tuning":{"high_efficiency_mode":{"state":2,"aggressiveness":1}},'
        $updated = $raw.Insert(1,$prefix)
        $check = ($updated | ConvertFrom-Json).performance_tuning.high_efficiency_mode
        if ($check.state -ne 2 -or $check.aggressiveness -ne 1) { return }
        $tmp = Join-Path $expected ('.fh-prefs-' + [guid]::NewGuid().ToString('N'))
        [IO.File]::WriteAllText($tmp,$updated,$utf)
        if ((Test-ManagedBrowserOpen) -or ![string]::Equals([IO.File]::ReadAllText($state,$utf),$raw,[StringComparison]::Ordinal)) { return }
        $rollback = $tmp + '.old'
        [IO.File]::Replace($tmp,$state,$rollback)
        if (![string]::Equals([IO.File]::ReadAllText($rollback,$utf),$raw,[StringComparison]::Ordinal)) {
            [IO.File]::Replace($rollback,$state,$tmp)
            return
        }
        [IO.File]::Delete($rollback)
        [IO.File]::Delete($pending)
    } catch { return } finally {
        if ($tmp) { try { [IO.File]::Delete($tmp) } catch {} }
    }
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
    Initialize-FhMemorySaver
    $openChatGptTab = ($Mode -eq "browser") -or ($Mode -eq "both") -or (($Mode -eq "smart") -and (-not $SignedIn))
    $startFreehand = ($Mode -ne "browser")

    try {
        if ($openChatGptTab) {
            & wsl.exe -d $WslDistro -- sh -c "exec `$HOME/.local/bin/fh-slot $Slot browser" 2>$null | Out-Null
            if ($LASTEXITCODE -ne 0) { return "Не удалось открыть профиль #${Slot}. Проверьте, включён ли он." }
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
            } elseif ($LASTEXITCODE -eq 77) {
                return "Профиль #$Slot отключён."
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

function Get-LinkResultNote([int]$Code) {
    switch ($Code) {
        0  { 'Вход завершён. Статус лимитов — в строке профиля.' }
        73 { 'Лимиты уже подключены. Повторный вход не нужен.' }
        75 { 'Подключение уже выполняется в другом окне.' }
        default { 'Подключение не завершено. Проверьте статус профиля.' }
    }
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
    # Preserve both reset timers even at the classic 80-column console width.
    return [Math]::Max(12, [Math]::Min(34, $MaxWidth - 68))
}

function Get-LimitLayout {
    param([int]$Width)
    $plan = if ($Width -ge 56) { 13 } else { 10 }
    $column = [int][Math]::Floor(($Width - $plan - 2) / 2.0)
    $meter = [Math]::Max(5, $column - 8)
    return @{Plan=$plan; Column=$column; Meter=$meter; Tail=$Width-$plan-2*$column-2}
}

function Write-SlotHeader {
    param([int]$MaxWidth)
    $account = 'Профиль'.PadRight((Get-SlotAccountWidth $MaxWidth))
    $left = "  № Окно       СРВ $account "
    $right = $MaxWidth - $left.Length
    $label = 'Лимиты и сброс'
    if ($right -ge 38) {
        $layout = Get-LimitLayout $right
        $name = if ($layout.Meter -ge 12) { '5ч · остаток','7д · остаток' } else { '5 ч','Нед.' }
        $label = 'Тариф'.PadRight($layout.Plan) + $name[0].PadRight($layout.Meter) + '   Сброс  ' + $name[1].PadRight($layout.Meter) + '   Сброс'
    }
    Write-SafeLine ($left + $label) $MaxWidth Cyan
}

function Write-QuotaMeter {
    param($Window, [int]$Width, [bool]$Stale)
    if ($null -eq $Window -or $null -eq $Window.remaining_percent) {
        Write-Host ('—'.PadLeft([int][math]::Ceiling($Width / 2.0)).PadRight($Width + 8)) -NoNewline -ForegroundColor DarkGray
        return
    }
    $remaining = [math]::Min(100.0, [math]::Max(0.0, [double]$Window.remaining_percent))
    $percent = if ($remaining -gt 0 -and $remaining -lt 1) { '<1%' }
               elseif ($remaining -gt 99 -and $remaining -lt 100) { '>99%' }
               else { [string][int][math]::Round($remaining, [MidpointRounding]::AwayFromZero) + '%' }
    $label = $percent.PadLeft([int][Math]::Floor(($Width + $percent.Length) / 2.0)).PadRight($Width)
    $fill = [int][Math]::Round($remaining * $Width / 100.0)
    if ($remaining -gt 0 -and $remaining -lt 100) { $fill = [Math]::Max(1, [Math]::Min($Width - 1, $fill)) }
    $color = if ($Stale) { 'Gray' } elseif ($remaining -le 5) { 'Red' } elseif ($remaining -le 25) { 'Yellow' } else { 'Green' }
    if ($fill -gt 0) {
        Write-Host $label.Substring(0,$fill) -NoNewline -ForegroundColor Black -BackgroundColor $color
    }
    if ($fill -lt $Width) {
        $ink = if ($remaining -eq 0 -and -not $Stale) { 'Red' } else { 'White' }
        Write-Host $label.Substring($fill) -NoNewline -ForegroundColor $ink -BackgroundColor DarkGray
    }
    $reset = Format-ResetLeft $Window.resets_at
    if ($reset.Length -gt 7) { $reset = $reset.Substring(0,7) }
    Write-Host $reset.PadLeft(8) -NoNewline -ForegroundColor $(if ($Stale) { 'DarkGray' } else { 'Gray' })
}

function Write-QuotaColumns {
    param($SlotObj, [int]$Width, [bool]$IsRefreshing, [string]$Spinner)
    $lim = $SlotObj.Limits
    $cachedError = $lim.state -eq 'error' -and $lim.last_ok -and $lim.windows
    if ($cachedError) {
        $age = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [double]$lim.last_ok
        $cachedError = $age -ge 0 -and $age -lt 3600
    }
    if ($lim.state -eq 'ok' -or $cachedError) {
        $other = ([string]$lim.codex_email).Trim()
        $email = ([string]$SlotObj.Email).Trim()
        if ($other -and $email -and $other -ne $email) {
            Write-SafeLine "[!] другая почта в лимитах · проверьте L$($SlotObj.Slot)" $Width Red
            return
        }
        $five = $null; $week = $null; $unusual = $false
        foreach ($w in @($lim.windows)) {
            if ($w.minutes -eq 300 -and $null -eq $five) { $five = $w }
            elseif ($w.minutes -eq 10080 -and $null -eq $week) { $week = $w }
            else { $unusual = $true }
        }
        if ($Width -ge 38 -and -not $unusual -and ($five -or $week)) {
            $layout = Get-LimitLayout $Width
            $plan = ([string]$lim.plan -replace '[^a-zA-Z0-9_-]', '').ToUpperInvariant()
            if (-not $plan) { $plan = '—' }
            $old = ([string]$lim.previous_plan -replace '[^a-zA-Z0-9_-]', '').ToUpperInvariant()
            $stale = Test-QuotaDisplayStale $SlotObj
            $planColor = if ($old -or $stale) { 'Yellow' } else { 'Cyan' }
            if ($old -and $old -ne $plan) {
                if (($old.Length + $plan.Length + 1) -lt $layout.Plan) { $plan = "$old→$plan" }
                else { $plan = "!$plan" }
            }
            if ($cachedError) {
                $reason = switch ($lim.detail) {
                    'timeout' { 'тайм' }
                    'connection failed' { 'сеть' }
                    'service unavailable' { 'серв' }
                    'no rate limits returned' { 'пуст' }
                    default { 'сбой' }
                }
                $minutes = [int][Math]::Floor($age / 60)
                $plan = if ($minutes -lt 1) { "~$reason <1м" } else { "~$reason ${minutes}м" }
            } elseif ($stale) { $plan = '~' + $plan }
            if ($plan.Length -ge $layout.Plan) { $plan = $plan.Substring(0, $layout.Plan - 2) + '…' }
            Write-Host $plan.PadRight($layout.Plan) -NoNewline -ForegroundColor $planColor
            Write-QuotaMeter $five $layout.Meter $stale
            Write-Host '  ' -NoNewline
            Write-QuotaMeter $week $layout.Meter $stale
            Write-Host (' ' * $layout.Tail)
            return
        }
    }
    $limits = Format-LimitsSummary -SlotObj $SlotObj -IsRefreshing:$IsRefreshing -Spinner $Spinner
    Write-SafeLine ($limits.Text -replace '\p{Cc}', ' ') $Width $limits.Color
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
    Write-QuotaColumns $SlotObj ($MaxWidth - $left.Length) $IsRefreshing $Spinner
}


if ($LibraryOnly) { return }

$initialMode = if ($BrowserOnly) { "browser" } else { [string]$script:Cfg.default_mode }

$noReadyNote = 'Нет свободного аккаунта со свежими лимитами >10%. R — обновить, номер — вручную.'
if ($Next) {
    $slots = Get-SlotsState -Count $script:SlotCount -ForceFresh
    $candidate = Get-NextReadySlot -Slots $slots -After 0
    if ($candidate) {
        Write-Host (Open-Slot -Slot $candidate.Slot -Mode $initialMode -AlreadyRunning:([bool]$candidate.Running) -SignedIn:([bool]$candidate.SignedIn)) -ForegroundColor Green
    } else {
        Write-Host 'Нет свободного аккаунта с подтверждённым остатком >10% во всех доступных окнах 5ч/нед.' -ForegroundColor Yellow
    }
    exit 0
}

if ($NextEmpty) {
    $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
    $candidate = $slots | Where-Object { Test-EmptySlot $_ } | Select-Object -First 1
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
$lastReady = 0
$pendingNext = $false
$script:AutoLimits = -not $NoAutoRefresh
$script:NextLimitsAt = [datetime]::UtcNow.AddSeconds(60)
$script:LimitsOutput = $null
$script:LimitsWarning = ''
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

$slots = @(Get-SlotsState -Count $script:SlotCount -CacheOnly)
$lastUpdated = (Get-Date).ToString('HH:mm:ss')
$script:InitialCache = $true
if (($interactiveTty -or $Fresh) -and (Has-LinkedLimits $slots)) {
    # Never wait for cache expiry on a new interactive launch, even with the periodic timer paused.
    $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount -Opening:(-not $Fresh)
}
$freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)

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
    $sync = if ($IsRefreshing -and $script:InitialCache) { "Кэш · запрашиваю лимиты [$Spinner]" }
            elseif ($IsRefreshing) { "Проверка [$Spinner]" }
            elseif ($script:InitialCache) { 'Нет подключённых лимитов' }
            elseif ($script:FailedSlots) { "Сбоев: $script:FailedSlots · ~ кэш · $lastUpdated" }
            else { "Проверено $lastUpdated" }
    $timer = if ($script:AutoLimits) { 'Авто 60с' } else { 'Авто выкл' }
    $color = if ($IsRefreshing) { 'Cyan' } elseif ($script:LimitsWarning -or $script:FailedSlots) { 'Yellow' } else { 'Gray' }
    if ($script:LimitsWarning -and -not $IsRefreshing) { $sync = $script:LimitsWarning }
    $line = " Слотов: $script:SlotCount  |  Стр. $($Page+1)/$TotalPages  |  $timer  |  $sync"
    if ($line.Length + 19 -le $MaxWidth) { $line += "  |  RAM: $freeRam ГБ" }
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
    $script:RowNote = $script:RowSlotsStart + $pageSize + 8
    $script:RowPrompt = $script:RowNote + 1
    Write-SafeLine " Freehand   /   $label   ·   Лимиты: остаток % и сброс" $maxW White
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
    Write-SafeLine " [1..$script:SlotCount] Открыть     [N/Enter] Следующий >10%  [E] Пустой    [A] Все" $maxW White
    Write-SafeLine ' [R] Лимиты сейчас   [T] Авто вкл/выкл      [L3] Подключить лимиты №3' $maxW Cyan
    Write-SafeLine ' [M] Режим           [+5] Добавить слоты    [S 25] Всего слотов' $maxW
    Write-SafeLine ' [← →] Страницы      [X3] Стоп №3           [X] Стоп всех серверов' $maxW
    Write-SafeLine ' [G] Studio          [Esc] Стереть          [Q] Выход без остановки серверов' $maxW
    Write-SafeLine '' $maxW
    Write-SafeLine ' ФОН — окно закрыто, сервер работает.   ~ кэш    ! смена тарифа' $maxW DarkGray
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
    $lastSpinTick = [DateTime]::UtcNow
    $lastWindowCheck = [DateTime]::MinValue

    while ($true) {
        $choice = $null

        if ($interactiveTty) {
            while ($null -eq $choice) {
                $nowUtc = [DateTime]::UtcNow
                if ($nowUtc -ge $script:NextLimitsAt -and $null -eq $refreshProc -and $script:AutoLimits) {
                    $due = Test-LimitsDue $slots $refreshProc $nowUtc
                    $script:NextLimitsAt = $nowUtc.AddSeconds(60)
                    if ($due) {
                        $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount -Automatic
                    }
                }
                $stillRefreshing = $null -ne $refreshProc
                if ($stillRefreshing -and $nowUtc -gt $script:RefreshDeadline) {
                    Stop-BackgroundProcess $refreshProc
                    $refreshProc = $null
                    $script:LimitsOutput = $null
                    $script:LimitsWarning = 'Проверка затянулась · показан кэш'
                    $script:NextLimitsAt = $nowUtc.AddSeconds(60)
                    $stillRefreshing = $false
                    Update-InPlace -AllSlots $slots -IsRefreshing:$false -Spinner '|' -Note $statusNote -InputBuf $inputBuf -Page $pageIdx
                } elseif ($stillRefreshing -and $refreshProc.HasExited -and $script:LimitsOutput.IsCompleted) {
                    Receive-BackgroundLimits $slots $refreshProc.ExitCode $script:LimitsOutput
                    Stop-BackgroundProcess $refreshProc
                    $refreshProc = $null
                    $script:LimitsOutput = $null
                    $stillRefreshing = $false
                    if ($statusNote -eq 'Проверка лимитов в фоне...') { $statusNote = '' }
                    if (-not $script:LimitsWarning) { $lastUpdated = (Get-Date).ToString('HH:mm:ss') }
                    if ($nowUtc -ge $script:NextLimitsAt) { $script:NextLimitsAt = $nowUtc.AddSeconds(60) }
                    Update-InPlace -AllSlots $slots -IsRefreshing:$false -Spinner '|' -Note $statusNote -InputBuf $inputBuf -Page $pageIdx
                } elseif ($stillRefreshing -and ($nowUtc - $lastSpinTick).TotalMilliseconds -ge 500) {
                    # Only animate one status line. Leave the existing meters and typed text alone.
                    $spinIdx = ($spinIdx + 1) % $spinnerFrames.Count
                    try {
                        [Console]::SetCursorPosition(0, $script:RowMeta)
                        Render-MetaLine $true $spinnerFrames[$spinIdx] (Get-SafeWidth) $pageIdx (Get-PageCount $slots.Count $pageSize)
                        Update-PromptInput $inputBuf
                    } catch { $script:LastWidth = -1 }
                    $lastSpinTick = $nowUtc
                }

                # Defer one request until the worker result has been applied.
                if ($pendingNext -and -not $stillRefreshing -and -not [Console]::KeyAvailable) {
                    $pendingNext = $false
                    $choice = 'N'
                    break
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
                    if ($pendingNext) {
                        $pendingNext = $false
                        $statusNote = 'Автоматический выбор отменён.'
                        Update-InPlace -AllSlots $slots -IsRefreshing:$stillRefreshing -Spinner $spinnerFrames[$spinIdx] -Note $statusNote -InputBuf $inputBuf -Page $pageIdx
                        if ($k.Key -eq [ConsoleKey]::Enter) { continue }
                    }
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
                    if ($targetSlot.Disabled) { $statusNote = "Профиль #$n отключён."; break }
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
                if ($null -ne $refreshProc -and $interactiveTty) {
                    $pendingNext = $true
                    $statusNote = 'Проверяю лимиты, затем открою следующий аккаунт. Любая клавиша — отмена.'
                } elseif ($null -ne $refreshProc -or $script:LimitsWarning -or ($interactiveTty -and $script:InitialCache)) {
                    $statusNote = 'Лимиты не подтверждены. R — проверить, номер — открыть вручную.'
                } else {
                    $nextSlot = Get-NextReadySlot -Slots $slots -After $lastReady
                    if ($nextSlot) {
                        $statusNote = Open-Slot -Slot $nextSlot.Slot -Mode $mode -AlreadyRunning:([bool]$nextSlot.Running) -SignedIn:([bool]$nextSlot.SignedIn)
                        $lastReady = $nextSlot.Slot
                        $pageIdx = [int][Math]::Floor(($nextSlot.Slot - 1) / $pageSize)
                        $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                    } else {
                        $statusNote = $noReadyNote
                    }
                }
            }
            '^E$' {
                $emptySlot = $slots | Where-Object { Test-EmptySlot $_ } | Select-Object -First 1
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
            '^L(\d*)$' {
                $specified = $Matches[1]
                $target = if ($specified) {
                    $slots | Where-Object { $_.Slot -eq [int]$specified } | Select-Object -First 1
                } else {
                    $slots | Where-Object { (Test-CanLinkLimits $_) -and $_.Limits.state -eq 'unlinked' } | Select-Object -First 1
                }
                if (!$target -and $specified) {
                    $statusNote = "Слот #$specified вне диапазона 1..$($script:SlotCount)."
                } elseif (!$target) {
                    $statusNote = 'Нет вошедших профилей без лимитов. R — обновить.'
                } elseif (!$target.SignedIn) {
                    $statusNote = "Сначала войдите в Freehand в профиле #$($target.Slot)."
                } elseif (!(Test-CanLinkLimits $target)) {
                    $statusNote = "Повторное подключение #$($target.Slot) недоступно. R — обновить."
                } else {
                    $n = $target.Slot
                    Stop-BackgroundProcess $refreshProc
                    $refreshProc = $null
                    Link-SlotLimits -Slot $n
                    $linkCode = $LASTEXITCODE
                    $slots = @(Get-SlotsState -Count $script:SlotCount -CacheOnly)
                    if (Has-LinkedLimits $slots) { $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount }
                    $pageIdx = [int][Math]::Floor(($n - 1) / $pageSize)
                    $statusNote = Get-LinkResultNote $linkCode
                    $needFullRedraw = $true
                }
            }
            '^G$' {
                $studio = Join-Path $PSScriptRoot 'freehand-studio.ps1'
                if (Test-Path -LiteralPath $studio) {
                    try {
                        $studioArgs = "-NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$studio`" -ConfigPath `"$script:CfgFile`""
                        Start-Process -FilePath "$PSHOME\powershell.exe" -ArgumentList $studioArgs -ErrorAction Stop
                        $statusNote = 'Открываю Freehand Studio…'
                    } catch { $statusNote = 'Не удалось открыть Studio. Проверьте установку.' }
                } else { $statusNote = 'Скрипт Studio не найден. Обновите FH Menu.' }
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
            '^T$' {
                $script:AutoLimits = -not $script:AutoLimits
                if ($script:AutoLimits) {
                    $script:NextLimitsAt = [datetime]::UtcNow
                    $statusNote = 'Автопроверка лимитов включена · раз в 60 секунд.'
                } else {
                    $statusNote = 'Автопроверка на паузе. R — проверить сейчас, T — продолжить.'
                }
            }
            '^R$' {
                $slots = Get-SlotsState -Count $script:SlotCount -CacheOnly
                $freeRam = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)
                if (Has-LinkedLimits $slots) {
                    if ($null -eq $refreshProc) {
                        $refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount
                    }
                    $statusNote = 'Проверка лимитов в фоне...'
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
