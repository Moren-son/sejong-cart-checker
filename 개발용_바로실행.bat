@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe ( echo 먼저 빌드.bat 을 한 번 실행하세요. & pause & exit /b 1 )
start "" .venv\Scripts\pythonw.exe app.py
