@echo off
title RE Lead Bot
cd /d "%~dp0"

echo Starting Real Estate Lead Bot...
echo Builder: %BUILDER_NAME%
echo City: %BUILDER_CITY%
echo.

start "RE Bot Server" cmd /c "uvicorn main:app --reload --host 0.0.0.0 --port 8000"

timeout /t 3 /nobreak >nul
start "Ngrok Tunnel" cmd /c ".\ngrok.exe http 8000"

echo.
echo Bot starting on http://localhost:8001
echo Dashboard: http://localhost:8001/dashboard?key=changeme
echo Ngrok URL will appear in the other window.
echo.
pause
