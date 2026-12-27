@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHON=app\build\env\Scripts\python.exe"
set "STUDIO_EXE=%CD%\release\Audiobook Studio\Audiobook Studio.exe"

if not exist "%PYTHON%" (
    echo Build environment missing. See app\packaging\README.md for setup.
    goto failed
)

powershell.exe -NoProfile -NonInteractive -Command "if (Get-Process -Name 'Audiobook Studio' -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $env:STUDIO_EXE }) { Write-Host 'Quit the portable Studio launcher before rebuilding. Finish any active job first.'; exit 1 }"
if errorlevel 1 goto failed

echo Rebuilding Audiobook Studio...
"%PYTHON%" "app\packaging\build.py" --freeze-only
if errorlevel 1 goto failed
if not exist "%STUDIO_EXE%" goto failed

echo Opening Audiobook Studio...
start "" /D "%CD%\release\Audiobook Studio" "%STUDIO_EXE%"
if errorlevel 1 goto failed
exit /b 0

:failed
echo Build and launch stopped. Check the message above.
pause
exit /b 1
