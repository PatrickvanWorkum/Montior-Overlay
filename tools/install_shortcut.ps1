# One Start Menu shortcut. Removes the extra Desktop / taskbar / project copies.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

$root = (Get-Location).Path
$icon = Join-Path $root "assets\icon.ico"
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$entry = Join-Path $root "__main__.py"
$shortcutName = "Monitor Overlay.lnk"
$startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\$shortcutName"

$stale = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) $shortcutName),
    (Join-Path $root $shortcutName),
    (Join-Path $env:APPDATA "Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\$shortcutName")
)
foreach ($path in $stale) {
    if (Test-Path $path) { Remove-Item $path -Force }
}

$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($startMenu)
$link.TargetPath = $pythonw
$link.Arguments = "`"$entry`""
$link.WorkingDirectory = $root
$link.WindowStyle = 1
$link.Description = "Monitor Overlay"
if (Test-Path $icon) { $link.IconLocation = "$icon,0" }
$link.Save()

Write-Host "Start Menu shortcut: $startMenu"
Write-Host "Removed extra Desktop / taskbar / project copies."
