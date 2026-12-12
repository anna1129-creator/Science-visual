# SCIENCE VISUAL STUDIO 설치 (Windows 10/11)
# 처음 한 번 실행: 파이썬 3.11 · Node.js · 서버 라이브러리 · 화면 빌드 · Blender 4.5 를 준비한다.
# 인터넷은 이 설치 때만 쓴다. API 키는 저장소에 없으므로 마지막에 열리는 backend\.env 에 직접 넣는다.
param(
    [switch]$SkipBlender,          # Blender 를 내려받지 않음(시험용)
    [string]$BlenderZip = "",      # 이미 받아 둔 Blender zip 경로(있으면 내려받지 않음)
    [string]$Python = ""           # 쓸 파이썬 3.11 실행 파일(비우면 py -3.11 → python → winget 순서로 찾음)
)
# pip · npm · winget 은 경고를 stderr 로 내보내므로(PowerShell 5.1 은 그것도 오류로 봄) 기본은 Continue,
# 실제 실패는 종료 코드($LASTEXITCODE)로 판단하고, 파일 작업에는 -ErrorAction Stop 을 붙인다.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$BlenderName = "blender-4.5.16-windows-x64"
$BlenderUrl = "https://download.blender.org/release/Blender4.5/$BlenderName.zip"
$BlenderSha = "e258e90a1ebc14798ad65b3426bc5f11f5e0e013541c61cc7c3ee9bbf4ca0ce6"  # download.blender.org 의 공식 sha256 파일 값

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") }
function Has($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Winget-Install($id) {
    if (-not (Has "winget")) { throw "winget 이 없어요. Microsoft Store 에서 '앱 설치 관리자'를 설치한 뒤 다시 실행해 주세요." }
    winget install -e --id $id --accept-package-agreements --accept-source-agreements --silent
    Refresh-Path
}

if ($Root.Length -gt 60) {
    Write-Host "주의: 설치 폴더 경로가 길어요($($Root.Length)자): $Root" -ForegroundColor Yellow
    Write-Host "Windows 파일 경로 길이 제한(260자) 때문에 라이브러리 설치가 실패할 수 있어요. C:\svs 처럼 짧은 곳에 두는 것을 권해요." -ForegroundColor Yellow
}

Step "1/6 파이썬 3.11 확인"
function Is311($exe, $extra) {
    try { $v = & $exe @extra -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null; return ($LASTEXITCODE -eq 0 -and "$v".Trim() -eq "3.11") } catch { return $false }
}
$pyExe = $null; $pyArgs = @()
if ($Python) { if (Is311 $Python @()) { $pyExe = $Python } else { throw "-Python 으로 준 파일이 파이썬 3.11 이 아니에요: $Python" } }
if (-not $pyExe -and (Has "py") -and (Is311 "py" @("-3.11"))) { $pyExe = "py"; $pyArgs = @("-3.11") }
if (-not $pyExe -and (Has "python") -and (Is311 "python" @())) { $pyExe = "python" }
if (-not $pyExe) {
    Write-Host "파이썬 3.11 을 설치해요(winget)."
    Winget-Install "Python.Python.3.11"
    if (Is311 "py" @("-3.11")) { $pyExe = "py"; $pyArgs = @("-3.11") } else { throw "파이썬 3.11 설치 뒤에도 찾지 못했어요. 컴퓨터를 다시 켠 뒤 install.bat 을 다시 실행해 주세요." }
}
& $pyExe @pyArgs -V

Step "2/6 Node.js 확인"
$nodeOk = $false
if (Has "node") { $major = [int]((node -v).TrimStart("v").Split(".")[0]); $nodeOk = ($major -ge 20) }
if (-not $nodeOk) { Write-Host "Node.js LTS 를 설치해요(winget)."; Winget-Install "OpenJS.NodeJS.LTS" }
node -v

Step "3/6 서버 라이브러리 설치(처음에는 10분쯤 걸려요)"
$venv = Join-Path $Root "backend\.venv"
# 보안 프로그램이 시스템 임시 폴더를 막는 경우가 있어, 설치 동안만 설치 폴더 안의 임시 폴더를 쓴다
$tmp = Join-Path $Root "backend\.install_tmp"
New-Item -ItemType Directory -Force $tmp -ErrorAction Stop | Out-Null
$oldTemp = $env:TEMP; $oldTmp = $env:TMP; $env:TEMP = $tmp; $env:TMP = $tmp
try {
    if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { & $pyExe @pyArgs -m venv --without-pip $venv }
    $python = Join-Path $venv "Scripts\python.exe"
    & $python -m pip --version *> $null
    if ($LASTEXITCODE -ne 0) {
        & $python -m ensurepip --upgrade --default-pip
        if ($LASTEXITCODE -ne 0) { throw "pip 를 준비하지 못했어요. 위 오류를 확인해 주세요." }
    }
    & $python -m pip install --upgrade pip --quiet
    & $python -m pip install -r (Join-Path $Root "backend\requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "서버 라이브러리 설치에 실패했어요. 위 오류를 확인해 주세요." }
} finally {
    $env:TEMP = $oldTemp; $env:TMP = $oldTmp
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

Step "4/6 화면 준비(npm ci · 빌드, 5분쯤)"
Push-Location (Join-Path $Root "frontend")
try {
    npm ci
    if ($LASTEXITCODE -ne 0) { throw "npm ci 실패 — 위 오류를 확인해 주세요." }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "화면 빌드 실패" }
} finally { Pop-Location }

Step "5/6 Blender 4.5 LTS"
$tools = Join-Path $Root "tools"
$blenderExe = Join-Path $tools "$BlenderName\blender.exe"
if ($SkipBlender) {
    Write-Host "건너뜀(-SkipBlender). 렌더는 Blender 가 있어야 해요."
} elseif (Test-Path $blenderExe) {
    Write-Host "이미 있어요: $blenderExe"
} else {
    New-Item -ItemType Directory -Force (Join-Path $tools "download") -ErrorAction Stop | Out-Null
    $zip = if ($BlenderZip) { $BlenderZip } else { Join-Path $tools "download\$BlenderName.zip" }
    if (-not (Test-Path $zip)) {
        Write-Host "내려받는 중(약 400MB): $BlenderUrl"
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -Uri $BlenderUrl -OutFile $zip -UseBasicParsing -ErrorAction Stop
    }
    $hash = (Get-FileHash $zip -Algorithm SHA256 -ErrorAction Stop).Hash.ToLower()
    if ($hash -ne $BlenderSha) { Remove-Item $zip -Force; throw "Blender 파일 지문(SHA-256)이 공식 값과 달라요. 받은 파일을 지웠어요. 다시 실행해 주세요." }
    Write-Host "파일 지문 확인 완료. 압축을 푸는 중..."
    Expand-Archive -Path $zip -DestinationPath $tools -Force -ErrorAction Stop
}

Step "6/6 API 키 파일(backend\.env)"
$envFile = Join-Path $Root "backend\.env"
if (-not (Test-Path $envFile)) {
    $lines = "# 비워 두면 backend/data/svs.db (SQLite). MySQL 8: mysql+aiomysql://아이디:비밀번호@localhost:3306/svs?charset=utf8mb4",
        "DATABASE_URL=", "", "# API 키. 비워 두면 그 기능만 꺼진다", "ANTHROPIC_API_KEY=", "GEMINI_API_KEY=", "RUNPOD_API_KEY=", ""
    [System.IO.File]::WriteAllLines($envFile, $lines)
    Write-Host "backend\.env 를 만들었어요. 메모장에서 GEMINI_API_KEY · RUNPOD_API_KEY 의 '=' 뒤에 키를 붙여 넣고 저장해 주세요."
    Start-Process notepad.exe $envFile
} else {
    Write-Host "backend\.env 가 이미 있어요(그대로 둠)."
}

Step "끝"
Write-Host "이제 setup\start.bat 을 두 번 눌러 켜세요. 브라우저에서 http://localhost:3000 이 열려요." -ForegroundColor Green
