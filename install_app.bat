@echo off
setlocal
cd /d "%~dp0"
echo === Chaantra desktop app ===
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b
)
call .venv\Scripts\activate.bat
echo Installing the app window and interface parts...
python -m pip install -r requirements.txt || (echo Install failed - see the error above. & pause & exit /b)

echo Removing the old "Cliprush" icons...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$pins = Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar';" ^
  "foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'), $pins)) {" ^
  "  $old = Join-Path $dir 'Cliprush.lnk'; if (Test-Path $old) { Remove-Item $old -Force; Write-Host ('  removed ' + $old) } }"

echo Creating the Chaantra icon on your Desktop and in the Start menu...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = New-Object -ComObject WScript.Shell; $root = '%~dp0'.TrimEnd('\');" ^
  "foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {" ^
  "  $l = $s.CreateShortcut((Join-Path $dir 'Chaantra.lnk'));" ^
  "  $l.TargetPath = Join-Path $root '.venv\Scripts\pythonw.exe';" ^
  "  $l.Arguments = '\"' + (Join-Path $root 'chaantra_app.py') + '\"';" ^
  "  $l.WorkingDirectory = $root;" ^
  "  $l.IconLocation = (Join-Path $root 'assets\chaantra.ico') + ',0';" ^
  "  $l.Description = 'Chaantra';" ^
  "  $l.Save() }"
if errorlevel 1 (echo Could not create the shortcut. & pause & exit /b)
echo.
echo Done. Double-click "Chaantra" on your Desktop.
echo To pin it to the taskbar: Start menu, find Chaantra, right-click, Pin to taskbar.
echo If an old Cliprush button is still pinned on the taskbar, right-click it and choose Unpin.
echo If you used run_scheduler.bat before, close that window - the app runs the scheduler now.
pause
