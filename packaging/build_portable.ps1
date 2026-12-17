<#
Assemble the portable Windows app for NMS Savecraft.

Output: dist\NMSSavecraft\ -- a self-contained folder that runs on a machine with no Python
installed, made the way NMS Save Vault's is (its packaging\build_portable.ps1). The launchers
are verbatim renamed copies of the Authenticode-signed pythonw.exe / python.exe published by
the Python Software Foundation; the app is dispatched from _runtime\sitecustomize.py.

    NMSSavecraft.exe          the window (no console)
    NMSSavecraft-console.exe  the same window, with a console that shows its log
    install.bat               optional: installs a copy, with shortcuts (uninstall.bat undoes it)

The NMS Save Vault core comes from the core wheel that Vault's packaging\build_core.py makes
(reproducible: the same commit gives the same bytes). By default it is built from the Vault
checkout beside this one (..\NMSVault); -CoreWheel takes a published one instead, and only
one named with its SHA-256 in packaging\core-wheels.sha256. Its SHA-256 goes into
BUILD-INFO.txt.

Everything downloaded is cached under build\runtime-cache (NMS Save Vault's cache is used when
it holds the files already) and must match its SHA-256 pinned below, or the build stops:
    python-<ver>-embed-amd64.zip   python.org: the interpreter, its DLLs and the stdlib
    amd64/tcltk.msi                python.org: Tkinter, which the embeddable package omits
    lz4-<ver>-cp312-...whl         PyPI: the LZ4 C library

The game data the app reads goes into the kit (_runtime\app\nms_savecraft\nmsdata, where the
app looks for it first after the user's own choice): the newest set's tables and the icons
they name, from an nmsdata export (-GameData, else the NMS_SAVECRAFT_GAMEDATA variable). See
packaging\bundle_gamedata.py. Without one, the kit is built without game data and says so.

Usage:
    pwsh -ExecutionPolicy Bypass -File packaging\build_portable.ps1 [-CoreWheel <whl>] [-GameData <nmsdata>]
#>
#Requires -Version 5
[CmdletBinding()]
param(
    [string] $PythonVersion = "3.12.10",
    [string] $OutDir,
    [string] $CoreWheel,
    [string] $GameData = $env:NMS_SAVECRAFT_GAMEDATA
)
$ErrorActionPreference = "Stop"

$pkgDir = $PSScriptRoot
$root   = Split-Path -Parent $pkgDir
if (-not $OutDir) { $OutDir = Join-Path $root "dist\NMSSavecraft" }
$cache  = Join-Path $root "build\runtime-cache"
$work   = Join-Path $root "build\portable-work"
$vault  = Join-Path (Split-Path -Parent $root) "NMSVault"

$parts = $PythonVersion.Split(".")
if ($parts.Count -lt 2) { throw "PythonVersion must look like 3.12.10, got '$PythonVersion'." }
$tag = "python$($parts[0])$($parts[1])"

$skipModules = @(
    "_ctypes_test.pyd", "_msi.pyd", "winsound.pyd",
    "_testbuffer.pyd", "_testcapi.pyd", "_testclinic.pyd", "_testconsole.pyd",
    "_testimportmultiple.pyd", "_testinternalcapi.pyd", "_testmultiphase.pyd",
    "_testsinglephase.pyd"
)

function Assert-PsfSigned {
    param([string] $Path)
    $sig = Get-AuthenticodeSignature -LiteralPath $Path
    $name = Split-Path $Path -Leaf
    if ($sig.Status -ne "Valid") {
        throw "$name is not validly signed (status: $($sig.Status)). Refusing to package it."
    }
    if ($sig.SignerCertificate.Subject -notmatch "Python Software Foundation") {
        throw "$name is signed by an unexpected publisher: $($sig.SignerCertificate.Subject)"
    }
}

# The runtime's files, by Python version. The embeddable zip's SHA-256 is the one python.org
# publishes in its .sigstore bundle (its release page gives the MD5); python.org publishes no
# digest for tcltk.msi, so its pin is that of a download from python.org, an MSI signed by the
# Python Software Foundation. A new PythonVersion needs its own pins here.
$runtimePins = @{
    "3.12.10" = @{
        embed = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
        tcltk = "55c96ffad69b1c834aa52e11b9ce41637a178ba6ad6607e83956044834276e2a"
    }
}

function Get-Sha256 {
    param([string] $Path)
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLower()
}

# A cached download that is not the pinned file is deleted, so the next build fetches it again.
function Assert-Pinned {
    param([string] $Path, [string] $Expected)
    $got = Get-Sha256 $Path
    $name = Split-Path $Path -Leaf
    if ($got -ne $Expected) {
        Remove-Item -LiteralPath $Path -Force
        throw "$name has sha256 $got, not the pinned ${Expected}; not used."
    }
    Write-Host "    $name  sha256 $got"
    return $got
}

# The core wheel must be one named in packaging\core-wheels.sha256 ("<sha256>  <file name>"),
# with that SHA-256. Checked before anything is fetched or built.
if ($CoreWheel) {
    if (-not (Test-Path -LiteralPath $CoreWheel -PathType Leaf)) { throw "-CoreWheel $CoreWheel is not a file." }
    $pinFile = Join-Path $pkgDir "core-wheels.sha256"
    $coreName = Split-Path $CoreWheel -Leaf
    $pinned = $null
    foreach ($line in Get-Content -LiteralPath $pinFile) {
        $fields = $line.Trim() -split "\s+"
        if ($fields.Count -eq 2 -and -not $fields[0].StartsWith("#") -and $fields[1] -eq $coreName) {
            $pinned = $fields[0].ToLower()
        }
    }
    if (-not $pinned) {
        throw "$coreName is not a pinned core wheel; add its SHA-256 to packaging\core-wheels.sha256 (see RELEASING.md)."
    }
    $got = Get-Sha256 $CoreWheel
    if ($got -ne $pinned) {
        throw "$coreName has sha256 $got, not the pinned ${pinned}; refusing to build with it."
    }
    Write-Host "==> Core wheel $coreName matches its pin"
}

function Get-Cached {
    param([string] $Url, [string] $FileName)
    $path = Join-Path $cache $FileName
    $shared = Join-Path $vault "build\runtime-cache\$FileName"
    if (Test-Path $path) {
        Write-Host "    cached: $FileName"
    } elseif (Test-Path $shared) {
        Write-Host "    from NMS Save Vault's cache: $FileName"
        Copy-Item $shared $path
    } else {
        Write-Host "    downloading: $Url"
        Invoke-WebRequest -Uri $Url -OutFile $path -UseBasicParsing
    }
    return $path
}

# --- fetch -------------------------------------------------------------------
Write-Host "==> Runtime (Python $PythonVersion)"
$pins = $runtimePins[$PythonVersion]
if (-not $pins) { throw "No SHA-256 pins for Python $PythonVersion; add them to `$runtimePins first." }
New-Item -ItemType Directory -Force $cache | Out-Null
$base    = "https://www.python.org/ftp/python/$PythonVersion"
$embZip  = Get-Cached "$base/python-$PythonVersion-embed-amd64.zip" "python-$PythonVersion-embed-amd64.zip"
Assert-Pinned $embZip $pins.embed | Out-Null
$tkMsi   = Get-Cached "$base/amd64/tcltk.msi" "tcltk-$PythonVersion.msi"
Assert-Pinned $tkMsi $pins.tcltk | Out-Null

Write-Host "==> NMS Save Vault core"
if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Force $work | Out-Null
if (-not $CoreWheel) {
    $coreOut = Join-Path $work "core"
    Push-Location $vault
    try {
        & uv run python packaging\build_core.py $coreOut
        if ($LASTEXITCODE -ne 0) { throw "build_core.py failed (exit $LASTEXITCODE)." }
    } finally { Pop-Location }
    $CoreWheel = (Get-ChildItem (Join-Path $coreOut "*.whl") | Select-Object -First 1).FullName
}
if (-not $CoreWheel -or -not (Test-Path $CoreWheel)) { throw "No core wheel found." }
$coreSha = Get-Sha256 $CoreWheel
Write-Host "    $(Split-Path $CoreWheel -Leaf)  sha256 $coreSha"

# The LZ4 C library (2026-11-23): python-lz4 4.4.5 (BSD-3) and the LZ4
# library it is built with (BSD-2), for the Python this kit ships. It goes inside the kit, so
# nothing is downloaded by the user; only this exact file, pinned by its SHA-256, is ever put
# in. The core uses it when it is there; its pure-Python code stays the fallback.
$lz4Name = "lz4-4.4.5-cp312-cp312-win_amd64.whl"
$lz4Url  = "https://files.pythonhosted.org/packages/a5/0b/a54cd7406995ab097fceb907c7eb13a6ddd49e0b231e448f1a81a50af65c/$lz4Name"
$lz4Sha  = "713a777de88a73425cf08eb11f742cd2c98628e79a8673d6a52e3c5f0c116f33"
if ($tag -ne "python312") { throw "The pinned $lz4Name is for Python 3.12, not $PythonVersion." }
Write-Host "==> The LZ4 C library"
$lz4Whl = Get-Cached $lz4Url $lz4Name
$lz4Got = Assert-Pinned $lz4Whl $lz4Sha

# --- unpack ------------------------------------------------------------------
Write-Host "==> Unpacking"
$emb = Join-Path $work "embed"
$tk  = Join-Path $work "tcltk"
$whl = Join-Path $work "wheel"
New-Item -ItemType Directory -Force $emb, $tk, $whl | Out-Null
Expand-Archive -Path $embZip -DestinationPath $emb -Force
$zipCopy = Join-Path $work "core.zip"
Copy-Item $CoreWheel $zipCopy
Expand-Archive -Path $zipCopy -DestinationPath $whl -Force
$lz4Dir = Join-Path $work "lz4"
$lz4Zip = Join-Path $work "lz4.zip"
Copy-Item $lz4Whl $lz4Zip
Expand-Archive -Path $lz4Zip -DestinationPath $lz4Dir -Force

$msi = Start-Process msiexec -ArgumentList "/a", "`"$tkMsi`"", "/qn", "TARGETDIR=`"$tk`"" -Wait -PassThru -NoNewWindow
if ($msi.ExitCode -ne 0) { throw "msiexec failed to extract tcltk.msi (exit $($msi.ExitCode))." }

foreach ($f in @("python.exe", "pythonw.exe", "$tag.dll", "python3.dll")) { Assert-PsfSigned (Join-Path $emb $f) }
foreach ($f in @("_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "zlib1.dll")) { Assert-PsfSigned (Join-Path $tk "DLLs\$f") }

# --- assemble ----------------------------------------------------------------
Write-Host "==> Assembling $OutDir"
if (Test-Path $OutDir) { Remove-Item -Recurse -Force $OutDir }
$runtime = Join-Path $OutDir "_runtime"
$app = Join-Path $runtime "app"
New-Item -ItemType Directory -Force `
    $OutDir, $runtime, (Join-Path $runtime "DLLs"), (Join-Path $runtime "Lib"), (Join-Path $runtime "tcl"), $app | Out-Null

Copy-Item (Join-Path $emb "pythonw.exe") (Join-Path $OutDir "NMSSavecraft.exe")
Copy-Item (Join-Path $emb "python.exe")  (Join-Path $OutDir "NMSSavecraft-console.exe")
foreach ($f in @("$tag.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll")) {
    Copy-Item (Join-Path $emb $f) (Join-Path $OutDir $f)
}
Copy-Item (Join-Path $emb "LICENSE.txt") (Join-Path $OutDir "PYTHON_LICENSE.txt")
Copy-Item (Join-Path $root "LICENSE") (Join-Path $OutDir "LICENSE.txt")
Copy-Item (Join-Path $root "docs\using.md") (Join-Path $OutDir "HOW-TO-USE.md")
Copy-Item (Join-Path $root "CHANGELOG.md") (Join-Path $OutDir "CHANGELOG.md")
Copy-Item (Join-Path $root "NMSSavecraft.ico") (Join-Path $OutDir "NMSSavecraft.ico")
Copy-Item (Join-Path $pkgDir "README-windows.txt") (Join-Path $OutDir "README.txt")
# optional: copy the folder to %LOCALAPPDATA%\Programs\NMSSavecraft with shortcuts, and undo it
foreach ($f in @("install.bat", "uninstall.bat")) { Copy-Item (Join-Path $pkgDir $f) (Join-Path $OutDir $f) }

Copy-Item (Join-Path $emb "$tag.zip") $runtime
Get-ChildItem (Join-Path $emb "*") -Include *.pyd |
    Where-Object { $skipModules -notcontains $_.Name } |
    Copy-Item -Destination (Join-Path $runtime "DLLs")
foreach ($f in @("libcrypto-3.dll", "libssl-3.dll", "libffi-8.dll", "sqlite3.dll")) {
    Copy-Item (Join-Path $emb $f) (Join-Path $runtime "DLLs\$f")
}
foreach ($f in @("_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "zlib1.dll")) {
    Copy-Item (Join-Path $tk "DLLs\$f") (Join-Path $runtime "DLLs\$f")
}
Copy-Item (Join-Path $tk "Lib\tkinter") (Join-Path $runtime "Lib") -Recurse
foreach ($d in @("tcl8", "tcl8.6", "tk8.6")) {
    Copy-Item (Join-Path $tk "tcl\$d") (Join-Path $runtime "tcl") -Recurse
}
Remove-Item -Recurse -Force (Join-Path $runtime "tcl\tk8.6\demos") -ErrorAction SilentlyContinue

# The app and the core: pure Python, standard library only.
Copy-Item (Join-Path $root "src\nms_savecraft") $app -Recurse
Copy-Item (Join-Path $whl "nms_save_vault") $app -Recurse
# ... and the LZ4 C library, with both licenses beside the kit's own
Copy-Item (Join-Path $lz4Dir "lz4") $app -Recurse
Copy-Item (Join-Path $lz4Dir "lz4-4.4.5.dist-info\licenses\LICENSE") (Join-Path $OutDir "LZ4_PYTHON_LICENSE.txt")
Copy-Item (Join-Path $pkgDir "licenses\LZ4-library-LICENSE.txt") (Join-Path $OutDir "LZ4_LIBRARY_LICENSE.txt")
Get-ChildItem $app -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Copy-Item (Join-Path $pkgDir "sitecustomize.py") (Join-Path $runtime "sitecustomize.py")

@(
    "_runtime\$tag.zip"
    "_runtime\DLLs"
    "_runtime\Lib"
    "_runtime"
    "_runtime\app"
    "import site"
) | Set-Content -LiteralPath (Join-Path $OutDir "$tag._pth") -Encoding ASCII

# The game data the app reads, trimmed (packaging\bundle_gamedata.py), run by the kit's own
# interpreter with the app's dispatch switched off.
$dataNote = "Game data: not bundled (build with -GameData; names show as game ids)"
if ($GameData) {
    if (-not (Test-Path (Join-Path $GameData "sets"))) { throw "-GameData $GameData holds no sets\ folder." }
    Write-Host "==> Bundling the game data"
    $env:NMSSAVECRAFT_NO_BOOTSTRAP = "1"
    try {
        $bundled = & (Join-Path $OutDir "NMSSavecraft-console.exe") (Join-Path $pkgDir "bundle_gamedata.py") `
            $GameData (Join-Path $app "nms_savecraft\nmsdata")
        if ($LASTEXITCODE -ne 0) { throw "bundle_gamedata.py failed (exit $LASTEXITCODE)." }
    } finally {
        Remove-Item Env:NMSSAVECRAFT_NO_BOOTSTRAP -ErrorAction SilentlyContinue
    }
    Write-Host "    game data $bundled"
    $dataNote = "Game data: $bundled, bundled"
} else {
    Write-Host "==> No game data given (-GameData or NMS_SAVECRAFT_GAMEDATA): the kit has none" -ForegroundColor Yellow
}

$commit = (& git -C $root rev-parse --short HEAD).Trim()
$dirty = if (& git -C $root status --porcelain -- src) { " (with uncommitted changes)" } else { "" }
$versionLine = Select-String -LiteralPath (Join-Path $app "nms_savecraft\__init__.py") `
    -Pattern '^__version__\s*=\s*["'']([^"'']+)["'']' | Select-Object -First 1
if (-not $versionLine) { throw "nms_savecraft\__init__.py names no __version__." }
$appVersion = $versionLine.Matches[0].Groups[1].Value
@(
    "NMS Savecraft, built $(Get-Date -Format 'yyyy-MM-dd HH:mm') from commit $commit$dirty"
    "Version: $appVersion"
    "Python $PythonVersion (embeddable, signed by the Python Software Foundation)"
    "NMS Save Vault core: $(Split-Path $CoreWheel -Leaf)"
    "  sha256 $coreSha"
    "LZ4 C library: $lz4Name (python-lz4, BSD-3; LZ4, BSD-2)"
    "  sha256 $lz4Got"
    $dataNote
) | Set-Content -LiteralPath (Join-Path $OutDir "BUILD-INFO.txt") -Encoding UTF8

# --- verify ------------------------------------------------------------------
Write-Host "==> Verifying"
foreach ($f in @("NMSSavecraft.exe", "NMSSavecraft-console.exe")) {
    Assert-PsfSigned (Join-Path $OutDir $f)
    Write-Host "    $f  signed by the Python Software Foundation"
}
# -B: no .pyc is written; one carries the build folder's path (kit review, 2026-12-02)
$probe = & (Join-Path $OutDir "NMSSavecraft-console.exe") -B -c "import tkinter, nms_save_vault.core.api, nms_savecraft.gui.app; print('imports ok', tkinter.TkVersion)"
if ($LASTEXITCODE -ne 0) { throw "The packaged runtime cannot import the app." }
Write-Host "    $probe"

Remove-Item -Recurse -Force $work
$files = Get-ChildItem -Recurse -File $OutDir
Write-Host ("==> Built {0} ({1:N1} MB, {2} files)" -f $OutDir, (($files | Measure-Object Length -Sum).Sum / 1MB), $files.Count) -ForegroundColor Green
