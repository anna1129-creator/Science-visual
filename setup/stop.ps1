# SCIENCE VISUAL STUDIO 끄기: SVS 서버(/health 로 확인)와 그 짝 화면 포트만 끈다. 다른 앱이 쓰는 포트는 건드리지 않는다.
function Stop-Port([int]$port) {
    foreach ($c in (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) {
        try { Stop-Process -Id $c.OwningProcess -Force -Confirm:$false; Write-Host "껐어요: 포트 $port (프로세스 $($c.OwningProcess))" } catch { }
    }
}
for ($k = 0; $k -lt 10; $k++) {
    $api = 8000 + 10 * $k; $web = 3000 + 10 * $k
    $svs = $false
    try { $svs = (Invoke-WebRequest -Uri "http://127.0.0.1:$api/health" -UseBasicParsing -TimeoutSec 2).Content -match '"libraries"' } catch { }
    if ($svs) { Stop-Port $api; Stop-Port $web }
}
Write-Host "끝."
