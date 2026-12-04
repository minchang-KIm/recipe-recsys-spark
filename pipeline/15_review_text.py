# -*- coding: utf-8 -*-
# 2단계 [비정형 텍스트 분석 1]: 리뷰 본문으로 긍정/부정 분류기를 학습하고(MLlib), 별점 0점 리뷰의 어조를 확인한다.
#   별점 0점은 "별점 없이 리뷰만 남긴 경우"다. 이를 싫어한다는 신호로 볼 수 있는지 본문으로 검증한다.
import sys, json
import numpy as np
from pyspark.sql import functions as F
from pyspark.ml.feature import RegexTokenizer, NGram, CountVectorizer, IDF
from pyspark.ml.classification import LogisticRegression
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.functions import vector_to_array
from recsys_common import get_spark, BASE, RES, Lap

MIN_DF = int(sys.argv[1]) if len(sys.argv) > 1 else 20      # 이보다 적은 리뷰에만 나오는 표현은 사전에서 제외
REG = float(sys.argv[2]) if len(sys.argv) > 2 else 0.01
spark = get_spark("recsys-15-review-text"); lap = Lap(); out = {"min_df": MIN_DF, "reg": REG}
rev = spark.read.parquet(BASE + "/parquet/reviews").filter(F.length(F.trim(F.coalesce("review", F.lit("")))) > 0)

# 토큰화: 소문자 영문 단어(2자 이상) + 연속한 두 단어(bigram). "not good"처럼 부정 표현을 잡기 위해 불용어는 지우지 않는다.
tok = RegexTokenizer(inputCol="review", outputCol="uni", pattern="[^a-z]+", minTokenLength=2, toLowercase=True)
big = NGram(n=2, inputCol="uni", outputCol="bi")
docs = (big.transform(tok.transform(rev)).withColumn("tokens", F.concat("uni", "bi"))
        .select("user_id", "recipe_id", "rating", "tokens", F.size("uni").alias("n_words")).cache())
out["n_reviews"] = docs.count()
out["avg_words"] = docs.agg(F.avg("n_words")).first()[0]
lap("tokenize")

# 학습 자료: 부정 = 1~2점 전부, 긍정 = 5점 가운데 부정의 4배만 무작위 추출. 8:2로 나눠 20%는 검증에만 쓴다.
neg = docs.filter("rating in (1,2)").withColumn("label", F.lit(0.0))
pos_all = docs.filter("rating = 5")
n_neg, n_pos_all = neg.count(), pos_all.count()
pos = pos_all.sample(False, min(1.0, 4.0 * n_neg / n_pos_all), seed=7).withColumn("label", F.lit(1.0))
tr, te = neg.unionByName(pos).randomSplit([0.8, 0.2], seed=7)
tr = tr.cache(); te = te.cache()
c = {int(r["label"]): r["count"] for r in tr.groupBy("label").count().collect()}
tr = tr.withColumn("wt", F.when(F.col("label") == 0, F.lit(c[1] / c[0])).otherwise(F.lit(1.0)))    # 두 부류의 가중치 합을 같게
out["train"] = {"neg": c[0], "pos": c[1]}

cv = CountVectorizer(inputCol="tokens", outputCol="tf", vocabSize=60000, minDF=MIN_DF).fit(tr)
idf = IDF(inputCol="tf", outputCol="x").fit(cv.transform(tr))
feat = lambda d: idf.transform(cv.transform(d))
lr = LogisticRegression(featuresCol="x", labelCol="label", weightCol="wt", maxIter=60, regParam=REG, elasticNetParam=0.0, standardization=False)
model = lr.fit(feat(tr)); lap("train")
out["vocab"] = len(cv.vocabulary)

pred = model.transform(feat(te)).withColumn("p", vector_to_array("probability")[1]).cache()
out["auc"] = BinaryClassificationEvaluator(labelCol="label", rawPredictionCol="rawPrediction", metricName="areaUnderROC").evaluate(pred)
acc = {int(r["label"]): r["a"] for r in pred.groupBy("label").agg(F.avg((F.col("p") >= 0.5).cast("double")).alias("a")).collect()}
out["test"] = {"n": pred.count(), "pos_recall": acc[1], "neg_recall": 1.0 - acc[0], "balanced_acc": (acc[1] + 1.0 - acc[0]) / 2}
lap("evaluate")

# 학습에 쓰지 않은 리뷰를 별점별로 점수화: 긍정으로 분류된 비율
groups = {"1-2점(검증용)": pred.filter("label = 0"), "5점(검증용)": pred.filter("label = 1")}
for name, cond in [("0점", "rating = 0"), ("3점", "rating = 3"), ("4점", "rating = 4")]:
    groups[name] = model.transform(feat(docs.filter(cond))).withColumn("p", vector_to_array("probability")[1])
out["groups"] = {}
for name, d in groups.items():
    r = d.agg(F.count("*"), F.avg((F.col("p") >= 0.5).cast("double")), F.avg("p"),
              F.avg((F.col("p") >= 0.9).cast("double")), F.avg((F.col("p") <= 0.1).cast("double"))).first()
    out["groups"][name] = {"n": int(r[0]), "pos_share": float(r[1]), "mean_p": float(r[2]), "strong_pos": float(r[3]), "strong_neg": float(r[4])}
lap("score")

coef = model.coefficients.toArray(); voc = np.array(cv.vocabulary, dtype=object)
o = np.argsort(coef)
out["top_negative"] = [[str(voc[i]), float(coef[i])] for i in o[:15]]
out["top_positive"] = [[str(voc[i]), float(coef[i])] for i in o[::-1][:15]]
out["sec"] = lap.sec
json.dump(out, open(RES + "/review_text.json", "w"), ensure_ascii=False, indent=1)
spark.stop()

print("== 리뷰 %d건 토큰화 (평균 %.1f단어), 단어 사전 %d개(단어+연속 두 단어)" % (out["n_reviews"], out["avg_words"], out["vocab"]))
print("== 학습: 부정(1~2점) %d건, 긍정(5점 표본) %d건 / 검증 %d건" % (c[0], c[1], out["test"]["n"]))
print("== 검증 성능: AUC %.4f, 긍정 재현율 %.3f, 부정 재현율 %.3f, 균형 정확도 %.3f" % (
    out["auc"], out["test"]["pos_recall"], out["test"]["neg_recall"], out["test"]["balanced_acc"]))
print("== 별점별로 긍정으로 분류된 리뷰 비율 (학습에 쓰지 않은 리뷰)")
print("   %-12s %8s  %8s  %10s  %10s" % ("별점", "리뷰 수", "긍정 비율", "강한 긍정", "강한 부정"))
for name in ["1-2점(검증용)", "0점", "3점", "4점", "5점(검증용)"]:
    g = out["groups"][name]
    print("   %-12s %8d  %7.1f%%  %9.1f%%  %9.1f%%" % (name, g["n"], 100 * g["pos_share"], 100 * g["strong_pos"], 100 * g["strong_neg"]))
print("== 부정 쪽 계수가 큰 표현:", ", ".join(t for t, _ in out["top_negative"][:12]))
print("== 긍정 쪽 계수가 큰 표현:", ", ".join(t for t, _ in out["top_positive"][:12]))
