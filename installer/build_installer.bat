@echo off
setlocal EnableDelayedExpansion
title LUMIN AI Agent - Installer Build (fresh clone)

REM ============================================================
REM LUMIN INSTALLER BUILD - works from a FRESH CLONE
REM ============================================================
REM Every file installer\lumin.iss packages either exists in the
REM repo or is produced here:
REM   - dist\ (the prebuilt web page) is committed to the repo;
REM     if it is missing, this script rebuilds it with npm.
REM   - The app launcher is start_app.bat, which ships in the repo.
REM     (Older revisions packaged a prebuilt Lumin.exe that only
REM     existed on the author's machine - that is gone.)
REM Output: dist_installer\LUMIN_Setup_v1.2.33.exe
REM ============================================================

cd /d "%~dp0"
for %%I in ("%~dp0..") do set "PROJ=%%~fI"
cd /d "%PROJ%"

set /a MISSING=0
echo Checking installer payload sources...
for %%F in (start_app.bat start_app_debug.bat start_agent.bat stop_app.bat install_windows.bat agent.py server.js package.json package-lock.json requirements.txt tsconfig.json vite.config.ts index.html agent_config.example.json README.md CONNECTORS.md connectors.json external_mcp_servers.json LICENSE icon.ico) do (
    if not exist "%PROJ%\%%F" (
        echo   [MISSING] %%F
        set /a MISSING+=1
    )
)
for %%D in (server src core llm tools connectors memory audio lumin_context public assets docs utils installer) do (
    if not exist "%PROJ%\%%D" (
        echo   [MISSING] %%D\ folder
        set /a MISSING+=1
    )
)
if %MISSING% gtr 0 (
    echo.
    echo [ERROR] %MISSING% payload source(s) are missing from this clone.
    echo Run this script from a complete clone of the Project-Lumin repo.
    pause
    exit /b 1
)
echo All payload sources present.

REM The shipped web page: committed to the repo as dist\. Rebuild
REM it only if it is missing (e.g. a source-only export).
if not exist "%PROJ%\dist\index.html" (
    echo dist\index.html not found - building the web page with npm...
    where npm >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] npm was not found. Install Node.js LTS from https://nodejs.org/ and run this script again.
        pause
        exit /b 1
    )
    call npm install --prefix "%PROJ%"
    call npm run build --prefix "%PROJ%"
    if not exist "%PROJ%\dist\index.html" (
        echo [ERROR] The web page build did not produce dist\index.html. See the npm output above.
        pause
        exit /b 1
    )
)

REM Find the Inno Setup compiler.
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    where ISCC.exe >nul 2>&1
    if not errorlevel 1 set "ISCC=ISCC.exe"
)
if not defined ISCC (
    echo [ERROR] Inno Setup 6 was not found on this machine.
    echo Plain fix: install Inno Setup 6 from https://jrsoftware.org/isdl.php, then run this script again.
    pause
    exit /b 1
)

echo Compiling installer with: !ISCC!
"!ISCC!" "%PROJ%\installer\lumin.iss"
if errorlevel 1 (
    echo [ERROR] Inno Setup reported an error - see the output above.
    pause
    exit /b 1
)

echo.
echo [OK] Installer built: %PROJ%\dist_installer\LUMIN_Setup_v1.2.33.exe
pause
exit /b 0
