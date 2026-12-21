@echo off
cd /d "%~dp0"
if exist "%USERPROFILE%\anaconda3\python.exe" (
  "%USERPROFILE%\anaconda3\python.exe" src\phone.py %*
) else (
  python src\phone.py %*
)
pause
