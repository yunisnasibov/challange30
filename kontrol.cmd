@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\Documents\Codex\2026-10-08\files-pasted-by-the-user-challenge\work\.venv\Scripts\python.exe" set "PY=%USERPROFILE%\Documents\Codex\2026-10-08\files-pasted-by-the-user-challenge\work\.venv\Scripts\python.exe"
if defined PY goto ready
echo Python ortami bulunamadi, kuruluyor (internet gerekir)...
py -3 -m venv .venv
if errorlevel 1 goto nopython
".venv\Scripts\python.exe" -m pip install -r requirements-lock.txt
if errorlevel 1 goto nopython
set "PY=.venv\Scripts\python.exe"
:ready
set "LOG=%~dp0kontrol-sonuc.txt"
echo Challenge 30 kontrol > "%LOG%"
echo PYTHON=%PY% >> "%LOG%"
"%PY%" --version >> "%LOG%" 2>&1
echo Testler calisiyor, 1-2 dakika surebilir...
"%PY%" -B -m pytest -q -p no:cacheprovider --junitxml=kontrol-testler.xml >> "%LOG%" 2>&1
echo TEST_EXIT=%ERRORLEVEL% >> "%LOG%"
echo Ekran goruntuleri aliniyor...
"%PY%" -B scripts\capture.py kontrol-ekranlar >> "%LOG%" 2>&1
echo CAPTURE_EXIT=%ERRORLEVEL% >> "%LOG%"
echo BITTI >> "%LOG%"
echo.
echo Kontrol bitti. Sonuc: kontrol-sonuc.txt
echo Bu pencereyi kapatip Claude'a "bitti" yazabilirsin.
if not exist "%~dp0.sessiz" pause
exit /b 0
:nopython
echo Python kurulamadi. >> "%~dp0kontrol-sonuc.txt"
echo Python bulunamadi veya kurulamadi. Bu ekrani Claude'a gonder.
pause
exit /b 1
