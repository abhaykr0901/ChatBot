@echo off
cd /d "%~dp0"
echo Starting API server at http://127.0.0.1:8765
echo Keep this window open. Press Ctrl+C to stop.
python main.py
if errorlevel 1 pause
