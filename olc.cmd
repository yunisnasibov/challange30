@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\Documents\Codex\2026-10-08\files-pasted-by-the-user-challenge\work\.venv\Scripts\python.exe" set "PY=%USERPROFILE%\Documents\Codex\2026-10-08\files-pasted-by-the-user-challenge\work\.venv\Scripts\python.exe"
if not defined PY goto nopython
set "PYTHONIOENCODING=utf-8"
set "LOG=%~dp0olcum-sonuc.txt"
echo Challenge 30 hiz olcumu > "%LOG%"
"%PY%" -B scripts\olc.py >> "%LOG%" 2>&1
echo OLC_EXIT=%ERRORLEVEL% >> "%LOG%"
echo BITTI >> "%LOG%"
if not exist "%~dp0.sessiz" pause
exit /b 0
:nopython
echo Python bulunamadi. > "%~dp0olcum-sonuc.txt"
if not exist "%~dp0.sessiz" pause
exit /b 1
