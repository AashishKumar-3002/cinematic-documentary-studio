# Install the pinned Forma toolchain in the studio workspace.
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$ToolCache = Join-Path $Root '.cache/forma'

function Install-Engine($Name, $Version, $Hash, $Executable) {
    if (Test-Path -LiteralPath (Join-Path $ToolCache $Executable)) { return }
    $Asset = "$Name-windows-x86_64.zip"
    $Url = "https://github.com/wrong-nebula/$Name/releases/download/$Version/$Asset"
    $Archive = Join-Path $ToolCache $Asset
    if (-not (Test-Path -LiteralPath $Archive)) {
        curl.exe -fsSL --retry 2 $Url -o "$Archive.part"
        if ($LASTEXITCODE -ne 0) { throw "$Name download failed" }
        Move-Item -LiteralPath "$Archive.part" -Destination $Archive
    }
    if ((Get-FileHash -LiteralPath $Archive).Hash -ne $Hash) {
        throw "$Name archive hash mismatch"
    }
    Expand-Archive -LiteralPath $Archive -DestinationPath (Join-Path $ToolCache $Name) -Force
    if (-not (Test-Path -LiteralPath (Join-Path $ToolCache $Executable))) {
        throw "$Name executable is missing from the release archive"
    }
}

New-Item -ItemType Directory -Force $ToolCache | Out-Null
Install-Engine sculta v0.5.1 '34cb428eb7bfc8f0e9391e2efd12511395beeaa3183711d9cf2ead05947faf47' 'sculta/sculta.exe'
Install-Engine bonedry v0.2.0 '9ee38c8f24e299eee587eb1216c343605aba3449070bf382c037c7a9c8681a30' 'bonedry/target/x86_64-pc-windows-msvc/release/bonedry.exe'
& (Join-Path $ToolCache 'sculta/sculta.exe') --version
if ($LASTEXITCODE -ne 0) { throw 'Sculta did not start' }
& (Join-Path $ToolCache 'bonedry/target/x86_64-pc-windows-msvc/release/bonedry.exe') --version
if ($LASTEXITCODE -ne 0) { throw 'BoneDry did not start' }
Push-Location $Root
try {
    wsl.exe -d Ubuntu -- bash -l tools/forma/build-jolteon.sh
    if ($LASTEXITCODE -ne 0) { throw 'Jolteon build failed in WSL Ubuntu' }
} finally {
    Pop-Location
}
