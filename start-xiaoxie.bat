@echo off
setlocal EnableExtensions
chcp 65001 >nul

set "APP_DIR=%~dp0"
set "START_PS=%APP_DIR%ops\scripts\start-xiaoxie.ps1"

if not exist "%START_PS%" (
  echo Missing start script:
  echo %START_PS%
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%START_PS%" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo XiaoXie launcher exited with code %EXIT_CODE%.
  pause
)

exit /b %EXIT_CODE%
