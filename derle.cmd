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
set "LOG=%~dp0derleme-sonuc.txt"
echo Challenge 30 derleme > "%LOG%"
echo PYTHON=%PY% >> "%LOG%"
echo Testler calisiyor...
"%PY%" -B -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 goto failed
echo Uygulama paketleniyor, birkac dakika surebilir...
"%PY%" -m PyInstaller --noconfirm --clean Challenge30.spec >> "%LOG%" 2>&1
if errorlevel 1 goto failed
"dist\Challenge30\Challenge30.exe" --data-dir "%~dp0work\build-smoke" --smoke-test
echo SMOKE_EXIT=%ERRORLEVEL% >> "%LOG%"
if errorlevel 1 goto failed
copy /y README.md "dist\Challenge30\" > nul
rem Daha once Belgeler\Codex altina kurulduysa orada guncellenir; yoksa standart kullanici program klasorune kurulur.
set "TARGET=%LOCALAPPDATA%\Programs\Challenge30"
if exist "%USERPROFILE%\Documents\Codex\Challenge30\Challenge30.exe" set "TARGET=%USERPROFILE%\Documents\Codex\Challenge30"
echo Yeni surum kuruluyor: %TARGET%
tasklist /FI "IMAGENAME eq Challenge30.exe" 2>nul | find /I "Challenge30.exe" > nul
if errorlevel 1 goto install
echo Acik olan Challenge 30 kapatiliyor...
echo RUNNING_APP_CLOSED >> "%LOG%"
taskkill /IM Challenge30.exe /F > nul 2>&1
timeout /t 3 /nobreak > nul
:install
robocopy "dist\Challenge30" "%TARGET%" /MIR /R:3 /W:2 /NFL /NDL /NJH /NP >> "%LOG%" 2>&1
if errorlevel 8 goto failed
echo INSTALLED=%TARGET% >> "%LOG%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $p=Join-Path $d 'Challenge30.lnk'; if (-not (Test-Path $p)) { $s=(New-Object -ComObject WScript.Shell).CreateShortcut($p); $s.TargetPath=$env:TARGET+'\Challenge30.exe'; $s.WorkingDirectory=$env:TARGET; $s.Save(); 'SHORTCUT_CREATED' } else { 'SHORTCUT_EXISTS' }" >> "%LOG%" 2>&1
echo BASARILI >> "%LOG%"
echo.
echo Hazir: masaustundeki Challenge30 kisayolu uygulamayi acar.
if not exist "%~dp0.sessiz" pause
exit /b 0
:failed
echo BASARISIZ >> "%LOG%"
echo Derleme tamamlanamadi. derleme-sonuc.txt dosyasini Claude'a gonder.
if not exist "%~dp0.sessiz" pause
exit /b 1
:nopython
echo Python bulunamadi veya kurulamadi. Bu ekrani Claude'a gonder.
pause
exit /b 1
