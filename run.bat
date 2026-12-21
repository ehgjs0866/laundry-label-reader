@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
if exist "%USERPROFILE%\anaconda3\python.exe" (
  "%USERPROFILE%\anaconda3\python.exe" src\app.py
) else (
  python src\app.py
)
pause
