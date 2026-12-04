#!/bin/bash
# HW2 실행 러너
#  - scripts/.queue/next 파일에 단계 이름이 들어오면 scripts/steps/<이름>.cmds 를 한 줄씩 실제로 실행한다.
#  - 화면에는 "[시각] 사용자@호스트:경로$ 명령" 과 실행 결과를 그대로 출력한다.
#  - 결과는 logs/<이름>.log, 종료 코드는 logs/exitcodes.tsv 에 기록한다.
# 명령 줄 문법
#   <cmd>              WSL(호스트)에서 실행
#   @master <cmd>      hw2-master 컨테이너 안에서 ubuntu 사용자로 실행 (docker exec)
#   @s1|@s2|@s3 <cmd>  각 Slave 컨테이너 안에서 실행
#   !cap <이름> [창제목] 화면에 표시하지 않고 해당 창을 evidence/<이름>.png 로 캡처
#   !open <URL>        Edge 새 창으로 URL 열기 (표시 안 함)
#   !sleep <초> / !clear / !echo <문구>
BASE=$(cd "$(dirname "$0")/.." && pwd)
Q="$BASE/scripts/.queue"; mkdir -p "$Q" "$BASE/logs" "$BASE/evidence"
settitle() { printf '\e]0;FP-RUNNER\a'; }
settitle
cd "$BASE"
# 러너는 하나만 실행한다(잠금 파일). 재시작(exec) 시에는 fd 9가 유지되어 잠금도 유지된다.
if [ -z "$FP_LOCKED" ]; then
  exec 9>/tmp/fp-runner.lock
  flock -n 9 || { echo "다른 HW2 러너가 이미 실행 중입니다. 이 창은 종료합니다."; exit 1; }
  export FP_LOCKED=1
fi
export WSL_UTF8=1
set -o pipefail
# WSL 사용자가 docker 그룹에 없어 /var/run/docker.sock 접근이 거부되므로 Docker Desktop의 Windows CLI(docker.exe)를 사용한다.
declare -A CN=([master]=hw2-master [s1]=hw2-s1 [s2]=hw2-s2 [s3]=hw2-s3)
declare -A HN=([master]=ubuntu-master [s1]=ubuntu-s1 [s2]=ubuntu-s2 [s3]=ubuntu-s3)
CAP_PS1=$(wslpath -w "$BASE/scripts/cap.ps1")

prompt() { # $1=user $2=host $3=dir $4=cmd
  printf '\e[1;33m[%s]\e[0m \e[1;32m%s@%s\e[0m:\e[1;34m%s\e[0m$ %s\n' "$(date '+%F %T')" "$1" "$2" "$3" "$4"
}

directive() { # 화면에 표시하지 않는 보조 동작
  local d=$1; shift
  case "$d" in
    cap)   local n=$1; local t=${2:-FP-RUNNER}; sleep 0.7
           powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$CAP_PS1" -Name "$n" -Title "$t" >> "$BASE/logs/capture.log" 2>&1
           echo "$(date '+%F %T') cap $n rc=$?" >> "$BASE/logs/capture.log"; settitle ;;
    open)  cmd.exe /c start "" msedge --new-window "$1" >/dev/null 2>&1 ;;
    sleep) sleep "$1" ;;
    clear) clear; settitle ;;
    echo)  printf '\e[1;36m%s\e[0m\n' "$*" ;;
  esac
}

run_step() {
  local name=$1 file="$BASE/scripts/steps/$1.cmds" log="$BASE/logs/$1.log" worst=0
  [ -f "$file" ] || { echo "no step $file"; return 1; }
  : > "$log"; clear; settitle
  local -a LINES; mapfile -t LINES < "$file"
  for line in "${LINES[@]}"; do
    line=${line%$'\r'}
    [[ -z "$line" || "$line" == \#* ]] && continue
    if [[ "$line" == '!echo '* ]]; then printf '\e[1;36m%s\e[0m\n' "${line:6}"; continue; fi
    if [[ "$line" == \!* ]]; then eval "directive ${line:1}" </dev/null; continue; fi
    local target=host cmd="$line"
    if [[ "$line" =~ ^@(master|s1|s2|s3)\ (.*)$ ]]; then target=${BASH_REMATCH[1]}; cmd=${BASH_REMATCH[2]}; fi
    local ts; ts=$(date '+%F %T')
    if [ "$target" = host ]; then
      prompt "$USER" "$(hostname)" "~/FinalProject-Recsys" "$cmd"
      echo "[$ts] $USER@$(hostname)\$ $cmd" >> "$log"
      { set -o pipefail; eval "$cmd"; } </dev/null 2>&1 | tee -a "$log"; rc=${PIPESTATUS[0]}
    else
      prompt ubuntu "${HN[$target]}" "~" "$cmd"
      echo "[$ts] ubuntu@${HN[$target]}\$ $cmd   (docker.exe exec -u ubuntu ${CN[$target]} bash -lc)" >> "$log"
      docker.exe exec -u ubuntu -w /home/ubuntu "${CN[$target]}" bash -lc "set -o pipefail; $cmd" </dev/null 2>&1 | tee -a "$log"; rc=${PIPESTATUS[0]}
    fi
    printf '%s\t%s\t%s\t%s\t%s\n' "$ts" "$name" "$target" "$rc" "$cmd" >> "$BASE/logs/exitcodes.tsv"
    echo "[exit=$rc]" >> "$log"
    if [ "$rc" -ne 0 ]; then printf '\e[1;31m[exit code %s]\e[0m\n' "$rc"; worst=$rc; fi
  done
  return $worst
}

clear
echo "HW2 runner ready: $BASE"
echo "user=$USER host=$(hostname) docker=$(command -v docker || echo docker.exe)"
while true; do
  if [ -f "$Q/next" ]; then
    name=$(tr -d '\r\n' < "$Q/next"); rm -f "$Q/next" "$Q/done"
    if [ "$name" = "__reload__" ]; then exec bash "$BASE/scripts/runner.sh"; fi
    run_step "$name"; rc=$?
    echo "$name $rc $(date '+%F %T')" > "$Q/done"
  fi
  sleep 0.5
done
