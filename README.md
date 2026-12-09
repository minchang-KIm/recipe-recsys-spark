# 냉장고 레시피 추천: 평가 기록 규모에 따른 추천 기법 비교

Food.com 평가 1,132,367건으로 인기 기반, 콘텐츠 기반, 협업 필터링(ALS) 추천을 만들고, 평가 기록이 많고 적은 사용자에게 어느 기법이 맞는지 비교했다. 사용자 특성 11개로 기법을 고르는 Decision Tree도 만들어 시험했다. Docker로 띄운 Hadoop 3.5.0 클러스터(Master 1대, Slave 3대)에서 PySpark 4.1.1을 YARN 위에 올려 실행했고, 학습한 모델은 브라우저에서 바로 계산하는 웹 데모로 옮겼다.

대학원 「고급빅데이터관리론」 기말 프로젝트 "사용자별 취향 정보에 따른 레시피 추천 기법의 성능 비교 및 선택적 적용 방안 분석"의 코드, 실행 기록, 결과를 담은 저장소다.

**웹 데모: https://minchang-kim.github.io/recipe-recsys-spark/**

![웹 데모 화면](assets/demo.png)

시연 영상(2분 18초): [assets/demo-video.mp4](assets/demo-video.mp4). 웹 데모를 Chrome에서 스크립트로 조작하며 녹화했다.

## 웹 데모

서버 없이 GitHub Pages의 정적 파일만으로 돈다. 클러스터에서 학습한 모델 값(ALS 레시피 요인, 콘텐츠 기반 사전과 IDF, 레시피별 인기 점수, 기법 선택 기준 트리)을 파일로 내보냈고, 추천 점수는 브라우저의 JavaScript가 계산한다.

- 냉장고: 한국 마트 식재료 170개 가운데 가진 재료를 고른다. Food.com 재료 문자열 14,942종을 이 식재료에 대응시켰고(레시피 재료 등장의 99.4%), 지금 냉장고 재료로 재료를 모두 갖춘 레시피만 데모 레시피 42,289개 중에서 고른다.
- 이 재료가 있으면: 재료 하나만 없는 레시피를 채워 줄 식재료를 추천 목록 위에 보여 준다(지금 목록 위 8개에 새로 들어올 요리 수, 더 만들 수 있는 요리 수 순). 고르면 그 재료까지 있을 때 만들 수 있는 요리로 순위가 바뀌고, 고른 재료는 파란색으로 표시된다.
- 재료 1~2개 모자라도 보기: 켜면 더 사야 할 식재료가 두 가지까지인 레시피도 같은 점수로 함께 줄 세우고, 카드에 몇 개가 모자란지와 없는 재료를 표시한다. 카드마다 4점 이상 준 사람 수도 보여 준다.
- 만들었어요, 안 먹어요: 요리에 별점을 주면 기록에 들어가고 추천이 다시 계산된다. 안 먹는 요리는 숨기면 어느 목록에도 다시 나오지 않고, 숨긴 요리 목록에서 되돌릴 수 있다.
- 추천 기법 고르기: 보고서 2-6-5의 선택 기준(평가 수와 다음 평가까지의 간격을 쓴 가중 트리)으로 기법을 고른다. 평가 수와 다시 온 날(같은 날, 1~1,129일 뒤, 1,130일 이상 뒤)에 따라 어떤 기법이 쓰이는지 표로 보여 주고 내 위치를 표시한다. 표의 칸이나 '실험 결과'를 누르면 이 표의 근거(평가 수 구간과 다시 평가한 시점별 세 기법의 NDCG@10, 선택 기준의 교차검증 결과, 트리 규칙)가 창으로 뜬다.
- 왜 이 요리인가: 인기 기반은 4점 이상 준 사람 수와 그 요리를 좋아한 사람을, 콘텐츠 기반은 내가 좋아한 요리와 겹치는 재료·태그를, 협업 필터링은 사람 지도에서 내 위치, 나와 입맛이 비슷한 사람 6명, 그 사람이 좋아한 요리(처음 써 보는 재료 표시)를 보여 준다.
- 비슷한 사람: 학습 구간에서 4점 이상 평가가 5건 이상인 사용자 6,000명에게 NVIDIA Nemotron-Personas-Korea(CC BY 4.0)의 가상 인물을 한 명씩 짝지었다. 좋아한 요리의 음식 범주와 인물의 음식 취향 문장이 맞도록 골랐고, 화면에 가상 인물이라고 표시한다. ALS 사용자 요인의 코사인 유사도가 큰 300명을 입맛이 가까운 사람으로 추리고, 그 안에서 같은 요리를 좋아했는지(덜 알려진 요리일수록 크게)와 코사인 유사도를 더한 점수로 6명을 고른다.
- 사람 지도: 6,000명의 ALS 사용자 요인을 t-SNE로 펼친 지도에 내 위치를 찍는다. 내 위치는 내 요인과 코사인 유사도가 가장 큰 10명의 자리를 유사도로 가중 평균한 곳이어서, 별점을 바꾸면 내 점과 입맛이 가까운 사람, 비슷한 6명이 함께 바뀐다. 마우스를 올리면 그 근처를 어안 렌즈처럼 벌려 크게 보여 주고 사람 이름을 띄운다.
- 예시 사용자 '내 냉장고': 같은 냉장고로 세 가지 기록(기록 0건, 평가 1건과 같은 날, 평가 6건과 7일 뒤)을 불러온다. 차례로 인기 기반, 콘텐츠 기반, 협업 필터링이 선택된다.

기록은 그 브라우저의 localStorage에만 저장된다.

브라우저 계산이 Spark 결과와 같은지는 세 가지로 확인했다.

- 폴드인은 Spark ALS(implicit)가 사용자 요인을 갱신하는 식 `(YᵀY + α Σ y yᵀ + λ·n I) x = (1 + α) Σ y`를 그대로 푼다. 학습 사용자 500명에서 이 식으로 푼 요인과 Spark 요인의 최대 차이는 1.45e-08이다(results/logs/50_export_demo.log).
- 데모용으로 다시 학습한 ALS의 추천 목록은 보고서 본실험 결과와 표본 300명에서 100% 같다.
- `tests/check_demo.py`가 브라우저 계산(선택 기준이 고른 기법, 폴드인 요인, 냉장고 후보에서 세 기법의 상위 8개, 추천 식재료, 비슷한 사람 6명, 사람 지도의 내 위치)을 numpy로 따로 계산한 값과 비교하고, 별점 저장, 숨기기와 되돌리기, 다시 온 날 바꾸기, 재료 1~2개 모자라도 보기, 실험 결과 창, 지도의 마우스 렌즈를 화면에서 확인한다.

## 결과

테스트 구간(각 사용자의 시간순 마지막 20%)에 4점 이상 평가가 있는 사용자 52,256명으로 평가했다.

| 기법 | NDCG@10 (95% 신뢰구간) | Recall@10 | 적중률 | 추천된 레시피 종류 |
|---|---|---|---|---|
| 인기 기반 | 0.0105 (0.0099~0.0111) | 0.0194 | 3.41% | 48 (0.02%) |
| 협업 필터링 (ALS, rank 8) | 0.0087 (0.0082~0.0093) | 0.0143 | 2.84% | 135 (0.06%) |
| 콘텐츠 기반 (재료·태그 TF-IDF) | 0.0027 (0.0023~0.0030) | 0.0040 | 0.51% | 105,173 (45.4%) |

- 전체로는 인기 기반이 가장 높았다. 세 기법끼리 비교한 차이의 95% 신뢰구간은 모두 0을 포함하지 않았다.
- 평가 1~2건인 사용자는 인기 기반이 유의하게 높았다(평가 1건: 인기 기반 0.0104, ALS 0.0066). 평가가 3건 이상인 구간에서는 두 기법 차이의 95% 신뢰구간이 모두 0을 포함했고, 10건 이상에서는 ALS 평균이 조금 높았다(50건 이상: ALS 0.0212, 인기 기반 0.0208).
- 콘텐츠 기반은 정확도가 가장 낮았지만 추천한 레시피 종류가 다른 두 기법보다 훨씬 넓었다.
- 세 기법 모두 테스트 레시피를 하나도 맞히지 못한 사용자가 95.3%였다. 사용자마다 가장 정확했던 기법을 사후에 고르면 NDCG@10이 0.0173(+64%)까지 오른다.
- 사용자 특성으로 기법을 고르는 Decision Tree 6종(특성 조합 3개 × 가중치 유무)은 5묶음 교차검증 3회에서 모두 인기 기반 단일 적용을 넘지 못했다. 가중치 없는 트리는 -2.7~-7.9%, 1·2위 기법의 NDCG 차이로 가중한 트리는 -0.5~-1.3%였다. 기법 사이에 승패가 갈려 라벨을 만들 수 있는 사용자가 2,374명(4.5%)뿐이었다.
- 원인은 정답 184,021쌍을 하나씩 분석해 확인했다(`35_explain.py`). 정답 가운데 인기 10위 안의 레시피는 1.0%뿐이고 63.1%는 인기 1만 위 밖이거나 학습 구간에 없던 레시피였다. 인기 기반은 인기 10위 안의 정답 1,806쌍을 모두 맞혔다. ALS는 추천의 87.4%가 인기 300위 안이어서 추천 10개 중 평균 5.2개가 인기 기반과 같았다.
- 콘텐츠 기반이 1위로 추천한 레시피는 사용자 프로필과의 코사인 유사도가 평균 0.53인데 실제 정답은 0.04였다. 정답의 58.1%는 프로필과 겹치는 재료·태그가 없었다. 다만 콘텐츠 기반이 맞힌 270쌍 중 269쌍은 다른 두 기법이 맞히지 못한 정답이었다.
- 평가가 1~2건이고 다음 평가를 같은 날 이어서 남긴 사용자 4,900명에서는 콘텐츠 기반(0.0173)이 인기 기반(0.0054)의 3.2배였다. 하루 이상 지나서 평가한 21,488명에서는 인기 기반(0.0113)이 가장 높았다.
- 다음 평가까지의 간격(학습 구간의 마지막 평가일부터 평가 구간의 첫 평가일까지의 날 수)을 Decision Tree의 입력에 추가하면(`36_tree_recency.py`) 같은 교차검증에서 평가 수 + 간격 트리가 +10.9%(95% 신뢰구간 +6.7~+15.2%), 특성 11개 + 간격 트리가 +12.0% 높았다. 이득의 95%는 같은 날 구간에서 나왔다. 최종 트리의 규칙은 보고서 표와 같다. 같은 날이면 평가 1~8건은 콘텐츠 기반, 9~15건은 ALS, 16건 이상은 인기 기반이다. 1~1,129일 뒤면 1~3건은 인기 기반, 4건 이상은 ALS이고, 1,130일 이상 뒤면 인기 기반이다. 기록이 없으면 인기 기반이다.
- 리뷰 분류기(로지스틱 회귀, 단어와 bigram) 검증 AUC는 0.9925였다. 별점 없이 남긴 0점 리뷰의 66.4%를 긍정으로 분류해서 0점은 선호 신호로 쓰지 않았다.
- 콘텐츠 기반 점수 계산을 DataFrame 조인에서 브로드캐스트 + pandas UDF로 바꿔 사용자 5,000명 기준 104.2초를 3.5초로 줄였다(29.9배, 추천 일치 99.9%). 실행기를 1개에서 3개로 늘리면 리뷰 토큰화는 2.1배, UDF 계산은 1.4배 빨라졌고 ALS 학습은 그대로였다.

![평가 수 구간별 NDCG@10](results/figures/fig_e_bucket.png)

![평가 수와 다음 평가까지의 간격별 NDCG@10, 간격을 추가한 선택 기준의 효과](results/figures/fig_n_recency.png)

그림 전체는 `results/figures`, 수치는 `results/*.json`에 있다.

## 처리 흐름

![처리 흐름](results/figures/fig_0_pipeline.png)

| 단계 | 스크립트 (pipeline/) | 하는 일 | 결과 (results/) |
|---|---|---|---|
| 적재·점검 | 10_ingest_eda.py | CSV를 Parquet로 바꾸고 결측·중복, 기초 통계 확인 | eda.json |
| 질의 | 12_sql_queries.py | Spark SQL 질의 6종 | sql/ |
| 리뷰 텍스트 | 15_review_text.py | 토큰화, IDF, 로지스틱 회귀로 리뷰 어조 분류 | review_text.json |
| 레시피 텍스트 | 18_recipe_text.py | 단어·재료·태그 벡터화, KMeans 군집 | recipe_text.json |
| 모델 선택 | 19_validation.py | 검증 분할로 ALS 설정과 콘텐츠 기반 변형 선택 | validation.json |
| 비교 실험 | 20_experiment.py | 세 기법의 추천과 사용자별 NDCG@10, Recall@10, 사용자 특성 | experiment.json, user_table.csv |
| 선택 기준 | 30_tree.py | 사용자 특성으로 기법을 고르는 Decision Tree, 교차검증과 부트스트랩 | tree.json, bucket_ci.json |
| 결과 해석 | 35_explain.py | 정답의 인기 순위, 기법별 정답 순위, 프로필과의 유사도, 추천·적중의 겹침, 사용자 유형별 적중률 | explain.json, explain_pairs.csv.gz, explain_users.csv |
| 간격 트리 | 36_tree_recency.py | 다음 평가까지의 간격을 추가한 Decision Tree의 교차검증, 기존 트리와 대조 | tree_recency.json, tree_recency_oof_ndcg.csv |
| 유사도 집계 | 47_gap_similarity.py | 다음 평가까지의 간격별로 정답과 프로필의 유사도 집계 (pandas) | gap_similarity.json |
| 별점·반복 기록 | 48_rating_repeat.py, 49_rating_plots.py | 별점 높낮이와 같은 요리 반복의 영향, 무작위로 10개를 고를 때의 기준선, 한식 레시피 수 (pandas) | rating_repeat.json, figures/fig_o_rating.png |
| 성능 | 25_perf.py | 실행기 1~3개 실행 시간, 조인 대 pandas UDF | perf_*.json |
| 시각화 | 40_plots.py, 45_explain_plots.py, 46_recency_plots.py, 49_rating_plots.py | matplotlib, seaborn 그림 16종 | figures/ |
| 데모 내보내기 | 50_export_demo.py | 본실험과 같은 학습 구간·설정으로 모델을 다시 만들어 저장 | demo_export/ |
| 데모 데이터 | demo/build_data.py | 한국 식재료 대응, 웹 데모 파일 생성 | docs/data/ |

`pipeline/recsys_common.py`에 단계들이 함께 쓰는 함수(사용자별 시간순 분할, 상위 K개 추천, 평가 지표, 콘텐츠 기반 pandas UDF)가 있다.

## 재현

### 준비

- Java 17 또는 21 (Spark 4.1.1), Python 3.12
- `pip install -r requirements.txt`
- 데이터: Kaggle의 "Food.com Recipes and User Interactions" 데이터셋에서 `RAW_interactions.csv`, `RAW_recipes.csv`를 받아 `data/raw/`에 둔다.

### 한 대에서 실행 (Hadoop 없이 Spark local 모드)

```bash
python pipeline/make_sample.py data/raw data/sample   # 사용자 4% 표본 (평가 49,588건, 레시피 38,458건)
bash pipeline/run_all_local.sh data/sample
```

모든 단계를 차례로 실행하고 `work/results`에 결과 JSON·CSV·그림을, `work/demo_data`에 웹 데모 파일을 만든다. 단계별 로그는 `work/logs`에 남는다. 표본에 맞춰 군집 수 후보, 검증 사용자 수, 교차검증 반복을 줄여 두었고 환경 변수로 바꿀 수 있다(스크립트 머리 주석 참고). 비슷한 사람 화면의 가상 인물은 `PERSONAS`에 Nemotron-Personas-Korea parquet 경로를 주면 쓰고, 주지 않으면 번호로 된 이름을 만든다. 이 저장소를 새로 받아 표본으로 끝까지 돌려 본 시간은 2코어 클라우드 작업 공간에서 9~11분이었다. 전체 데이터는 클러스터에서만 실행했다.

만든 데모 파일은 다음처럼 띄우고 검사할 수 있다. 표본으로 만든 데모는 발표용 예시의 기법 이름이 전체 데이터와 다르므로 `DEMO_SAMPLE=1`로 브라우저 계산과 numpy 계산의 비교, 화면 동작만 확인한다.

```bash
cp -r docs /tmp/demo && cp work/demo_data/* /tmp/demo/data/
DEMO_DOCS=/tmp/demo DEMO_SAMPLE=1 python tests/check_demo.py
```

단계 하나만 돌릴 때는 `bash pipeline/run_local.sh pipeline/<스크립트> [인자]`를 쓴다. 스크립트는 `RECSYS_BASE`(HDFS 대신 쓸 경로)와 `RECSYS_HOME`(결과 폴더)만 바꿔 클러스터와 같은 코드로 돈다.

### 클러스터에서 실행 (보고서 본실험)

1. 클러스터: `cluster/docker`에 노드 이미지와 컨테이너 4대 구성이 있다. Dockerfile과 docker-compose.yml은 실험에 쓴 이미지의 빌드 기록(`docker history`)과 컨테이너 설정(`docker inspect`)을 옮겨 적은 것이고, 이 파일로 다시 만들어 보지는 않았다. Hadoop 설정은 `cluster/docker/config`에 있다(HDFS 복제 3, NodeManager당 4096MB·2코어).
   ```bash
   cd cluster/docker   # hadoop-3.5.0.tar.gz를 이 폴더에 받아 둔다
   docker compose up -d --build
   docker exec -u ubuntu hw2-master bash -lc "hdfs namenode -format"   # 처음 한 번만
   ```
2. 노드 준비: 모든 노드에서 `cluster/setup/02_install_python.sh`(root, Master는 `master` 인자), Master에서 `01_start_hadoop.sh`(HDFS·YARN 시작), `03_spark_setup.sh`(Spark jar 묶음을 HDFS에 올리고 YARN에서 시험 실행). Spark는 JDK 21로, Hadoop 데몬은 JDK 25로 돈다(`run_spark.sh` 주석 참고).
3. Master의 `~/project`에 `pipeline/`의 파일을, `~/project/data`에 원본 CSV를 두고 차례로 실행한다.
   ```bash
   hdfs dfs -mkdir -p /project/recsys/raw && hdfs dfs -put -f ~/project/data/RAW_*.csv /project/recsys/raw/
   bash ~/project/run_spark.sh ~/project/10_ingest_eda.py
   bash ~/project/run_spark.sh ~/project/12_sql_queries.py
   bash ~/project/run_spark.sh ~/project/15_review_text.py
   bash ~/project/run_spark.sh ~/project/18_recipe_text.py 10,20,30,40
   EMEM=1200m EOVER=1800m bash ~/project/run_spark.sh ~/project/19_validation.py 10000
   EMEM=1200m EOVER=1800m bash ~/project/run_spark.sh ~/project/20_experiment.py 0
   bash ~/project/run_spark.sh ~/project/30_tree.py 3 3
   EMEM=1200m EOVER=1800m bash ~/project/run_spark.sh ~/project/35_explain.py
   EMEM=1200m EOVER=1800m bash ~/project/run_spark.sh ~/project/36_tree_recency.py
   python3 ~/project/47_gap_similarity.py
   for r in 1 2; do for n in 1 2 3; do NEXEC=$n EMEM=1200m EOVER=1800m bash ~/project/run_spark.sh ~/project/25_perf.py scale $r; done; done
   EMEM=1200m EOVER=1800m bash ~/project/run_spark.sh ~/project/25_perf.py bench 5000
   python3 ~/project/40_plots.py && python3 ~/project/45_explain_plots.py && python3 ~/project/46_recency_plots.py
   bash ~/project/run_spark.sh ~/project/50_export_demo.py
   ```

   48·49는 결과 파일과 데모 데이터를 함께 읽는 후처리라 저장소 루트에서 실행한다: `RECSYS_HOME=. python3 pipeline/48_rating_repeat.py && RECSYS_HOME=. python3 pipeline/49_rating_plots.py`
   pandas UDF를 쓰는 단계는 파이썬 작업 프로세스가 JVM 밖 메모리를 쓰므로 `EMEM`, `EOVER`로 실행기 메모리를 나눴다.

실험할 때는 Windows의 WSL 창에서 `cluster/runner/runner.sh`를 띄워 두고 PowerShell의 `go.ps1 -Step <단계>`로 단계를 하나씩 실행했다. 러너는 `cluster/runner/steps/<단계>.cmds`의 명령을 컨테이너 안에서 실행하면서 화면을 캡처하고 로그와 종료 코드를 남긴다. 실제로 실행한 명령은 이 단계 파일에, 출력은 `results/logs`에, 화면 캡처는 `results/evidence`에 있다. 실패한 첫 실행(07_validation_fail1: 실행기에 공통 모듈이 배포되지 않아 생긴 오류)과 고치기 전 실행(이름에 _run1, _run2가 붙은 파일)의 기록도 그대로 두었다. 35_explain.py는 구간별 신뢰구간 계산을 추가한 뒤와 화면 출력의 제목을 고친 뒤에 다시 실행했고(2차와 최종 실행의 결과 수치는 같다), 36_tree_recency.py는 그래프를 고친 뒤 한 번 더 실행했다. 러너를 그대로 쓰려면 작업 폴더에 `scripts/`(pipeline, cluster/setup, cluster/runner의 파일)와 `scripts/steps/`(단계 파일)를 만들어 둔다.

### 데모 데이터 다시 만들기

```bash
python demo/build_data.py --export <demo_export 폴더> --recency results/tree_recency.json --out docs/data
python demo/build_people.py --export <demo_export 폴더> --personas <Nemotron-Personas-Korea parquet> --out docs/data
python -m http.server -d docs 8000   # http://localhost:8000
python tests/check_demo.py           # pip install playwright && python -m playwright install chromium
```

`50_export_demo.py`가 만든 `demo_export` 폴더(약 45MB, 저장소에는 넣지 않음)와 Nemotron-Personas-Korea의 첫 번째 파일(`data/train-00000-of-00009.parquet`)을 위 명령에 기본 설정으로 넣으면 이 저장소의 `docs/data`와 바이트 단위로 같은 파일이 나온다. 인물 파일 없이 `--personas none`을 주면 번호로 된 이름(이웃0001 등)만 만든다.

### 새 데이터로 실행

입력은 원본과 같은 열을 가진 CSV 두 개다. 쓰는 열은 다음과 같다.

- `RAW_interactions.csv`: `user_id`, `recipe_id`, `date`(YYYY-MM-DD), `rating`(1~5, 별점 없이 리뷰만 남긴 경우 0), `review`
- `RAW_recipes.csv`: `id`, `name`, `minutes`, `submitted`, `tags`, `ingredients`, `n_ingredients`, `n_steps`, `steps`, `description` (`tags`, `ingredients`, `steps`는 `['a', 'b']` 꼴의 목록 문자열)

이 형식으로 맞춘 폴더를 `bash pipeline/run_all_local.sh <폴더>`에 넣으면 실험 결과와 데모 파일이 함께 나온다(가상 인물을 쓰려면 `PERSONAS=<parquet 경로>`). `work/demo_data`의 파일을 `docs/data`에 덮어쓰면 데모가 새 데이터로 돈다.

데모의 재료 대응은 `demo/ko_items.py`에 있다. 식재료마다 화면 이름, 분류, 단위, 1회 사용량, 아이콘과 함께 영어 재료 문자열을 고르는 정규식(포함·제외)을 적는다. 대응하지 못한 재료가 있는 레시피는 데모에서 빠지므로(`--max-missing-unmapped`로 조절) 다른 데이터에서는 `build_data.py`가 출력하는 대응 비율과 자주 나오는 미대응 재료를 보고 규칙을 늘린다. 군집과 태그의 한국어 이름은 `demo/tag_ko.py`에 있다.

## 저장소 구성

```
pipeline/   Spark 단계 스크립트, 실행 스크립트(run_spark.sh: YARN, run_local.sh·run_all_local.sh: local 모드)
cluster/    docker/ 노드 이미지·컨테이너 구성·Hadoop 설정
            setup/  노드 준비, 클러스터 시작·복구, 표본 만들기
            runner/ 단계 실행 러너, 화면 캡처, 단계 파일(steps/*.cmds)
results/    본실험 결과(JSON, CSV), figures/ 그림, sql/ 질의 결과, logs/ 실행 로그·종료 코드, evidence/ 화면 캡처
demo/       데모 데이터 생성(build_data.py, build_people.py), 한국 마트 식재료 대응(ko_items.py), 군집·태그 이름(tag_ko.py)
docs/       웹 데모 (GitHub Pages). index.html, js/(model.js 추천 계산, app.js 화면), css/, data/, icons/
tests/      check_demo.py: 브라우저 계산과 numpy 계산 비교, 화면 동작 확인
```

## 한계

- 평가가 1건뿐인 사용자(73.4%)는 시간순 분할을 할 수 없어 평가에서 빠졌다.
- 사용자별 시간순 분할이라 다른 사용자의 더 늦은 평가가 학습에 들어갈 수 있다.
- 가중 트리는 비가중 트리 결과를 본 뒤 추가한 변형이다. 그래서 여섯 가지를 모두 보고했다.
- 다음 평가까지의 간격은 방문 시점이 아니라 평가한 날짜로 계산했다. 평가 기록에 날짜만 있어 같은 날 남긴 평가들의 앞뒤는 알 수 없다. 간격을 넣은 트리는 평가 결과를 본 뒤에 세운 가설이다.
- 웹 데모의 기법 선택은 간격을 추가한 트리(평가 수 + 간격, 가중)를 쓴다. 데모에서는 다시 온 날을 직접 고르고(1~1,129일 뒤는 7일 뒤, 1,130일 이상 뒤는 1,461일 뒤로 계산), 학습에 쓴 간격은 평가 날짜로 계산한 값이다.
- 데모는 2018년까지의 학습 구간 모델을 고정해 쓴다. 비슷한 사람 화면의 인물은 실제 사용자 기록에 짝지은 가상 인물이며, 사람마다 최근에 좋아한 요리 8개까지만 담았다.

## 출처와 라이선스

코드는 MIT 라이선스. 데이터 출처(Majumder et al., EMNLP-IJCNLP 2019)와 아이콘·차트 라이브러리·글꼴의 라이선스는 [NOTICE.md](NOTICE.md)에 정리했다.
