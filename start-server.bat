@echo off
title Reality News - Local Preview Server
cd /d "%~dp0"

echo ==========================================================
echo   REALITY NEWS - Starting local preview...
echo ==========================================================

REM Check python
where python >nul 2>nul
if errorlevel 1 (
  echo [X] Python not found! Install it from https://python.org
  pause
  exit /b 1
)

REM Data check - if no news data exists yet, collect first
if not exist "data\news\latest.json" (
  echo.
  echo [i] No news data found - running first collection...
  echo     (takes 5-10 minutes: APIs + Groq AI processing)
  call collect-news.bat
)

REM Open browser then start server
echo.
echo [i] Starting server: http://localhost:8000
start "" http://localhost:8000
python serve.py 8000

pause
