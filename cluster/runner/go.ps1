# Sync scripts into the master container (~/project), ask the runner to execute a step, and wait until it finishes.
param([string]$Step, [int]$Timeout = 540)
$B = Split-Path -Parent $PSScriptRoot   # 작업 폴더 (이 스크립트는 <작업 폴더>\scripts 에 둔다)
docker exec -u ubuntu hw2-master mkdir -p /home/ubuntu/project/logs /home/ubuntu/project/results /home/ubuntu/project/data | Out-Null
foreach ($f in Get-ChildItem "$B\scripts\*" -File -Include *.py, *.sh) {
  docker cp $f.FullName "hw2-master:/home/ubuntu/project/$($f.Name)" | Out-Null
  docker exec hw2-master sed -i 's/\r$//' "/home/ubuntu/project/$($f.Name)"
  docker exec hw2-master chmod 755 "/home/ubuntu/project/$($f.Name)"
}
if ($Step) {
  Remove-Item "$B\scripts\.queue\done" -ErrorAction SilentlyContinue
  [IO.File]::WriteAllText("$B\scripts\.queue\next", $Step)
  $t = 0
  while (-not (Test-Path "$B\scripts\.queue\done") -and $t -lt $Timeout) { Start-Sleep 3; $t += 3 }
  if (Test-Path "$B\scripts\.queue\done") { "DONE: " + (Get-Content "$B\scripts\.queue\done") } else { "STILL RUNNING after $t s" }
  "FreeGB_C=" + [math]::Round((Get-PSDrive C).Free/1GB,1)
}
