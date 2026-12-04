# -*- coding: utf-8 -*-
# 2단계 [비정형 텍스트 분석 2]: 레시피 텍스트(이름·설명·조리 단계·재료·태그)를 MLlib로 벡터화하고 KMeans로 군집을 만든다.
#   출력 1) features/vocab        : 단어 사전 (단어 번호, 단어, 문서 빈도, IDF)
#   출력 2) features/recipe_terms : 레시피별 단어 번호 목록 -> 콘텐츠 기반 추천의 입력
#   출력 3) features/recipe_cluster: 레시피가 속한 군집 -> 사용자의 취향 다양성 특성의 입력
import sys, json
import numpy as np, pandas as pd
from pyspark.sql import functions as F, Window
from pyspark.ml.feature import RegexTokenizer, StopWordsRemover, CountVectorizer, IDF, Normalizer
from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import ClusteringEvaluator
from recsys_common import get_spark, BASE, RES, Lap

KS = [int(v) for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else [10, 20, 30, 40]
spark = get_spark("recsys-18-recipe-text"); lap = Lap(); out = {"k_candidates": KS}
rec = spark.read.parquet(BASE + "/parquet/recipes")
N = rec.count()

def list_tokens(c, p):   # "['olive oil', 'salt']" 형태의 문자열 -> ["i:olive oil", "i:salt"]
    arr = F.split(F.regexp_replace(F.coalesce(F.col(c), F.lit("")), "[\\[\\]'\"]", ""), ",\\s*")
    return F.filter(F.transform(arr, lambda t: F.concat(F.lit(p), F.trim(t))), lambda t: F.length(t) > 3)

# ---------- 1. 토큰화: 자유 텍스트는 MLlib RegexTokenizer + StopWordsRemover, 재료·태그는 항목 단위로 유지
d = rec.withColumn("text", F.lower(F.concat_ws(" ", "name", "description", "steps")))
d = RegexTokenizer(inputCol="text", outputCol="w_raw", pattern="[^a-z]+", minTokenLength=3).transform(d)
d = StopWordsRemover(inputCol="w_raw", outputCol="w").transform(d)
d = d.withColumn("tokens", F.array_distinct(F.concat(F.transform("w", lambda t: F.concat(F.lit("w:"), t)),
                                                     list_tokens("ingredients", "i:"), list_tokens("tags", "t:"))))
docs = d.select("recipe_id", "tokens").cache()
kinds = {r["k"]: r["c"] for r in docs.select(F.explode("tokens").alias("t")).groupBy(F.substring("t", 1, 1).alias("k")).count()
         .withColumnRenamed("count", "c").collect()}
out["tokens_per_recipe"] = {k: v / N for k, v in kinds.items()}
lap("tokenize")

# ---------- 2. 단어 사전과 IDF (추천용): 5개 미만의 레시피에만 나오는 단어 제외, 단어 유무(binary)만 사용
cv = CountVectorizer(inputCol="tokens", outputCol="tf", vocabSize=1 << 18, minDF=5, binary=True).fit(docs)
idfm = IDF(inputCol="tf", outputCol="x").fit(cv.transform(docs))
vocab = pd.DataFrame({"tidx": np.arange(len(cv.vocabulary), dtype=np.int32), "term": cv.vocabulary,
                      "df": np.array(idfm.docFreq, dtype=np.int64), "idf": idfm.idf.toArray()})
vdf = spark.createDataFrame(vocab)
vdf.coalesce(1).write.mode("overwrite").parquet(BASE + "/features/vocab")
out["vocab"] = {k: int((vocab["term"].str[0] == k).sum()) for k in ["w", "i", "t"]}
out["vocab_total"] = int(len(vocab))
ridx = rec.select("recipe_id").withColumn("ridx", (F.row_number().over(Window.orderBy("recipe_id")) - 1).cast("int"))
terms = (docs.select("recipe_id", F.explode("tokens").alias("term")).join(F.broadcast(vdf.select("term", "tidx")), "term")
         .groupBy("recipe_id").agg(F.array_sort(F.collect_list("tidx")).alias("tidx")))
rt = ridx.join(terms, "recipe_id", "left").withColumn("tidx", F.coalesce("tidx", F.array().cast("array<int>")))
rt.repartition(8).write.mode("overwrite").parquet(BASE + "/features/recipe_terms")
out["recipe_terms_rows"] = spark.read.parquet(BASE + "/features/recipe_terms").agg(F.sum(F.size("tidx"))).first()[0]
lap("vocab_idf")

# ---------- 3. 군집용 벡터: 자주 나오는 범주 단어도 필요하므로 사전을 따로 만든다 (20~50% 범위, 상위 2만 단어)
cvt = CountVectorizer(inputCol="tokens", outputCol="tf", vocabSize=20000, minDF=20, maxDF=0.5, binary=True).fit(docs)
tv = spark.createDataFrame(pd.DataFrame({"term": cvt.vocabulary}))
ok = docs.select("recipe_id", F.explode("tokens").alias("term")).join(F.broadcast(tv), "term").select("recipe_id").distinct()
dt = cvt.transform(docs.join(ok, "recipe_id"))
idft = IDF(inputCol="tf", outputCol="tfidf").fit(dt)
vec = Normalizer(inputCol="tfidf", outputCol="vec", p=2.0).transform(idft.transform(dt)).select("recipe_id", "vec").cache()
out["cluster_docs"] = vec.count(); out["cluster_vocab"] = len(cvt.vocabulary)
lap("topic_vec")

# ---------- 4. KMeans(코사인 거리): 군집 수 후보마다 실루엣 계수를 구해 가장 높은 것을 고른다
ev = ClusteringEvaluator(featuresCol="vec", predictionCol="cluster", metricName="silhouette", distanceMeasure="cosine")
best = None; out["k_scan"] = []
for k in KS:
    km = KMeans(featuresCol="vec", predictionCol="cluster", k=k, seed=7, maxIter=20, distanceMeasure="cosine").fit(vec)
    sil = ev.evaluate(km.transform(vec))
    out["k_scan"].append({"k": k, "silhouette": float(sil), "cost": float(km.summary.trainingCost)})
    print("   k=%d 실루엣 %.4f" % (k, sil), flush=True)
    if best is None or sil > best[1]:
        best = (k, sil, km)
k, sil, km = best
out["k"] = k; out["silhouette"] = float(sil)
assign = km.transform(vec).select("recipe_id", "cluster")
assign.coalesce(4).write.mode("overwrite").parquet(BASE + "/features/recipe_cluster")
sizes = {r["cluster"]: r["count"] for r in spark.read.parquet(BASE + "/features/recipe_cluster").groupBy("cluster").count().collect()}
tvoc = np.array(cvt.vocabulary, dtype=object)
out["clusters"] = [{"cluster": c, "size": int(sizes.get(c, 0)),
                    "top_terms": [str(tvoc[i]) for i in np.argsort(-np.asarray(ctr))[:12]]} for c, ctr in enumerate(km.clusterCenters())]
lap("kmeans")
out["sec"] = lap.sec
json.dump(out, open(RES + "/recipe_text.json", "w"), ensure_ascii=False, indent=1)
spark.stop()

t = out["tokens_per_recipe"]
print("== 레시피 %d건 토큰화: 레시피당 평균 단어 %.1f개, 재료 %.1f개, 태그 %.1f개 (중복 제거 후)" % (N, t.get("w", 0), t.get("i", 0), t.get("t", 0)))
print("== 단어 사전(5개 이상 레시피에 등장): 전체 %d개 = 단어 %d + 재료 %d + 태그 %d, 레시피-단어 쌍 %d개" % (
    out["vocab_total"], out["vocab"]["w"], out["vocab"]["i"], out["vocab"]["t"], out["recipe_terms_rows"]))
print("== 군집용 벡터: 레시피 %d건, 단어 %d개 (TF-IDF, 길이 1로 정규화)" % (out["cluster_docs"], out["cluster_vocab"]))
print("== KMeans 실루엣(코사인):", ", ".join("k=%d %.4f" % (s["k"], s["silhouette"]) for s in out["k_scan"]), "-> k=%d 선택" % k)
print("== 군집별 레시피 수와 대표 단어 (큰 순서로 12개)")
for c in sorted(out["clusters"], key=lambda c: -c["size"])[:12]:
    print("   #%-2d %6d건  %s" % (c["cluster"], c["size"], ", ".join(x[2:] for x in c["top_terms"][:7])))
