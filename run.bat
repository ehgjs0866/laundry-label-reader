@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
set PY=python
if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
%PY% src\app.py %*
pause
