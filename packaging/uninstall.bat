@echo off
setlocal EnableExtensions
title NMS Savecraft - Uninstaller

rem ---------------------------------------------------------------------------
rem  NMS Savecraft uninstaller: undoes install.bat.
rem  Removes the program folder %LOCALAPPDATA%\Programs\NMSSavecraft and the
rem  Desktop / Start Menu shortcuts that point into it. It never touches the game's
rem  saves, the vault, or Savecraft's settings (%LOCALAPPDATA%\NMS Savecraft):
rem  none of them is in the program folder. A copy run from an extracted zip
rem  is not touched either. Per user: no administrator rights, no registry.
rem
rem  install.bat copies this script into the install folder, so it can delete the
rem  very folder it lives in; the (goto) trick below releases the file handle so
rem  that deleting it succeeds.
rem ---------------------------------------------------------------------------

set "INSTALL_DIR=%LOCALAPPDATA%\Programs\NMSSavecraft"
rem  Windows tools by their full paths: a bare name is looked for in this folder
rem  first, where a copied file of that name would run instead.
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "EXE=NMSSavecraft.exe"
set "CONSOLE=NMSSavecraft-console.exe"
set "LNK_NAME=NMS Savecraft.lnk"

echo(
echo  ============================================
echo    NMS Savecraft - Uninstaller
echo  ============================================
echo(

if not defined LOCALAPPDATA (
    echo  ERROR: Windows does not say where your local app data folder is
    echo  ^(LOCALAPPDATA is not set^), so there is nothing to uninstall.
    echo(
    pause
    exit /b 1
)
if not exist "%INSTALL_DIR%\" goto notinstalled

echo  This removes the program from:
echo      %INSTALL_DIR%
echo  and deletes its Desktop / Start Menu shortcuts.
echo(
echo  Your game saves, your vault and Savecraft's settings are NOT touched.
echo(

set "GO=N"
set /p "GO=  Uninstall NMS Savecraft now?  [y/N] "
if /i not "%GO:~0,1%"=="y" (
    echo(
    echo  Cancelled. Nothing was removed.
    echo(
    pause
    exit /b 0
)
echo(

rem --- refuse while the installed copy is running -----------------------------
call :running
if not errorlevel 1 goto busy
rem  Windows will not delete a running program: the launchers go first, as the
rem  last word on whether it is still open.
for %%F in ("%EXE%" "%CONSOLE%") do (
    if exist "%INSTALL_DIR%\%%~F" del /f /q "%INSTALL_DIR%\%%~F" >nul 2>&1
    if exist "%INSTALL_DIR%\%%~F" goto busy
)

rem --- remove the shortcuts that point into the install folder ----------------
rem  Windows is asked where the Desktop and Start Menu are, as install.bat does:
rem  OneDrive and folder redirection move them. A shortcut of the same name that
rem  starts another copy (one run from an extracted zip) is left alone.
call :rmlinks
if not errorlevel 1 echo   - Shortcuts removed.

echo   - Removing %INSTALL_DIR%
echo(

rem --- remove the install folder (with this script, when it is in there) -------
rem  Never from inside it: a window whose folder it is would keep it. The same
rem  folder under another spelling of its path is found by a file put here and
rem  looked for there, as install.bat does.
set "INSIDE="
if /i "%~dp0"=="%INSTALL_DIR%\" set "INSIDE=1"
set "HEREMARK=savecraft-here-%RANDOM%%RANDOM%.tmp"
(echo here)>"%~dp0%HEREMARK%" 2>nul
if exist "%INSTALL_DIR%\%HEREMARK%" set "INSIDE=1"
if exist "%~dp0%HEREMARK%" del /f /q "%~dp0%HEREMARK%" >nul 2>&1
if defined INSIDE (
    rem running from inside the folder we must delete: release our own handle first,
    rem so "done" is said before; what could not go is all this script can't see
    echo  Press a key: the folder is removed as this window closes.
    echo  ^(Your saves, your vault and Savecraft's settings are left untouched.^)
    echo(
    pause
    cd /d "%TEMP%"
    (goto) 2>nul & rmdir /s /q "%INSTALL_DIR%"
)
cd /d "%TEMP%"
rmdir /s /q "%INSTALL_DIR%" >nul 2>&1
if exist "%INSTALL_DIR%" (
    echo  Not all of it could be removed: some files are still in %INSTALL_DIR%
    echo  ^(a program may have one of them open^). Close it and delete that folder.
) else (
    echo  Done. NMS Savecraft has been uninstalled.
)
echo  ^(Your saves, your vault and Savecraft's settings were left untouched.^)
echo(
pause
exit /b 0

:notinstalled
echo  NMS Savecraft is not installed ^(there is no %INSTALL_DIR%^).
echo  Nothing was removed. A copy you run from its own folder is removed by
echo  deleting that folder.
echo(
pause
exit /b 0

:busy
echo(
echo  ERROR: NMS Savecraft is running from %INSTALL_DIR%
echo  Close it, then run this uninstaller again.
echo(
pause
exit /b 1

rem ---------------------------------------------------------------------------
:running
rem  errorlevel 0 when a Savecraft launcher is running from the install folder.
"%PS%" -NoProfile -Command "$d = $env:INSTALL_DIR + '\'; $p = Get-Process -Name 'NMSSavecraft', 'NMSSavecraft-console' -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) }; if ($p) { exit 0 } else { exit 1 }"
exit /b %errorlevel%

:rmlinks
rem  errorlevel 0 when a shortcut was removed.
"%PS%" -NoProfile -Command "$d = $env:INSTALL_DIR + '\'; $w = New-Object -ComObject WScript.Shell; $n = 0; foreach ($f in 'Desktop', 'Programs') { $p = [Environment]::GetFolderPath($f); if (-not $p) { continue }; $l = Join-Path $p $env:LNK_NAME; if (-not (Test-Path -LiteralPath $l)) { continue }; $t = $w.CreateShortcut($l).TargetPath; if ($t -and $t.StartsWith($d, [StringComparison]::OrdinalIgnoreCase)) { Remove-Item -LiteralPath $l -Force; $n++ } }; if ($n) { exit 0 } else { exit 1 }"
exit /b %errorlevel%
