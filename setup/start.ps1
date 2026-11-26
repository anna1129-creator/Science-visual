# SCIENCE VISUAL STUDIO 켜기: 서버(8000) · 화면(3000) 창을 띄우고, 준비되면 브라우저를 연다. 끌 때는 두 창을 닫거나 stop.bat.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "먼저 setup\install.bat 을 실행해 주세요." -ForegroundColor Red; Read-Host "Enter 를 누르면 닫혀요"; exit 1 }
if (-not (Test-Path (Join-Path $Root "frontend\.next\BUILD_ID"))) { Write-Host "화면 빌드가 없어요. setup\install.bat 을 다시 실행해 주세요." -ForegroundColor Red; Read-Host "Enter 를 누르면 닫혀요"; exit 1 }

$busy = Get-NetTCPConnection -LocalPort 8000, 3000 -State Listen -ErrorAction SilentlyContinue
if ($busy) { Write-Host "이미 켜져 있어요(8000 또는 3000 사용 중). 브라우저만 열게요." -ForegroundColor Yellow; Start-Process "http://localhost:3000"; exit 0 }

Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory (Join-Path $Root "backend") -WindowStyle Minimized
Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run start" -WorkingDirectory (Join-Path $Root "frontend") -WindowStyle Minimized

Write-Host "켜는 중..."
$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 1
    try {
        $a = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 2
        $b = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 5
        if ($a.StatusCode -eq 200 -and $b.StatusCode -eq 200) { $ready = $true; break }
    } catch { }
}
if ($ready) { Write-Host "준비됐어요." -ForegroundColor Green } else { Write-Host "아직 켜지는 중이에요. 브라우저를 먼저 열게요(잠시 뒤 새로 고침)." -ForegroundColor Yellow }
Start-Process "http://localhost:3000"
