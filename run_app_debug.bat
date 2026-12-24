@echo off
rem Opens the Chaantra app with a console window, so errors are visible.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python chaantra_app.py
pause
