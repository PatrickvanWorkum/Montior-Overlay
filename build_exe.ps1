# Builds the one runnable copy:
#   Monitor Overlay\Monitor Overlay.exe
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$appName = "Monitor Overlay"
$outDir = Join-Path $PSScriptRoot $appName
$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Run setup.ps1 first." }

& $python -m pip install --upgrade pyinstaller | Out-Null
if (-not (Test-Path "assets\icon.ico")) { & $python tools\make_icon.py }

$excluded = @(
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQuick3D",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtWebSockets", "PySide6.QtWebChannel",
    "PySide6.QtSerialPort", "PySide6.QtPositioning", "PySide6.QtOpenGLWidgets",
    "PySide6.QtSpatialAudio", "tkinter", "unittest"
)

$arguments = @(
    "--noconfirm", "--clean", "--windowed",
    "--name", $appName,
    "--distpath", ".",
    "--workpath", "build",
    "--icon", (Join-Path $PSScriptRoot "assets\icon.ico"),
    "--add-data", ((Join-Path $PSScriptRoot "assets\icon.ico") + ";assets"),
    "--paths", ".",
    "--version-file", "build_version.txt"
)
foreach ($module in $excluded) { $arguments += @("--exclude-module", $module) }
$arguments += "monitor_overlay\__main__.py"

& $python -c @"
text = '''VSVersionInfo(
  ffi=FixedFileInfo(filevers=(0, 1, 0, 0), prodvers=(0, 1, 0, 0), mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
          StringStruct('CompanyName', 'Monitor Overlay'),
          StringStruct('FileDescription', 'Monitor Overlay'),
          StringStruct('FileVersion', '0.1.0'),
          StringStruct('InternalName', 'MonitorOverlay'),
          StringStruct('OriginalFilename', 'Monitor Overlay.exe'),
          StringStruct('ProductName', 'Monitor Overlay'),
          StringStruct('ProductVersion', '0.1.0')])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)'''
open('build_version.txt', 'w', encoding='utf-8').write(text)
"@

$ErrorActionPreference = "Continue"
& $python -m PyInstaller @arguments 2>&1 | ForEach-Object { "$_" }
$buildExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
Remove-Item build_version.txt -ErrorAction SilentlyContinue
if ($buildExit -ne 0) { throw "PyInstaller failed with exit code $buildExit." }

$toolsOut = Join-Path $outDir "tools"
New-Item -ItemType Directory -Force -Path $toolsOut | Out-Null
if (Test-Path "tools\PresentMon.exe") { Copy-Item "tools\PresentMon.exe" $toolsOut -Force }

if (Test-Path "build") { Remove-Item "build" -Recurse -Force }
if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }

$exe = Join-Path $outDir "$appName.exe"
$size = (Get-ChildItem $outDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ""
Write-Host ("Built {0} ({1:N0} MB)" -f $exe, $size) -ForegroundColor Green
