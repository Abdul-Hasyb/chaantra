@echo off
title Chaantra scheduler - keep this window open
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python -m clipforge scheduler
pause
