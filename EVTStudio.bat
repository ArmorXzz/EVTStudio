@echo off
rem EVTStudio launcher (Windows). Assets are NOT bundled; import them inside the app.
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 evt_studio.py %*
  goto :eof
)
where python >nul 2>nul
if not errorlevel 1 (
  python evt_studio.py %*
  goto :eof
)
if exist "C:\Program Files\Python313\python.exe" (
  "C:\Program Files\Python313\python.exe" evt_studio.py %*
  goto :eof
)
echo Python 3 not found. Install Python 3.10+ first.
pause
