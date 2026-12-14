@echo off
setlocal
title Omega - Vessel
"C:\Python315\python.exe" -I -B "%~dp0omega\__main__.py" shell
if errorlevel 1 pause
