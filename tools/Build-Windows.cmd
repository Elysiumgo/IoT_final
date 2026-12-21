@echo off
setlocal
py -3.12 "%~dp0prepare.py" %*
set "result=%errorlevel%"
if not "%result%"=="0" echo FAILED - Check the messages above.
pause
exit /b %result%
