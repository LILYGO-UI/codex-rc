@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-bridge.ps1" %*
exit /b %ERRORLEVEL%
