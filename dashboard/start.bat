@echo off
REM Starts the Agent Team dashboard and opens it in your browser.
cd /d "%~dp0.."
python dashboard\server.py
pause
