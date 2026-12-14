$ErrorActionPreference = 'Stop'
$py = 'C:\Python315\python.exe'
& $py -I -B (Join-Path $PSScriptRoot 'omega\__main__.py') @args
exit $LASTEXITCODE
