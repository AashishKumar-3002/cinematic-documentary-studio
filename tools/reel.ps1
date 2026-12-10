$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/env.ps1"
& "$studioRoot/.venv/Scripts/python.exe" "$PSScriptRoot/reel.py" @args
exit $LASTEXITCODE
