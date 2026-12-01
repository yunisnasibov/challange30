param([string]$Python = "py")
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    if ($Python -eq "py") { & py -3.12 -m venv .venv } else { & $Python -m venv .venv }
    if ($LASTEXITCODE -ne 0) { throw "Python 3.12 veya üstü bulunamadı." }
    $runtime = Join-Path $projectRoot '.venv\Scripts\python.exe'
    & $runtime -m pip install -r requirements-lock.txt
    if ($LASTEXITCODE -ne 0) { throw "Bağımlılıklar yüklenemedi." }
    & $runtime -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Testler başarısız." }
    & $runtime -m PyInstaller --noconfirm --clean Challenge30.spec
    if ($LASTEXITCODE -ne 0) { throw "Windows paketi oluşturulamadı." }
    $smokeData = Join-Path $projectRoot 'work\build-smoke'
    $program = Join-Path $projectRoot 'dist\Challenge30\Challenge30.exe'
    $smoke = Start-Process -FilePath $program -ArgumentList @('--data-dir', ('"' + $smokeData + '"'), '--smoke-test') -PassThru -Wait -WindowStyle Hidden
    if ($smoke.ExitCode -ne 0) { throw "Oluşturulan uygulama açılamadı. work\build-smoke\challenge30.log dosyasını inceleyin." }
    Copy-Item -LiteralPath README.md,THIRD-PARTY-NOTICES.md -Destination dist\Challenge30
    Write-Host "Hazır: $projectRoot\dist\Challenge30\Challenge30.exe"
} finally { Pop-Location }
