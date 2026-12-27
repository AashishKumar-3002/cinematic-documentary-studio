$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$ToolCache = Join-Path $Root '.cache/forma'
$Sculta = Join-Path $ToolCache 'sculta/sculta.exe'
$BoneDry = Join-Path $ToolCache 'bonedry/target/x86_64-pc-windows-msvc/release/bonedry.exe'
$Output = Join-Path $Root '.cache/empty-seat/forma'

New-Item -ItemType Directory -Force $Output | Out-Null
Push-Location $Output
try {
    & $Sculta eval --strict --scene --out coach.glb (Join-Path $PSScriptRoot 'coach.sculta')
    if ($LASTEXITCODE -ne 0) { throw 'Coach modeling failed' }
    & $Sculta eval --strict --scene --out passenger.glb (Join-Path $PSScriptRoot 'passenger.sculta')
    if ($LASTEXITCODE -ne 0) { throw 'Passenger modeling failed' }
    Get-Content -Raw (Join-Path $PSScriptRoot 'glance.bd') | & $BoneDry eval --strict --out glance.glb --out glance.png -
    if ($LASTEXITCODE -ne 0) { throw 'Passenger rigging failed' }
} finally {
    Pop-Location
}
Push-Location $Root
try {
    wsl.exe -d Ubuntu -- python3 projects/empty-seat/forma/render.py
    if ($LASTEXITCODE -ne 0) { throw 'Proof render failed' }
} finally {
    Pop-Location
}
