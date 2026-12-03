@echo off
cd /d "%~dp0"
where npm >nul 2>nul
if errorlevel 1 (
  echo Node.js is not installed. Install it from https://nodejs.org/en/download, then double-click this file again.
) else (
  call npm run doctor
)
echo.
pause
