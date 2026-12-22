@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
set PY=python
if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
%PY% -c "import gradio" 2>nul || %PY% -m pip install gradio
%PY% src\gradio_app.py %*
pause
