@echo off
setlocal
rem Keep this console open while you use Omega in the browser window.
"C:\Python315\python.exe" -I -B "%~dp0omega\__main__.py" web
