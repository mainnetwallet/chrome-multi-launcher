<#
  Stops a running copy of Chrome Multi Launcher that lives in the install folder,
  so Setup can replace ChromeMultiLauncher.exe without Windows' "applications are
  using files that need to be updated" page.

  Called by installer.iss (PrepareToInstall). Only copies started from -InstallDir
  are touched: a portable copy running from somewhere else is left alone, and so
  are the Chrome windows the launcher opened (no process tree is killed).

  A normal close comes first so the app can save its settings; a copy that does not
  close (hung, or with no window) is then stopped.

  Exit code: 0 = nothing was running, 10 = closed normally, 11 = had to be forced,
             12 = still running or still locked afterwards.
#>
param([Parameter(Mandatory = $true)][string]$InstallDir)

$ErrorActionPreference = 'SilentlyContinue'
$dir = $InstallDir.TrimEnd('\') + '\'
$exe = Join-Path $dir 'ChromeMultiLauncher.exe'

function Get-Copies {
    # PyInstaller one-file apps run as two processes with the same image path.
    @(Get-CimInstance Win32_Process -Filter "Name='ChromeMultiLauncher.exe'" |
        Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($dir, [StringComparison]::OrdinalIgnoreCase) } |
        ForEach-Object { Get-Process -Id $_.ProcessId })
}

function Test-Locked {
    if (-not (Test-Path -LiteralPath $exe)) { return $false }
    try { $f = [IO.File]::Open($exe, 'Open', 'ReadWrite', 'None'); $f.Close(); return $false } catch { return $true }
}

$copies = Get-Copies
if ($copies.Count -eq 0) {
    if (-not (Test-Locked)) { exit 0 }
    # Nothing we can name holds the file; give it a moment, then let Setup report it.
    for ($i = 0; $i -lt 10 -and (Test-Locked); $i++) { Start-Sleep -Milliseconds 500 }
    if (Test-Locked) { exit 12 } else { exit 0 }
}

foreach ($p in $copies) { [void]$p.CloseMainWindow() }
[void](Wait-Process -Id ($copies | ForEach-Object Id) -Timeout 8)

$left = Get-Copies
$code = 10
if ($left.Count -gt 0) {
    $code = 11
    $left | Stop-Process -Force
    [void](Wait-Process -Id ($left | ForEach-Object Id) -Timeout 8)
}

# The file can stay locked for a moment after the process is gone.
for ($i = 0; $i -lt 20 -and (Test-Locked); $i++) { Start-Sleep -Milliseconds 250 }
if ((Get-Copies).Count -gt 0 -or (Test-Locked)) { exit 12 }
exit $code
