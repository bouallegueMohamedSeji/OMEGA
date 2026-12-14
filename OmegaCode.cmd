@echo off
setlocal
title omega code
rem Works on the folder this window starts in. From a terminal: cd to your project, then run omega.
"C:\Python315\python.exe" -I -B "%~dp0omega\__main__.py" code %*
if errorlevel 1 pause
