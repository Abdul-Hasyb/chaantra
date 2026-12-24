@echo off
rem Checks that Chaantra works on this computer. It uploads nothing and changes nothing.
cd /d "%~dp0"
title Chaantra is checking itself
echo Chaantra is checking itself. This takes about two minutes, then this window closes by itself.
echo The result is written to check_this_pc.txt
call .venv\Scripts\activate.bat
python tests\check_this_pc.py > check_this_pc.txt 2>&1
