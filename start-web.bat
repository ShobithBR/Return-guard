@echo off
rem Starts the returnguard examiner web app. Keep this window open while you use it; close it to stop.
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (python -m returnguard serve) else (py -m returnguard serve)
pause
