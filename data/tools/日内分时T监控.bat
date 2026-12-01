@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0.."
set "PYTHON_EXE=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"
"%PYTHON_EXE%" -B tools\intraday_t\monitor.py --watch --interval 1 %*
echo.
pause
