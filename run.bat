@echo off
rem Starts the one packaged app.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0restart_overlay.ps1"
