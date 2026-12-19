@echo off
rem Same as the Start menu shortcut, but keeps a console open so you can see errors.
cd /d "%~dp0"
py -3 launch.py
pause
