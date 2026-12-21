# Only a copied manager and synthetic Local State in a temporary directory.
$ErrorActionPreference = 'Stop'
$dir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($dir)
try {
    $manager = Join-Path $dir 'freehand-manager.ps1'
    Copy-Item (Join-Path $PSScriptRoot '..\windows\freehand-manager.ps1') $manager
    function wsl.exe { if ($args[0] -ne '-l') { throw 'Unexpected WSL call' }; 'TestDistro' }
    . $manager -LibraryOnly -ConfigPath (Join-Path $dir 'test.json')
    $script:UserDataDir = Join-Path $dir 'browsers\chrome'
    $script:ChromeExe = 'C:\test\chrome.exe'
    [void][IO.Directory]::CreateDirectory($script:UserDataDir)
    $state = Join-Path $UserDataDir 'Local State'
    $gate = Join-Path $dir '.fh-memory-pending'
    function Test-ManagedBrowserOpen { return $script:running }
    $raw = '{"profile":{"info_cache":{"Freehand-1":{"name":"Test"}}},"other":[0,true,{},5.2,1234567890123456789]}'
    [IO.File]::WriteAllText($state,$raw)
    $script:running = $false
    Initialize-FhMemorySaver
    if ([IO.File]::ReadAllText($state) -cne $raw) { throw 'Changed without opt-in' }
    [IO.File]::WriteAllText($gate,'')
    $script:running = $true
    Initialize-FhMemorySaver
    if ([IO.File]::ReadAllText($state) -cne $raw -or !(Test-Path $gate)) { throw 'Modified while open' }
    $script:running = $false
    Initialize-FhMemorySaver
    $after = [IO.File]::ReadAllText($state)
    $mode = ($after | ConvertFrom-Json).performance_tuning.high_efficiency_mode
    if ($mode.state -ne 2 -or $mode.aggressiveness -ne 1 -or (Test-Path $gate) -or !$after.EndsWith($raw.Substring(1))) {
        throw 'Balanced defaults missing or unrelated preferences modified'
    }
    [IO.File]::WriteAllText($gate,'')
    $after = $after.Replace('"state":2','"state":0')
    [IO.File]::WriteAllText($state,$after)
    Initialize-FhMemorySaver
    if ([IO.File]::ReadAllText($state) -cne $after -or (Test-Path $gate)) { throw 'Existing preference changed' }
    [IO.File]::WriteAllText($gate,'')
    [IO.File]::WriteAllText($state,'{')
    Initialize-FhMemorySaver
    if ([IO.File]::ReadAllText($state) -cne '{' -or !(Test-Path $gate)) { throw 'Malformed state changed' }
    $script:UserDataDir = Join-Path $dir 'personal'
    [void][IO.Directory]::CreateDirectory($script:UserDataDir)
    $personal = Join-Path $UserDataDir 'Local State'
    [IO.File]::WriteAllText($personal,$raw)
    Initialize-FhMemorySaver
    if (!(Test-Path $gate) -or [IO.File]::ReadAllText($personal) -cne $raw) { throw 'Unrelated directory changed' }
    'PASS: opt-in only, deferred while open, balanced once, existing preferences and other browsers preserved.'
} finally {
    Remove-Item -LiteralPath $dir -Recurse -Force
}
