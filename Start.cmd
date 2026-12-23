@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONNOUSERSITE=1"
if exist ".venv\Scripts\python.exe" goto ready
python -m venv .venv || goto failed
:ready
".venv\Scripts\python.exe" bootstrap.py || goto failed
".venv\Scripts\python.exe" orbit.py || goto failed
exit /b 0
:failed
echo Orbit could not start. Check the message above and the troubleshooting section in README.md.
pause
exit /b 1
