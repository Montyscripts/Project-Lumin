@echo off
set "PROJ_DIR=%~dp0"
if "%PROJ_DIR:~-1%"=="\" set "PROJ_DIR=%PROJ_DIR:~0,-1%"
cd /d "%PROJ_DIR%"

echo ====================================================================
echo                 LUMIN AI Agent - Termination Script
echo ====================================================================

echo Stopping LUMIN AI Agent services and freeing port 3000...

:: 1. Terminate this project's Python agent processes only: the
:: command line or the executable path must name this project folder
:: (its venv), so an unrelated agent.py on the machine is untouched.
powershell -NoProfile -Command "$proj = '%PROJ_DIR%'; Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*agent.py*' -and (($_.CommandLine -like \"*$proj*\") -or ($_.ExecutablePath -like \"*$proj*\")) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

:: 2. Terminate this project's Node.js server only: server.js in the
:: command line AND (it owns port 3000 OR the command line names
:: this project folder). A different app's server.js is left alone.
powershell -NoProfile -Command "$proj = '%PROJ_DIR%'; $portPids = @(Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique); Get-CimInstance Win32_Process -Filter \"Name='node.exe'\" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*server.js*' -and (($portPids -contains $_.ProcessId) -or ($_.CommandLine -like \"*$proj*\")) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

:: 3. Optionally stop Ollama if requested via environment variable
if "%LUMIN_STOP_OLLAMA_ON_SHUTDOWN%"=="1" (
  echo Stopping Ollama daemon ^(LUMIN_STOP_OLLAMA_ON_SHUTDOWN=1^)...
  powershell -NoProfile -Command "Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue" >nul 2>&1
)

:: 4. Verify port 3000 is released
powershell -NoProfile -Command "$c = New-Object System.Net.Sockets.TcpClient; try { $c.Connect('127.0.0.1', 3000); $c.Close(); exit 1 } catch { exit 0 }" >nul 2>&1
if %errorlevel% equ 0 (
  echo [SUCCESS] Port 3000 released. All LUMIN services and processes terminated.
) else (
  echo.
  echo [WARNING] Port 3000 is still bound by an external non-LUMIN process.
  echo To identify and free the occupying process, run:
  echo   netstat -ano ^| findstr :3000
  echo   taskkill /PID ^<PID^> /F
  echo.
)
timeout /t 2 /nobreak >nul

