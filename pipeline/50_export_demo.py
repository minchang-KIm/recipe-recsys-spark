# -*- coding: utf-8 -*-
# 6단계 [데모용 모델 내보내기]
#   보고서 본실험과 같은 학습 구간(각 사용자의 마지막 20%를 뺀 기록)과 19_validation.py가 고른 설정으로 모델을 다시 만들고,
#   웹 데모가 브라우저에서 그대로 계산할 수 있는 재료를 파일로 저장한다.
#     - 인기 기반: 레시피별 4점 이상 평가 수(pos)와 전체 평가 수(cnt, 사용자 특성 avg_log_pop 계산용)
#     - 협업 필터링: ALS 레시피 요인, 사용자 요인, Y^T Y (새 사용자의 요인을 브라우저에서 구하는 폴드인에 필요)
#     - 콘텐츠 기반: 재료·태그 사전(문서 빈도 3% 이하)과 IDF, 레시피별 사전 번호
#     - 군집: 레시피별 KMeans 군집 번호 (18_recipe_text.py 결과)
#     - 리뷰 분류기: 15_review_text.py와 같은 학습을 다시 해 표현별 가중치(IDF x 계수)와 절편
#   출력: <RES>/demo_export/  recipes.parquet, cb_vocab.parquet, users.parquet, review_lr.parquet, meta.json
#   다음 단계: demo/build_data.py 가 이 폴더를 읽어 웹 데모용 파일(docs/data)을 만든다.
import os, sys, json, shutil
import numpy as np, pandas as pd
from pyspark.sql import functions as F, Window
from pyspark.ml.recommendation import ALS
from pyspark.ml.feature import RegexTokenizer, NGram, CountVectorizer, IDF
from pyspark.ml.classification import LogisticRegression
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from recsys_common import get_spark, BASE, RES, K, Lap, load_split

POOL_MIN_POS = int(sys.argv[1]) if len(sys.argv) > 1 else 5     # 비슷한 사용자 후보: 학습 구간에서 4점 이상 평가가 이만큼 있는 사용자
OUT = RES + "/demo_export"
shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
spark = get_spark("recsys-50-export-demo"); lap = Lap()
cfg = json.load(open(RES + "/validation.json", encoding="utf-8"))["chosen"]
meta = {"config": cfg, "pool_min_pos": POOL_MIN_POS}

# ---------- 1. 학습 구간: 20_experiment.py와 같은 분할
x = load_split(spark)
train = x.filter("part <> 'test'").select("user_id", "recipe_id", "rating", "date").cache()
meta["n_train"] = train.count()
popall = train.groupBy("recipe_id").agg(F.count("*").alias("cnt"), F.sum((F.col("rating") >= 4).cast("int")).alias("pos"))
lap("split")

# ---------- 2. ALS: recsys_common.als_recs()와 같은 설정·시드
a = cfg["als"]
pos = train.filter("rating >= 4").select("user_id", "recipe_id", F.lit(1.0).alias("r")).cache()
model = ALS(rank=a["rank"], maxIter=10, regParam=a["reg"], implicitPrefs=True, alpha=a["alpha"], userCol="user_id",
            itemCol="recipe_id", ratingCol="r", coldStartStrategy="drop", seed=7).fit(pos)
itf = model.itemFactors.toPandas(); uf = model.userFactors.toPandas()
Y = np.vstack(itf["features"].values).astype(np.float64)
U = np.vstack(uf["features"].values).astype(np.float64)
YtY = Y.T @ Y
iid = {int(r): i for i, r in enumerate(itf["id"].values)}
uix = {int(u): i for i, u in enumerate(uf["id"].values)}
meta["als"] = {"rank": a["rank"], "alpha": a["alpha"], "reg": a["reg"], "iters": 10, "seed": 7,
               "n_items": len(itf), "n_users": len(uf), "YtY": YtY.tolist()}
lap("als")

# 검증 1) 브라우저가 쓰는 폴드인 식으로 사용자 요인을 다시 구해 Spark가 만든 요인과 비교한다.
#   Spark ALS(암묵적 피드백)의 사용자 갱신식: (Y^T Y + alpha * Σ y yᵀ + reg * n_u I) x = (1 + alpha) * Σ y   (n_u: 4점 이상 평가 수)
rng = np.random.RandomState(7)
chk = rng.choice(uf["id"].values, size=min(500, len(uf)), replace=False).astype(int)
pp = pos.join(F.broadcast(spark.createDataFrame(pd.DataFrame({"user_id": chk}))), "user_id").select("user_id", "recipe_id").toPandas()
dmax, cmin, nzero = 0.0, 1.0, 0
for u, g in pp.groupby("user_id"):
    Yu = Y[[iid[int(r)] for r in g["recipe_id"].values]]
    A = YtY + a["alpha"] * (Yu.T @ Yu) + a["reg"] * len(Yu) * np.eye(a["rank"])
    xu = np.linalg.solve(A, (1.0 + a["alpha"]) * Yu.sum(axis=0)); xs = U[uix[int(u)]]
    dmax = max(dmax, float(np.abs(xu - xs).max()))
    nu, ns = np.linalg.norm(xu), np.linalg.norm(xs)
    if nu < 1e-6 or ns < 1e-6:                         # 요인이 0에 가까운 사용자는 코사인을 정의할 수 없으므로 따로 센다
        nzero += 1; continue
    cmin = min(cmin, float(xu @ xs / (nu * ns)))
meta["check_foldin"] = {"users": int(pp["user_id"].nunique()), "max_abs_diff": dmax, "min_cosine": cmin, "near_zero": nzero}

# 검증 2) 다시 학습한 모델이 보고서 본실험의 ALS와 같은지: 20_experiment.py가 저장한 추천 목록(results/recs_als)과 비교
try:
    rep = spark.read.parquet(BASE + "/results/recs_als")
    cu = rep.select("user_id").distinct().orderBy(F.xxhash64("user_id")).limit(300).cache()
    rp = rep.join(cu, "user_id").select("user_id", "recipe_id").toPandas()
    sp = train.join(F.broadcast(cu), "user_id").select("user_id", "recipe_id").toPandas()
    seen = sp.groupby("user_id")["recipe_id"].apply(set).to_dict()
    item_ids = itf["id"].values.astype(np.int64)
    same = tot = 0
    for u, g in rp.groupby("user_id"):
        if int(u) not in uix:
            continue
        s = Y @ U[uix[int(u)]]
        o = np.lexsort((item_ids, -s))
        mine = [int(r) for r in item_ids[o[:K + 60]] if int(r) not in seen.get(u, set())][:K]
        same += len(set(mine) & set(int(r) for r in g["recipe_id"].values)); tot += len(g)
    meta["check_recs_als"] = {"users": int(rp["user_id"].nunique()), "overlap": same / max(1, tot)}
except Exception as e:                                      # 보고서 결과가 없는 환경(새 데이터)에서는 건너뛴다
    meta["check_recs_als"] = {"skipped": str(e)[:200]}
lap("als_check")

# ---------- 3. 콘텐츠 기반 사전: ItemTerms.matrix()와 같은 조건(재료·태그, 문서 빈도 max_df 이하)
N = spark.read.parquet(BASE + "/features/recipe_terms").count()
voc = spark.read.parquet(BASE + "/features/vocab")
keep = (voc.filter(F.substring("term", 1, 1).isin(list(cfg["cb"]["fields"])) & (F.col("df") <= cfg["cb"]["max_df"] * N))
        .withColumn("cidx", (F.row_number().over(Window.orderBy("tidx")) - 1).cast("int")).cache())
cbv = keep.select("cidx", "term", "df", "idf").toPandas()
cbv.to_parquet(OUT + "/cb_vocab.parquet", index=False)
rt = (spark.read.parquet(BASE + "/features/recipe_terms").select("recipe_id", F.explode("tidx").alias("tidx"))
      .join(F.broadcast(keep.select("tidx", "cidx")), "tidx").groupBy("recipe_id").agg(F.array_sort(F.collect_list("cidx")).alias("cb_terms")))
meta["cb"] = {"vocab": len(cbv), "n_recipes": int(N)}
lap("cb_vocab")

# ---------- 4. 레시피 표: 이름, 조리 시간, 재료(원문 목록), 태그, 인기 점수, 군집, 콘텐츠 기반 단어, ALS 요인
rc = spark.read.parquet(BASE + "/features/recipe_cluster")
rec = (spark.read.parquet(BASE + "/parquet/recipes")
       .select("recipe_id", "name", "minutes", "n_steps", "n_ingredients", "ingredients", "tags")
       .join(popall, "recipe_id", "left").join(rc, "recipe_id", "left").join(rt, "recipe_id", "left")
       .fillna(0, ["cnt", "pos"]).fillna(-1, ["cluster"]))
rp = rec.toPandas().sort_values("recipe_id").reset_index(drop=True)
fac = dict(zip(itf["id"].astype(int).values, itf["features"].values))
rp["factor"] = [list(map(float, fac[r])) if r in fac else None for r in rp["recipe_id"].astype(int).values]
rp["cb_terms"] = [list(map(int, v)) if v is not None else [] for v in rp["cb_terms"].values]
rp.to_parquet(OUT + "/recipes.parquet", index=False)
meta["recipes"] = {"total": len(rp), "with_factor": int(rp["factor"].notna().sum()), "with_rating": int((rp["cnt"] > 0).sum())}
lap("recipes")

# ---------- 5. 비슷한 사용자 후보: 4점 이상 평가가 POOL_MIN_POS 이상인 사용자의 요인과 최근에 좋아한 레시피
w = Window.partitionBy("user_id").orderBy(F.desc("date"), F.desc("recipe_id"))
liked = (train.filter("rating >= 4").withColumn("rn", F.row_number().over(w)).filter("rn <= 8")
         .groupBy("user_id").agg(F.collect_list(F.struct("rn", "recipe_id")).alias("lk")))
ustat = train.groupBy("user_id").agg(F.count("*").alias("n_train"), F.sum((F.col("rating") >= 4).cast("int")).alias("n_pos"),
                                     F.datediff(F.max("date"), F.min("date")).alias("span_days"))
up = ustat.filter(F.col("n_pos") >= POOL_MIN_POS).join(liked, "user_id").toPandas()
up = up[up["user_id"].astype(int).isin(set(uix))].sort_values("user_id").reset_index(drop=True)
up["liked"] = [[int(s["recipe_id"]) for s in sorted(v, key=lambda s: s["rn"])] for v in up["lk"].values]
up["factor"] = [list(map(float, U[uix[int(u)]])) for u in up["user_id"].values]
up.drop(columns=["lk"]).to_parquet(OUT + "/users.parquet", index=False)
meta["users"] = {"pool": len(up)}
lap("users")

# ---------- 6. 리뷰 어조 분류기: 15_review_text.py와 같은 자료·시드·설정으로 다시 학습
rev = spark.read.parquet(BASE + "/parquet/reviews").filter(F.length(F.trim(F.coalesce("review", F.lit("")))) > 0)
tok = RegexTokenizer(inputCol="review", outputCol="uni", pattern="[^a-z]+", minTokenLength=2, toLowercase=True)
big = NGram(n=2, inputCol="uni", outputCol="bi")
docs = big.transform(tok.transform(rev)).withColumn("tokens", F.concat("uni", "bi")).select("rating", "tokens").cache()
neg = docs.filter("rating in (1,2)").withColumn("label", F.lit(0.0))
pos_all = docs.filter("rating = 5")
n_neg, n_pos_all = neg.count(), pos_all.count()
posr = pos_all.sample(False, min(1.0, 4.0 * n_neg / n_pos_all), seed=7).withColumn("label", F.lit(1.0))
tr, te = neg.unionByName(posr).randomSplit([0.8, 0.2], seed=7)
tr = tr.cache(); te = te.cache()
c = {int(r["label"]): r["count"] for r in tr.groupBy("label").count().collect()}
tr = tr.withColumn("wt", F.when(F.col("label") == 0, F.lit(c[1] / c[0])).otherwise(F.lit(1.0)))
cv = CountVectorizer(inputCol="tokens", outputCol="tf", vocabSize=60000, minDF=20).fit(tr)
idf = IDF(inputCol="tf", outputCol="x").fit(cv.transform(tr))
feat = lambda d: idf.transform(cv.transform(d))
lr = LogisticRegression(featuresCol="x", labelCol="label", weightCol="wt", maxIter=60, regParam=0.01,
                        elasticNetParam=0.0, standardization=False).fit(feat(tr))
auc = BinaryClassificationEvaluator(labelCol="label", rawPredictionCol="rawPrediction", metricName="areaUnderROC").evaluate(lr.transform(feat(te)))
coef = lr.coefficients.toArray(); iv = idf.idf.toArray()
pd.DataFrame({"term": cv.vocabulary, "coef": coef, "idf": iv, "weight": coef * iv}).to_parquet(OUT + "/review_lr.parquet", index=False)
meta["review_lr"] = {"intercept": float(lr.intercept), "vocab": len(cv.vocabulary), "auc": float(auc), "train": {"neg": c[0], "pos": c[1]}}
lap("review_lr")

# ---------- 7. 보고서 결과 파일을 함께 넣는다 (데모의 오른쪽 그래프가 그대로 쓴다)
copied = []
for f in ["tree.json", "experiment.json", "bucket_ci.json", "recipe_text.json", "validation.json", "review_text.json", "eda.json"]:
    if os.path.exists(os.path.join(RES, f)):
        shutil.copy(os.path.join(RES, f), os.path.join(OUT, f)); copied.append(f)
meta["copied"] = copied
meta["sec"] = lap.sec
json.dump(meta, open(OUT + "/meta.json", "w"), ensure_ascii=False, indent=1)
spark.stop()

print("== 학습 구간 %d건으로 다시 학습 (ALS rank=%d alpha=%g reg=%g, 시드 7)" % (meta["n_train"], a["rank"], a["alpha"], a["reg"]))
print("== ALS 요인: 레시피 %d개, 사용자 %d명" % (meta["als"]["n_items"], meta["als"]["n_users"]))
f = meta["check_foldin"]
print("== 폴드인 검증: 사용자 %d명, Spark 요인과의 최대 차이 %.2e, 최소 코사인 %.6f (요인이 0에 가까운 사용자 %d명 제외)" % (
    f["users"], f["max_abs_diff"], f["min_cosine"], f["near_zero"]))
r = meta["check_recs_als"]
if "overlap" in r:
    print("== 보고서 ALS 추천 목록과 일치율: 사용자 %d명, %.1f%%" % (r["users"], 100 * r["overlap"]))
else:
    print("== 보고서 ALS 추천 목록 비교 생략:", r["skipped"][:80])
print("== 콘텐츠 기반 사전(재료·태그, 문서 빈도 %g 이하): %d개" % (cfg["cb"]["max_df"], meta["cb"]["vocab"]))
print("== 레시피 %d건 (ALS 요인 있음 %d, 학습 구간 평가 있음 %d)" % (meta["recipes"]["total"], meta["recipes"]["with_factor"], meta["recipes"]["with_rating"]))
print("== 비슷한 사용자 후보(4점 이상 %d건 이상): %d명" % (POOL_MIN_POS, meta["users"]["pool"]))
print("== 리뷰 분류기: 사전 %d개, 검증 AUC %.4f (보고서 15_review_text.py와 같은 설정)" % (meta["review_lr"]["vocab"], meta["review_lr"]["auc"]))
print("== 저장:", OUT, ", ".join(sorted(os.listdir(OUT))))
