# -*- coding: utf-8 -*-
# 6단계 [성능 평가]
#   scale <회차>: 실행기 수에 따른 실행 시간. 같은 작업 세 가지를 run_spark.sh의 NEXEC(실행기 수)만 바꿔 반복한다.
#       (1) 콘텐츠 기반 점수 계산(pandas UDF, 평가 대상 사용자 전체)  (2) ALS 학습  (3) 리뷰 113만 건 토큰화 + 단어 사전 구축
#   bench <사용자 수>: 콘텐츠 기반 점수 계산의 두 구현을 같은 사용자·같은 설정(재료+태그, maxDF 3%, 프로필 상위 25개)으로 비교한다.
#       (a) DataFrame 조인 방식(처음 구현)  (b) 브로드캐스트 + pandas UDF 방식(현재 구현)
import os, sys, json, time
import numpy as np
from pyspark.sql import functions as F, Window
from pyspark.ml.recommendation import ALS
from pyspark.ml.feature import RegexTokenizer, NGram, CountVectorizer
from recsys_common import (get_spark, BASE, RES, K, load_split, topk, ItemTerms, user_lists, broadcast_matrix, content_recs)

MODE = sys.argv[1] if len(sys.argv) > 1 else "scale"
ARG = sys.argv[2] if len(sys.argv) > 2 else "1"
NPARTS = int(os.environ.get("RECSYS_NPARTS", "12"))
spark = get_spark("recsys-25-perf-" + MODE)
time.sleep(5)
nexec = max(1, spark.sparkContext._jsc.sc().getExecutorMemoryStatus().size() - 1)
cfg = json.load(open(RES + "/validation.json", encoding="utf-8"))["chosen"]
noop = lambda df: df.write.format("noop").mode("overwrite").save()

x = load_split(spark)
train = x.filter("part <> 'test'").select("user_id", "recipe_id", "rating").cache()
test = x.filter("part = 'test' and rating >= 4").select("user_id", "recipe_id")
users_all = test.select("user_id").distinct()
ridx = spark.read.parquet(BASE + "/features/recipe_terms").select("recipe_id", "ridx")
it = ItemTerms(spark)

if MODE == "scale":
    sec = {}
    evalu = users_all.cache()
    seen = train.join(F.broadcast(evalu), "user_id").cache()
    lists = user_lists(seen, ridx).repartition(NPARTS, "user_id").cache(); n_users = lists.count()
    RT, nv = it.matrix(cfg["cb"]["fields"], cfg["cb"]["max_df"])
    bc = broadcast_matrix(spark, RT, it.recipe_ids)
    t = time.time(); noop(content_recs(lists, bc, K, cfg["cb"]["topt"], NPARTS)); sec["content_udf"] = time.time() - t
    pos = train.filter("rating >= 4").select("user_id", "recipe_id", F.lit(1.0).alias("r")).cache(); pos.count()
    t = time.time()
    m = ALS(rank=cfg["als"]["rank"], maxIter=10, regParam=cfg["als"]["reg"], implicitPrefs=True, alpha=cfg["als"]["alpha"],
            userCol="user_id", itemCol="recipe_id", ratingCol="r", seed=7).fit(pos)
    m.itemFactors.count(); sec["als_fit"] = time.time() - t
    rev = spark.read.parquet(BASE + "/parquet/reviews").filter(F.length(F.coalesce("review", F.lit(""))) > 0)
    t = time.time()
    d = RegexTokenizer(inputCol="review", outputCol="uni", pattern="[^a-z]+", minTokenLength=2).transform(rev)
    d = NGram(n=2, inputCol="uni", outputCol="bi").transform(d).withColumn("tokens", F.concat("uni", "bi"))
    voc = len(CountVectorizer(inputCol="tokens", outputCol="tf", vocabSize=60000, minDF=20).fit(d).vocabulary)
    sec["review_vocab"] = time.time() - t
    out = {"executors": nexec, "round": ARG, "users": n_users, "sec": sec}
    json.dump(out, open(RES + "/perf_scale_%d_%s.json" % (nexec, ARG), "w"))
    print("PERF scale executors=%d round=%s users=%d content_udf=%.1fs als_fit=%.1fs review_vocab=%.1fs (vocab=%d)" % (
        nexec, ARG, n_users, sec["content_udf"], sec["als_fit"], sec["review_vocab"], voc))

else:
    N = int(ARG); TOPT = 25; MAXDF = 0.03
    evalu = users_all.orderBy(F.xxhash64("user_id")).limit(N).cache(); n_users = evalu.count()
    seen = train.join(F.broadcast(evalu), "user_id").cache(); seen.count()
    # (b) 브로드캐스트 + pandas UDF
    lists = user_lists(seen, ridx).repartition(NPARTS, "user_id").cache(); lists.count()
    t = time.time()
    RT, nv = it.matrix("it", MAXDF)
    bc = broadcast_matrix(spark, RT, it.recipe_ids)
    ru = content_recs(lists, bc, K, TOPT, NPARTS).cache(); n_udf = ru.count(); t_udf = time.time() - t
    # (a) DataFrame 조인: 단어를 키로 사용자 프로필과 레시피를 조인한 뒤 (사용자, 레시피)별로 합산
    t = time.time()
    v = spark.read.parquet(BASE + "/features/vocab").filter(F.substring("term", 1, 1).isin("i", "t") & (F.col("df") <= MAXDF * it.n_items))
    rt = (spark.read.parquet(BASE + "/features/recipe_terms").select("recipe_id", F.explode("tidx").alias("tidx"))
          .join(F.broadcast(v.select("tidx", "idf")), "tidx"))
    nm = rt.groupBy("recipe_id").agg(F.sqrt(F.sum(F.col("idf") * F.col("idf"))).alias("nm"))
    rt = rt.join(nm, "recipe_id").select("recipe_id", "tidx", (F.col("idf") / F.col("nm")).alias("w")).cache(); rt.count()
    prof = seen.filter("rating >= 4").join(rt, "recipe_id").groupBy("user_id", "tidx").agg(F.sum("w").alias("uw"))
    ptop = prof.withColumn("r", F.row_number().over(Window.partitionBy("user_id").orderBy(F.desc("uw"), "tidx"))).filter(F.col("r") <= TOPT)
    fan = ptop.join(F.broadcast(rt.groupBy("tidx").count()), "tidx").agg(F.sum("count")).first()[0]
    score = ptop.select("user_id", "tidx", "uw").join(rt, "tidx").groupBy("user_id", "recipe_id").agg(F.sum(F.col("uw") * F.col("w")).alias("s"))
    rj = topk(score, "s", seen, K).cache(); n_join = rj.count(); t_join = time.time() - t
    same = ru.join(rj, ["user_id", "recipe_id"]).count()
    out = {"executors": nexec, "users": n_users, "topt": TOPT, "max_df": MAXDF, "vocab": nv, "join_rows": int(fan),
           "sec_join": t_join, "sec_udf": t_udf, "speedup": t_join / t_udf, "recs_join": n_join, "recs_udf": n_udf,
           "same_pairs": same, "overlap": same / max(1, n_join)}
    json.dump(out, open(RES + "/perf_bench.json", "w"))
    print("PERF bench users=%d executors=%d  조인 방식 %.1fs (조인 결과 %d행)  |  UDF 방식 %.1fs  |  %.1f배" % (
        n_users, nexec, t_join, fan, t_udf, t_join / t_udf))
    print("PERF bench 두 방식의 추천 목록 일치: %d / %d (%.1f%%)" % (same, n_join, 100.0 * same / max(1, n_join)))
spark.stop()
