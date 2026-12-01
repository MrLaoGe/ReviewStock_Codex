@echo off
cd /d "%~dp0"
set "PYTHONHOME=%~dp0portable\python"
set "PYTHONNOUSERSITE=1"
"%~dp0portable\python\python.exe" "%~dp0ops\scripts\portable_launch.py"
pause
