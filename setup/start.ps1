# SCIENCE VISUAL STUDIO 켜기: 서버 · 화면 창을 띄우고, 준비되면 브라우저를 연다. 끌 때는 두 창을 닫거나 stop.bat.
# 포트 짝: 화면 3000 + 10k, 서버 8000 + 10k (k = 0..9). 화면은 '화면 포트 + 5000' 으로 서버를 찾는다(다시 빌드할 필요 없음).
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "먼저 setup\install.bat 을 실행해 주세요." -ForegroundColor Red; Read-Host "Enter 를 누르면 닫혀요"; exit 1 }
if (-not (Test-Path (Join-Path $Root "frontend\.next\BUILD_ID"))) { Write-Host "화면 빌드가 없어요. setup\install.bat 을 다시 실행해 주세요." -ForegroundColor Red; Read-Host "Enter 를 누르면 닫혀요"; exit 1 }

function Test-Busy([int]$port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
function Test-Svs([int]$port) {
    # SVS 서버인지: /health 에 SVS 만 주는 "libraries" 가 있다
    try { return (Invoke-WebRequest -Uri "http://127.0.0.1:$port/health" -UseBasicParsing -TimeoutSec 3).Content -match '"libraries"' } catch { return $false }
}

# 1) 이미 켜진 SVS 가 있으면 브라우저만
for ($k = 0; $k -lt 10; $k++) {
    $api = 8000 + 10 * $k; $web = 3000 + 10 * $k
    if ((Test-Busy $api) -and (Test-Busy $web) -and (Test-Svs $api)) {
        Write-Host "이미 켜져 있어요(화면 $web · 서버 $api). 브라우저만 열게요." -ForegroundColor Yellow
        Start-Process "http://localhost:$web"; exit 0
    }
}

# 2) 둘 다 비어 있는 첫 짝을 고른다(다른 앱 — 예: couple-log 8000 — 은 건드리지 않음)
$api = $null; $web = $null
for ($k = 0; $k -lt 10; $k++) {
    if (-not (Test-Busy (8000 + 10 * $k)) -and -not (Test-Busy (3000 + 10 * $k))) { $api = 8000 + 10 * $k; $web = 3000 + 10 * $k; break }
}
if (-not $api) {
    Write-Host "포트 3000~3090 · 8000~8090 이 모두 쓰이고 있어서 SVS 를 켤 수 없어요. 다른 프로그램을 몇 개 끄고 다시 실행해 주세요." -ForegroundColor Red
    Read-Host "Enter 를 누르면 닫혀요"; exit 1
}
if ($api -ne 8000) { Write-Host "8000 · 3000 을 다른 프로그램이 쓰고 있어서 화면 $web · 서버 $api 로 켤게요." -ForegroundColor Yellow }

$env:CORS_ORIGINS = "http://localhost:$web,http://127.0.0.1:$web"
Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "$api" `
    -WorkingDirectory (Join-Path $Root "backend") -WindowStyle Minimized
Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npx next start -p $web" -WorkingDirectory (Join-Path $Root "frontend") -WindowStyle Minimized

Write-Host "켜는 중..."
$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 1
    try {
        $a = Invoke-WebRequest -Uri "http://127.0.0.1:$api/health" -UseBasicParsing -TimeoutSec 2
        $b = Invoke-WebRequest -Uri "http://localhost:$web" -UseBasicParsing -TimeoutSec 5
        if ($a.StatusCode -eq 200 -and $b.StatusCode -eq 200) { $ready = $true; break }
    } catch { }
}
if ($ready) { Write-Host "준비됐어요(화면 $web · 서버 $api)." -ForegroundColor Green } else { Write-Host "아직 켜지는 중이에요. 브라우저를 먼저 열게요(잠시 뒤 새로 고침)." -ForegroundColor Yellow }
Start-Process "http://localhost:$web"
