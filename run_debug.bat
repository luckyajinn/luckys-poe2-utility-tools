@echo off
rem Same as run.bat, but keeps a console open so you can see errors.
cd /d "%~dp0"
py -3 -m luckys_tools
pause
