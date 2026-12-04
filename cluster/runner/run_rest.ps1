# 남은 단계를 차례로 실행한다. 어느 단계의 종료 코드가 0이 아니면 거기서 멈춘다.
param([string[]]$Steps = @('08_experiment', '09_tree', '10_perf', '11_plots'))
$B = Split-Path -Parent $PSScriptRoot   # 작업 폴더 (이 스크립트는 <작업 폴더>\scripts 에 둔다)
foreach ($s in $Steps) {
  $r = powershell -ExecutionPolicy Bypass -File "$B\scripts\go.ps1" -Step $s -Timeout 5400
  $r | ForEach-Object { "$(Get-Date -Format HH:mm:ss) $_" }
  $done = Get-Content "$B\scripts\.queue\done" -ErrorAction SilentlyContinue
  if (-not $done -or ($done -split ' ')[1] -ne '0') { "STOP at $s : $done"; break }
}
"ALL DONE $(Get-Date -Format HH:mm:ss)"
