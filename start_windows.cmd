@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto fail
)
if not exist ".venv\mmwavelab-1.2.ready" (
  ".venv\Scripts\python.exe" -m pip install --index-url https://pypi.org/simple -r requirements.txt
  if errorlevel 1 goto fail
  echo ready> ".venv\mmwavelab-1.2.ready"
)
".venv\Scripts\python.exe" studio.py --demo
if errorlevel 1 goto fail
exit /b 0
:fail
echo Check Python 3.11 and the installation log above.
pause
exit /b 1
