@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
if exist "%USERPROFILE%\anaconda3\python.exe" (
  "%USERPROFILE%\anaconda3\python.exe" src\test_photos.py
) else (
  python src\test_photos.py
)
pause
