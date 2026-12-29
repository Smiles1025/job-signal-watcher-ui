@echo off
cd /d "%~dp0"
python app.py
if errorlevel 1 (
  echo.
  echo The app could not start. Make sure Python 3.10 or later is installed.
  pause
)
