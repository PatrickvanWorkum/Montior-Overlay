# Restart the packaged app: Monitor Overlay.
$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot

$appName = "Monitor Overlay"
$exe = Join-Path $PSScriptRoot "$appName\$appName.exe"

Get-CimInstance Win32_Process |
    Where-Object {
        $_.Name -eq "MonitorOverlay.exe" -or
        ($_.CommandLine -and (
            $_.CommandLine -match "monitor_overlay" -or
            $_.CommandLine -match "launch\.py" -or
            $_.CommandLine -match "Monitor Overlay\\Monitor Overlay\.exe" -or
            $_.CommandLine -match "Monitor Overlay \(THIS ONE\)"
        ))
    } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Start-Sleep -Milliseconds 500

if (-not (Test-Path $exe)) { throw "Missing $exe. Run build_exe.ps1 first." }
Start-Process -FilePath $exe
