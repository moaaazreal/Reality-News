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

REM NOTE: this server ONLY serves the site — news collection never runs here.
REM Collection happens automatically on GitHub Actions (every 2 hours),
REM or manually via collect-news.bat / the Owner Console.

REM Open browser then start server
echo.
echo [i] Starting server: http://localhost:8000
start "" http://localhost:8000
python serve.py 8000

pause
