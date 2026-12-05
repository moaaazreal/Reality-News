@echo off
title Reality News - News Collector
cd /d "%~dp0"

echo ==========================================================
echo   REALITY NEWS - News Collection Pipeline
echo ==========================================================

echo.
echo [1/2] Live news collection (APIs + Groq AI: translate + summarize + B2 images)...
python backend\live\main.py

echo.
echo [2/2] Archive discovery (GDELT historical records)...
python backend\archive\main.py

echo.
echo ==========================================================
echo   Done! data/ folder + Firestore updated.
echo   Refresh the browser: http://localhost:8000
echo ==========================================================
pause
