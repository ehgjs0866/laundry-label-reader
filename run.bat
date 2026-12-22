@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
set PY=python
if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
rem qrcode makes the phone QR on the PC page. The app still runs without it.
%PY% -c "import qrcode" 2>nul || %PY% -m pip install -q qrcode
%PY% src\app.py %*
pause
