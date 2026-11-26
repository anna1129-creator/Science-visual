# SCIENCE VISUAL STUDIO 끄기: 8000(서버) · 3000(화면)을 쓰는 프로그램만 끈다.
$ports = 8000, 3000
foreach ($port in $ports) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        try { Stop-Process -Id $c.OwningProcess -Force -Confirm:$false; Write-Host "껐어요: 포트 $port (프로세스 $($c.OwningProcess))" } catch { }
    }
}
Write-Host "끝."
