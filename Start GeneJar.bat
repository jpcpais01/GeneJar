@echo off
rem GeneJar launcher for Windows: double-click. First run sets everything up (a few minutes).
cd /d "%~dp0"
set "VENV=%USERPROFILE%\.genejar\venv"
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 (
  echo GeneJar needs Python 3.11 or newer. Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then double-click this file again.
  start "" "https://www.python.org/downloads/"
  pause & exit /b 1
)
set "STAMPFILE=%VENV%\.genejar-stamp"
for /f "delims=" %%h in ('certutil -hashfile backend\pyproject.toml SHA1 ^| findstr /v ":"') do set "STAMP=%%h%CD%"
set "OLD="
if exist "%STAMPFILE%" set /p OLD=<"%STAMPFILE%"
if not exist "%VENV%\Scripts\python.exe" goto setup
if not "%OLD%"=="%STAMP%" goto setup
goto run
:setup
echo Setting up GeneJar (first time only, takes a few minutes)...
%PY% -m venv "%VENV%" || goto fail
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip -q
"%VENV%\Scripts\python.exe" -m pip install -q -e .\backend || goto fail
> "%STAMPFILE%" echo %STAMP%
:run
"%VENV%\Scripts\python.exe" -m genejar.launcher %*
exit /b 0
:fail
echo Setup failed. See the messages above.
pause
exit /b 1
