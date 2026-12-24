@echo off
rem Same interface in your normal browser (no app window). The scheduler is NOT started here.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
start "" http://127.0.0.1:8765
python server.py %*
