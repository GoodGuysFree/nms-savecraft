@echo off
setlocal EnableExtensions
title NMS Savecraft - Installer

rem ---------------------------------------------------------------------------
rem  NMS Savecraft installer (optional: the folder also runs as it is).
rem  Copies the NMSSavecraft folder this script is in to
rem  %LOCALAPPDATA%\Programs\NMSSavecraft, then offers a Desktop shortcut and/or
rem  a Start Menu entry. Per user: no administrator rights, no registry.
rem
rem  Savecraft keeps its settings in %LOCALAPPDATA%\NMS Savecraft, the saves stay
rem  in the game's folders and the backups in the vault: none of them is in the
rem  program folder, so installing over an older version replaces only the program.
rem ---------------------------------------------------------------------------

rem  Windows tools by their full paths: a bare name is looked for in this folder
rem  first, where a copied file of that name would run instead.
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "XCOPY=%SystemRoot%\System32\xcopy.exe"
set "EXE=NMSSavecraft.exe"
set "CONSOLE=NMSSavecraft-console.exe"
set "APPSRC=%~dp0"
set "APPSRC=%APPSRC:~0,-1%"
set "INSTALL_DIR=%LOCALAPPDATA%\Programs\NMSSavecraft"
set "TARGET=%INSTALL_DIR%\%EXE%"
set "ICON=%INSTALL_DIR%\NMSSavecraft.ico"
set "LNK_NAME=NMS Savecraft.lnk"

echo(
echo  ============================================
echo    NMS Savecraft - Installer
echo  ============================================
echo(

if not defined LOCALAPPDATA (
    echo  ERROR: Windows does not say where your local app data folder is
    echo  ^(LOCALAPPDATA is not set^), so there is nowhere to install to.
    echo  Run NMSSavecraft.exe from this folder instead.
    echo(
    pause
    exit /b 1
)
if not exist "%APPSRC%\%EXE%" goto notwhole
if not exist "%APPSRC%\_runtime\app" goto notwhole

rem  This copy may be the installed one already (install.bat is part of the
rem  program folder): then there is nothing to copy, only shortcuts to offer.
if /i "%~dp0"=="%INSTALL_DIR%\" goto installed
rem  The same folder under another spelling of its path (a junction, a subst
rem  drive, a short 8.3 name) is found by a file put here and looked for there.
set "HEREMARK=savecraft-here-%RANDOM%%RANDOM%.tmp"
(echo here)>"%~dp0%HEREMARK%" 2>nul
if exist "%INSTALL_DIR%\%HEREMARK%" (
    del /f /q "%~dp0%HEREMARK%" >nul 2>&1
    goto installed
)
if exist "%~dp0%HEREMARK%" del /f /q "%~dp0%HEREMARK%" >nul 2>&1

echo  Installing to: %INSTALL_DIR%

rem --- refuse while the installed copy is running -----------------------------
call :running
if not errorlevel 1 goto busy

if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
if not exist "%INSTALL_DIR%" (
    echo  ERROR: could not make the folder %INSTALL_DIR%
    echo(
    pause
    exit /b 1
)

rem --- the new program, copied beside the old one first -------------------------
rem  A copy that fails leaves the installed program as it was.
set "STAGE=%INSTALL_DIR%\_new"
if exist "%STAGE%" rmdir /s /q "%STAGE%"
if exist "%STAGE%" goto stagefailed
"%XCOPY%" "%APPSRC%" "%STAGE%" /e /i /y /q >nul 2>&1
if errorlevel 1 goto stagefailed
if not exist "%STAGE%\%EXE%" goto stagefailed
if not exist "%STAGE%\_runtime\app" goto stagefailed

rem --- then the old program out --------------------------------------------------
rem  Windows will not delete a running program, so a launcher that stays is the
rem  last word on whether the installed copy is still open. A stale _runtime must
rem  not be left to mix with the new one.
for %%F in ("%EXE%" "%CONSOLE%") do (
    if exist "%INSTALL_DIR%\%%~F" del /f /q "%INSTALL_DIR%\%%~F" >nul 2>&1
    if exist "%INSTALL_DIR%\%%~F" goto busy
)
if exist "%INSTALL_DIR%\_runtime" rmdir /s /q "%INSTALL_DIR%\_runtime"
if exist "%INSTALL_DIR%\_runtime" goto busy

rem --- and the new one in: renames on the same disk --------------------------------
move "%STAGE%\_runtime" "%INSTALL_DIR%\_runtime" >nul
if errorlevel 1 goto copyfailed
"%XCOPY%" "%STAGE%" "%INSTALL_DIR%" /e /i /y /q >nul
if errorlevel 1 goto copyfailed
rmdir /s /q "%STAGE%" >nul 2>&1
if not exist "%TARGET%" goto copyfailed
if not exist "%INSTALL_DIR%\_runtime\app" goto copyfailed

:shortcuts
echo(
set "DESK=Y"
set /p "DESK=  Create a Desktop shortcut?  [Y/n] "
set "MENU=Y"
set /p "MENU=  Create a Start Menu entry?  [Y/n] "
echo(

set "DID_SHORTCUT="
if /i not "%DESK:~0,1%"=="n" (
    call :mklink Desktop
    if not errorlevel 1 ( echo   - Desktop shortcut created. & set "DID_SHORTCUT=1" ) else echo   - Could not create the Desktop shortcut.
)
if /i not "%MENU:~0,1%"=="n" (
    call :mklink Programs
    if not errorlevel 1 ( echo   - Start Menu entry created. & set "DID_SHORTCUT=1" ) else echo   - Could not create the Start Menu entry.
)

echo(
if not defined DID_SHORTCUT goto noshortcut
echo  Done. Start "NMS Savecraft" from your new shortcut.
echo  ^(Installed at %INSTALL_DIR%^)
echo  To remove it later, run uninstall.bat in that folder.
echo(
pause
exit /b 0

:noshortcut

rem --- no shortcuts: open the folder and say what to run ----------------------
echo  No shortcuts created. The install folder will now open:
echo  double-click NMSSavecraft.exe in it to start the program.
echo  To remove it later, run uninstall.bat in that folder.
echo(
start "" "%SystemRoot%\explorer.exe" "%INSTALL_DIR%"
pause
exit /b 0

:installed
echo  This is the installed copy already, in %INSTALL_DIR%
goto shortcuts

:notwhole
echo  ERROR: NMSSavecraft.exe and its _runtime folder were not found next to
echo  this installer. Extract the WHOLE zip first, then run install.bat from the
echo  NMSSavecraft folder it makes.
echo(
pause
exit /b 1

:busy
if defined STAGE if exist "%STAGE%" rmdir /s /q "%STAGE%" >nul 2>&1
echo(
echo  ERROR: NMS Savecraft is running from %INSTALL_DIR%
echo  Close it, then run install.bat again.
echo(
pause
exit /b 1

:stagefailed
if exist "%STAGE%" rmdir /s /q "%STAGE%" >nul 2>&1
echo(
echo  ERROR: could not copy the program into %INSTALL_DIR%
echo  Nothing was changed there. Check the disk has room, then run install.bat again.
echo(
pause
exit /b 1

:copyfailed
if defined STAGE if exist "%STAGE%" rmdir /s /q "%STAGE%" >nul 2>&1
echo(
echo  ERROR: could not copy the program into %INSTALL_DIR%
echo  Close NMS Savecraft if it is running from there, then run install.bat again.
echo(
pause
exit /b 1

rem ---------------------------------------------------------------------------
:running
rem  errorlevel 0 when a Savecraft launcher is running from the install folder.
"%PS%" -NoProfile -Command "$d = $env:INSTALL_DIR + '\'; $p = Get-Process -Name 'NMSSavecraft', 'NMSSavecraft-console' -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) }; if ($p) { exit 0 } else { exit 1 }"
exit /b %errorlevel%

:mklink
rem  %~1 = the folder to put the shortcut in: Desktop or Programs (the Start Menu).
rem  Windows is asked where that is, because it moves: OneDrive and folder
rem  redirection take the Desktop away from %USERPROFILE%\Desktop. Paths are passed
rem  in environment variables so spaces and quotes never break the command line.
set "LNK_FOLDER=%~1"
"%PS%" -NoProfile -Command "$ErrorActionPreference = 'Stop'; $d = [Environment]::GetFolderPath($env:LNK_FOLDER, 'Create'); if (-not $d) { exit 1 }; $w = New-Object -ComObject WScript.Shell; $s = $w.CreateShortcut((Join-Path $d $env:LNK_NAME)); $s.TargetPath = $env:TARGET; $s.WorkingDirectory = $env:INSTALL_DIR; $s.IconLocation = $(if (Test-Path $env:ICON) { $env:ICON + ',0' } else { $env:TARGET + ',0' }); $s.Description = 'NMS Savecraft'; $s.Save()"
exit /b %errorlevel%
