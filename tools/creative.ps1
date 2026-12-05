$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/env.ps1"
$python = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv/Scripts/python.exe'
if (-not (Test-Path $python)) { throw 'Run tools/setup.ps1 first.' }
& $python "$PSScriptRoot/creative.py" @args
exit $LASTEXITCODE
