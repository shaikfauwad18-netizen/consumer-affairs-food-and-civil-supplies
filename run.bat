@echo off
title Missed Ration AEGIS X
cd /d "%~dp0"
echo Starting Missed Ration AEGIS X on http://127.0.0.1:8000 ...
echo (Synthetic hackathon prototype - Ctrl+C to stop)
".venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8000
pause
