@echo off
"C:\Python315\python.exe" -I -B "%~dp0omega\__main__.py" %*
exit /b %errorlevel%
