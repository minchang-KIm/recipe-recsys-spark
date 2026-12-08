#!/bin/bash
# Hadoop 없이 Spark local 모드로 전체 단계를 차례로 실행한다. 표본 데이터로 파이프라인을 확인하거나
# 새 데이터로 데모 파일까지 만들 때 쓴다.
#   사용: bash pipeline/run_all_local.sh <RAW_interactions.csv와 RAW_recipes.csv가 있는 폴더>
# 결과: work/results (JSON, CSV, 그림), work/results/demo_export, work/demo_data (웹 데모용 파일)
# 인자를 바꾸려면 환경 변수를 쓴다. 기본값은 표본 데이터에 맞춘 작은 값이다.
#   KS=10,20 (KMeans 군집 수 후보)  VAL_N=2000 (모델 선택용 검증 사용자 수)  TREE_REPS=1 (교차검증 반복)
#   BENCH_N=500 (조인 대 pandas UDF 비교 사용자 수)  MIN_CNT=5 (데모에 넣을 레시피의 최소 평가 수)
# 보고서 본실험 인자: KS=10,20,30,40 VAL_N=10000 TREE_REPS=3 BENCH_N=5000 (클러스터에서 실행)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SRC=$(realpath "${1:?CSV 폴더를 지정하세요 (예: data/sample)}")
export RECSYS_HOME=${RECSYS_HOME:-$ROOT/work}
export RECSYS_BASE=${RECSYS_BASE:-file://$RECSYS_HOME/recsys}
LOG=$RECSYS_HOME/logs
mkdir -p "$RECSYS_HOME/recsys/raw" "$LOG"
cp "$SRC/RAW_interactions.csv" "$SRC/RAW_recipes.csv" "$RECSYS_HOME/recsys/raw/"
T0=$SECONDS

step() {
  local s=$1; shift
  local name=${s%.py} t=$SECONDS
  [ "$s" = 25_perf.py ] && name+=_$1
  printf '== %s %s\n' "$s" "$*"
  if ! bash "$ROOT/pipeline/run_local.sh" "$ROOT/pipeline/$s" "$@" > "$LOG/$name.log" 2>&1; then
    echo "   실패. 로그: $LOG/$name.log"; tail -n 30 "$LOG/$name.log"; exit 1
  fi
  grep -E '^(== |   [^ ]|PERF)' "$LOG/$name.log" | head -n 14 || true
  printf '   [%d초]\n' $((SECONDS - t))
}

step 10_ingest_eda.py
step 12_sql_queries.py
step 15_review_text.py
step 18_recipe_text.py "${KS:-10,20}"
step 19_validation.py "${VAL_N:-2000}"
step 20_experiment.py 0
step 30_tree.py 3 "${TREE_REPS:-1}"
step 35_explain.py
step 36_tree_recency.py 3 "${TREE_REPS:-1}"
step 25_perf.py scale 1
step 25_perf.py bench "${BENCH_N:-500}"
echo "== 47_gap_similarity.py, 40_plots.py, 45_explain_plots.py, 46_recency_plots.py"
for f in 47_gap_similarity 40_plots 45_explain_plots 46_recency_plots; do
  python3 "$ROOT/pipeline/$f.py" > "$LOG/$f.log" 2>&1 || { tail -n 30 "$LOG/$f.log"; exit 1; }
done
echo "   그림 $(ls "$RECSYS_HOME"/results/fig_*.png | wc -l)개"
step 50_export_demo.py
echo "== demo/build_data.py"
python3 "$ROOT/demo/build_data.py" --export "$RECSYS_HOME/results/demo_export" --out "$RECSYS_HOME/demo_data" \
  --recency "$RECSYS_HOME/results/tree_recency.json" --min-cnt "${MIN_CNT:-5}" > "$LOG/build_data.log" 2>&1 || { tail -n 30 "$LOG/build_data.log"; exit 1; }
tail -n 3 "$LOG/build_data.log"
# 비슷한 사람 화면의 가상 인물: PERSONAS에 Nemotron-Personas-Korea parquet 경로를 주면 쓰고, 없으면 번호로 된 이름을 만든다
python3 "$ROOT/demo/build_people.py" --export "$RECSYS_HOME/results/demo_export" --out "$RECSYS_HOME/demo_data" \
  --personas "${PERSONAS:-none}" --n "${PEOPLE_N:-6000}" > "$LOG/build_people.log" 2>&1 || { tail -n 30 "$LOG/build_people.log"; exit 1; }
tail -n 2 "$LOG/build_people.log"
printf '모든 단계 완료 [%d초]. 데모 확인: cp -r docs /tmp/demo && cp %s/demo_data/* /tmp/demo/data/ && python3 -m http.server -d /tmp/demo 8000\n' \
  $((SECONDS - T0)) "$RECSYS_HOME"
