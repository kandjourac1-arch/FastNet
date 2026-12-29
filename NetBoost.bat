@echo off
rem NetBoost - lancement. Fichier sans accent.
rem   NetBoost.bat             mode complet (droits administrateur)
rem   NetBoost.bat --no-admin  diagnostic seul, sans droits
rem Le chemin passe par une variable : espaces, apostrophes et parentheses acceptes.
setlocal DisableDelayedExpansion
set "NB_SERVER=%~dp0server.ps1"
if /i "%~1"=="--no-admin" goto direct
net session >nul 2>&1
if not errorlevel 1 goto direct
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File \"' + $env:NB_SERVER + '\" -PauseOnError')"
if errorlevel 1 (
    echo Droits refuses. Pour un diagnostic sans droits : NetBoost.bat --no-admin
    pause
)
exit /b
:direct
powershell -NoProfile -ExecutionPolicy Bypass -File "%NB_SERVER%" %2 %3
if errorlevel 1 pause
