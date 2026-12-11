<#
.SYNOPSIS
Zip the portable kit for a release, with its SHA-256 (see RELEASING.md).

Produces, next to the kit:
    dist\NMSSavecraft-<version>-windows.zip          the kit folder, whole (NMSSavecraft\...)
    dist\NMSSavecraft-<version>-windows.zip.sha256   "<sha256>  <zip name>"

The folder is shipped whole, as NMS Save Vault ships its own: running
NMSSavecraft\NMSSavecraft.exe straight from the extracted zip works. The version is
pyproject.toml's. A kit built from uncommitted source (BUILD-INFO.txt says so), one without
its game data (BUILD-INFO.txt does not say "bundled") or one whose version is still 0.0.0 is
refused: a release is made from a commit, with the game data, and a number.

Run after build_portable.ps1, from the repo:
    pwsh -ExecutionPolicy Bypass -File packaging\make_release_zip.ps1
#>
param(
    [string]$Kit = "",
    [string]$OutDir = "",
    [string]$Version = ""               # instead of pyproject.toml's (a release candidate)
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $Kit) { $Kit = Join-Path $root "dist\NMSSavecraft" }
if (-not $OutDir) { $OutDir = Join-Path $root "dist" }

if (-not (Test-Path -LiteralPath (Join-Path $Kit "NMSSavecraft.exe"))) {
    throw "No kit at ${Kit}: run packaging\build_portable.ps1 first."
}
$info = Get-Content -LiteralPath (Join-Path $Kit "BUILD-INFO.txt") -Raw
if ($info -match "uncommitted changes") {
    throw "The kit was built from uncommitted source; commit, then build it again."
}
if ($info -notmatch '(?m)^Game data: .*, bundled\s*$') {
    throw "The kit carries no game data (BUILD-INFO.txt does not say it is bundled): build it again with -GameData."
}
$version = $Version
if (-not $version) {
    $line = Select-String -LiteralPath (Join-Path $root "pyproject.toml") -Pattern '^version\s*=\s*"([^"]+)"'
    if (-not $line) { throw "pyproject.toml names no version." }
    $version = $line.Matches[0].Groups[1].Value
}
if ($version -eq "0.0.0") { throw "The version is still 0.0.0: set the release's number first." }

$name = "NMSSavecraft-$version-windows.zip"
$zip = Join-Path $OutDir $name
Write-Host "==> Compressing $Kit -> $zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -Force -LiteralPath $zip }
# compiled Python is left out: a kit run before it is zipped wrote it, with this computer's
# paths in it (kit review, 2026-12-02); the kit compiles what it needs when it runs
Get-ChildItem -LiteralPath $Kit -Recurse -Directory -Filter "__pycache__" |
    Remove-Item -Recurse -Force
Compress-Archive -LiteralPath $Kit -DestinationPath $zip -CompressionLevel Optimal

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash.ToLowerInvariant()
[System.IO.File]::WriteAllText("$zip.sha256", "$hash  $name`n", [System.Text.UTF8Encoding]::new($false))
$mb = "{0:N1}" -f ((Get-Item -LiteralPath $zip).Length / 1MB)
Write-Host "==> Done: $zip ($mb MB), sha256 $hash" -ForegroundColor Green
