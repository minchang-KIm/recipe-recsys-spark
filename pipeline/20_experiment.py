# -*- coding: utf-8 -*-
# 4단계 [모델링·분석]: 세 가지 추천 기법을 평가용(test) 분할로 비교하고, 사용자 특성 테이블을 만든다.
#   인기 기반(pop) / 콘텐츠 기반(cb, 브로드캐스트 + pandas UDF) / 협업 필터링(als, MLlib ALS)
#   ALS 설정과 콘텐츠 기반 변형은 19_validation.py가 검증용 분할에서 고른 값을 쓴다.
import os, sys, json
import numpy as np
from pyspark.sql import functions as F, Window
from recsys_common import (get_spark, BASE, RES, K, Lap, load_split, pop_recs, als_recs, user_metrics, ItemTerms,
                           user_lists, broadcast_matrix, content_recs, content_stats, boot_ci)

N_EVAL = int(sys.argv[1]) if len(sys.argv) > 1 else 0            # 0이면 평가 대상 사용자 전체
NPARTS = int(os.environ.get("RECSYS_NPARTS", "12"))
spark = get_spark("recsys-20-experiment"); lap = Lap()
cfg = json.load(open(RES + "/validation.json", encoding="utf-8"))["chosen"]
out = {"config": cfg, "K": K}

# ---------- 1. 시간순 분할: 사용자별 마지막 20%(최소 1건)가 평가용, 그 앞은 모두 학습 구간
x = load_split(spark).cache()
train = x.filter("part <> 'test'").select("user_id", "recipe_id", "rating", "date", "review_len").cache()
test_all = x.filter("part = 'test'")
test = test_all.filter("rating >= 4").select("user_id", "recipe_id").cache()         # 정답: 이후에 4점 이상을 준 레시피
out["n_train"] = train.count(); out["n_test_all"] = test_all.count(); out["n_test_rel"] = test.count()
out["users_total"] = x.select("user_id").distinct().count()
users_test = test.select("user_id").distinct()
out["users_with_rel_test"] = users_test.count()
out["test_rel_items_not_in_train"] = test.join(train.select("recipe_id").distinct(), "recipe_id", "left_anti").count()
evalu = (users_test if N_EVAL == 0 else users_test.orderBy(F.xxhash64("user_id")).limit(N_EVAL)).cache()
out["n_eval_users"] = evalu.count()
seen = train.join(F.broadcast(evalu), "user_id").cache(); seen.count()
lap("split")

# ---------- 2. 인기 기반
popall, rp = pop_recs(spark, train, evalu, seen)
popall = popall.cache()
rp.write.mode("overwrite").parquet(BASE + "/results/recs_pop"); lap("pop")

# ---------- 3. 협업 필터링 (MLlib ALS, 암묵적 피드백)
als_recs(train, evalu, seen, cfg["als"]["rank"], cfg["als"]["alpha"], cfg["als"]["reg"]) \
    .write.mode("overwrite").parquet(BASE + "/results/recs_als"); lap("als")

# ---------- 4. 콘텐츠 기반: 드라이버에서 (단어 x 레시피) 행렬을 만들어 브로드캐스트하고, 실행기의 pandas UDF가 점수를 계산
it = ItemTerms(spark)
RT, nv = it.matrix(cfg["cb"]["fields"], cfg["cb"]["max_df"])
out["cb_vocab"] = nv; out["cb_nnz"] = int(RT.nnz); out["n_recipes"] = it.n_items
bc = broadcast_matrix(spark, RT, it.recipe_ids)
ridx = spark.read.parquet(BASE + "/features/recipe_terms").select("recipe_id", "ridx")
lists = user_lists(seen, ridx).cache(); lists.count()
lap("load_terms")
content_recs(lists, bc, K, cfg["cb"]["topt"], NPARTS).write.mode("overwrite").parquet(BASE + "/results/recs_cb"); lap("content")
pstat = content_stats(lists, bc, NPARTS).cache(); pstat.count(); lap("profile")

# ---------- 5. 평가: Recall@10, NDCG@10
M = ["pop", "cb", "als"]
recs = {m: spark.read.parquet(BASE + "/results/recs_" + m) for m in M}
out["users_covered"] = {m: recs[m].select("user_id").distinct().count() for m in M}
out["distinct_recipes"] = {m: recs[m].select("recipe_id").distinct().count() for m in M}      # 추천에 한 번이라도 등장한 레시피 수
met = [user_metrics(recs[m], test, evalu, m) for m in M]

# ---------- 6. 사용자 특성: 학습 구간 기록만으로 계산 (평가 구간 정보는 쓰지 않는다)
feat = (seen.join(popall.select("recipe_id", "cnt"), "recipe_id").groupBy("user_id").agg(
    F.count("*").alias("n_train"), F.sum((F.col("rating") >= 4).cast("int")).alias("n_pos"),
    F.avg(F.when(F.col("rating") > 0, F.col("rating"))).alias("mean_rating"), F.avg(F.log1p("cnt")).alias("avg_log_pop"),
    F.datediff(F.max("date"), F.min("date")).alias("span_days"), F.avg("review_len").alias("mean_review_len")))
rc = spark.read.parquet(BASE + "/features/recipe_cluster")
tc = seen.filter("rating >= 4").join(F.broadcast(rc), "recipe_id").groupBy("user_id", "cluster").count()
tc = tc.withColumn("p", F.col("count") / F.sum("count").over(Window.partitionBy("user_id")))
topic = tc.groupBy("user_id").agg(F.count("*").alias("n_topics"), (-F.sum(F.col("p") * F.log("p"))).alias("topic_entropy"),
                                  F.max("p").alias("top_topic_share"))
wide = (met[0].join(met[1].drop("nrel"), "user_id").join(met[2].drop("nrel"), "user_id").join(feat, "user_id")
        .join(pstat, "user_id", "left").join(topic, "user_id", "left")
        .fillna(0, ["mean_rating", "mean_review_len", "n_terms", "conc", "n_topics", "topic_entropy", "top_topic_share"]))
wide.write.mode("overwrite").parquet(BASE + "/results/user_table")
pdf = spark.read.parquet(BASE + "/results/user_table").toPandas().sort_values("user_id").reset_index(drop=True); lap("eval")
pdf.to_csv(RES + "/user_table.csv", index=False)

out["overall"] = {}
for m in M:
    mu, lo, hi = boot_ci(pdf["ndcg_" + m].values)
    out["overall"][m] = {"recall": float(pdf["recall_" + m].mean()), "ndcg": mu, "ndcg_ci": [lo, hi],
                         "hit_rate": float((pdf["recall_" + m] > 0).mean()),
                         "coverage": out["distinct_recipes"][m] / out["n_recipes"]}
nd = pdf[["ndcg_" + m for m in M]].values
out["oracle_ndcg"] = float(nd.max(axis=1).mean())
out["share_users_all_zero"] = float((nd.max(axis=1) == 0).mean())
for a, b in [("pop", "als"), ("pop", "cb"), ("als", "cb")]:
    out["diff_%s_%s" % (a, b)] = list(boot_ci(pdf["ndcg_" + a].values - pdf["ndcg_" + b].values))
bins = [0, 1, 2, 4, 9, 19, 49, 10**9]; labels = ["1", "2", "3-4", "5-9", "10-19", "20-49", "50+"]
pdf["bucket"] = np.array(labels)[np.searchsorted(bins, pdf["n_train"].values, side="left") - 1]
out["by_bucket"] = {}
for b in labels:
    s = pdf[pdf["bucket"] == b]
    out["by_bucket"][b] = {"users": int(len(s)), "all_zero": float((s[["ndcg_" + m for m in M]].max(axis=1) == 0).mean()) if len(s) else 0.0,
                           **{"ndcg_" + m: float(s["ndcg_" + m].mean()) if len(s) else 0.0 for m in M},
                           **{"recall_" + m: float(s["recall_" + m].mean()) if len(s) else 0.0 for m in M}}
out["nrel_dist"] = {str(k): int(v) for k, v in pdf["nrel"].clip(upper=5).value_counts().sort_index().items()}
out["sec"] = lap.sec
json.dump(out, open(RES + "/experiment.json", "w"), ensure_ascii=False, indent=1)
spark.stop()

print("== 분할: 학습 %d건 + 평가 %d건(그중 4점 이상 %d건), 평가 대상 사용자 %d명 / 전체 %d명" % (
    out["n_train"], out["n_test_all"], out["n_test_rel"], out["n_eval_users"], out["users_total"]))
print("== 정답 레시피 중 학습 구간에 한 번도 나오지 않은 것: %d건 (%.1f%%)" % (
    out["test_rel_items_not_in_train"], 100.0 * out["test_rel_items_not_in_train"] / max(1, out["n_test_rel"])))
print("== 설정: ALS rank=%d alpha=%g / 콘텐츠 기반 필드=%s maxDF=%g (단어 %d개, 레시피-단어 쌍 %d개)" % (
    cfg["als"]["rank"], cfg["als"]["alpha"], cfg["cb"]["fields"], cfg["cb"]["max_df"], nv, out["cb_nnz"]))
print("== 전체 정확도 (사용자 %d명 평균, 괄호는 NDCG@10의 95%% 신뢰구간)" % len(pdf))
print("   기법   Recall@10  NDCG@10                     적중 사용자  추천 목록 있는 사용자  추천된 레시피 종류")
for m in M:
    o = out["overall"][m]
    print("   %-4s   %.4f     %.4f (%.4f~%.4f)   %6.2f%%      %7d명            %7d개 (%.2f%%)" % (
        m, o["recall"], o["ndcg"], o["ndcg_ci"][0], o["ndcg_ci"][1], 100 * o["hit_rate"], out["users_covered"][m],
        out["distinct_recipes"][m], 100 * o["coverage"]))
print("== 세 기법 모두 0점인 사용자 %.1f%%, 사용자마다 가장 좋은 기법을 골랐을 때(상한) NDCG@10 %.4f" % (
    100 * out["share_users_all_zero"], out["oracle_ndcg"]))
print("== 학습 구간 평가 수 구간별 NDCG@10")
print("   구간     사용자   pop     cb      als     모두0점")
for b in labels:
    r = out["by_bucket"][b]
    print("   %-6s %7d  %.4f  %.4f  %.4f  %5.1f%%" % (b, r["users"], r["ndcg_pop"], r["ndcg_cb"], r["ndcg_als"], 100 * r["all_zero"]))
