#!/bin/bash
# Hadoop 없이 Spark local 모드로 파이프라인 단계 하나를 실행한다.
#   사용: bash pipeline/run_local.sh pipeline/10_ingest_eda.py [인자...]
# 스크립트는 HDFS 경로 대신 RECSYS_BASE를, 결과 폴더로 RECSYS_HOME/results를 쓴다(recsys_common.py).
# 환경 변수
#   RECSYS_HOME     결과(results/)를 둘 폴더. 기본: <저장소>/work
#   RECSYS_BASE     HDFS 대신 쓸 작업 경로. 기본: file://$RECSYS_HOME/recsys
#   RECSYS_SHUFFLE  셔플 파티션 수. 기본 8
#   CORES           local 모드 코어 수. 기본: 전부(*)
#   DMEM            드라이버 메모리. 기본 4g
ROOT=$(cd "$(dirname "$0")/.." && pwd)
export RECSYS_HOME=${RECSYS_HOME:-$ROOT/work}
export RECSYS_BASE=${RECSYS_BASE:-file://$RECSYS_HOME/recsys}
export RECSYS_SHUFFLE=${RECSYS_SHUFFLE:-8}
export PYSPARK_PYTHON=${PYSPARK_PYTHON:-python3}
S=$(realpath "${1:?실행할 스크립트를 지정하세요}"); shift
mkdir -p "$RECSYS_HOME"
cd "$ROOT/pipeline"
exec spark-submit --master "local[${CORES:-*}]" --driver-memory "${DMEM:-4g}" \
  --conf spark.ui.enabled=false --conf spark.ui.showConsoleProgress=false \
  --conf spark.sql.adaptive.enabled=true "$S" "$@"
