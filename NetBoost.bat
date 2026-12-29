@echo off
rem NetBoost - lancement. Fichier sans accent.
rem Teste les droits administrateur
net session >nul 2>&1
if errorlevel 1 (
    rem Relance ce fichier en administrateur puis quitte cette fenetre
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
rem Lance le serveur local NetBoost
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0server.ps1"
rem Garde la fenetre ouverte pour lire une erreur eventuelle
pause
