# -*- coding: utf-8 -*-
# 1단계 [수집·저장·전처리]: HDFS의 원본 CSV -> Parquet 적재, 형 변환, 결측·중복 점검, 기초 통계
import sys, time, json
from pyspark.sql import functions as F
from recsys_common import get_spark, BASE, RES

spark = get_spark("recsys-10-ingest-eda")
out = {}
t0 = time.time()

# 리뷰와 조리 단계 본문에 줄바꿈·따옴표가 들어 있어 multiLine, escape 옵션이 필요하다
csv_opt = dict(header=True, multiLine=True, quote='"', escape='"', inferSchema=False)
raw_i = spark.read.csv(BASE + "/raw/RAW_interactions.csv", **csv_opt)
raw_r = spark.read.csv(BASE + "/raw/RAW_recipes.csv", **csv_opt)
typed = raw_i.select(F.col("user_id").cast("int"), F.col("recipe_id").cast("int"), F.to_date("date").alias("date"),
                     F.col("rating").cast("int"), "review").cache()
# 평가 기록(정형)과 리뷰 본문(비정형)을 따로 저장한다. 리뷰는 여러 실행기가 나눠 읽도록 12개 파일로 나눈다.
typed.select("user_id", "recipe_id", "date", "rating", F.length("review").alias("review_len")) \
     .write.mode("overwrite").parquet(BASE + "/parquet/interactions")
typed.select("user_id", "recipe_id", "rating", "review").repartition(12).write.mode("overwrite").parquet(BASE + "/parquet/reviews")
rec = raw_r.select(F.col("id").cast("int").alias("recipe_id"), "name", F.col("minutes").cast("int"),
                   F.to_date("submitted").alias("submitted"), "tags", "ingredients", F.col("n_ingredients").cast("int"),
                   F.col("n_steps").cast("int"), "steps", "description")
rec.write.mode("overwrite").parquet(BASE + "/parquet/recipes")
out["ingest_sec"] = round(time.time() - t0, 1)

inter = spark.read.parquet(BASE + "/parquet/interactions").cache()
rec = spark.read.parquet(BASE + "/parquet/recipes")
rev = spark.read.parquet(BASE + "/parquet/reviews")
out["n_interactions"] = inter.count()
out["n_recipes"] = rec.count()
out["n_users"] = inter.select("user_id").distinct().count()
out["n_recipes_rated"] = inter.select("recipe_id").distinct().count()
out["rated_not_in_recipes"] = inter.select("recipe_id").distinct().join(rec.select("recipe_id"), "recipe_id", "left_anti").count()
out["null_rows"] = inter.filter(F.col("user_id").isNull() | F.col("recipe_id").isNull() | F.col("rating").isNull() | F.col("date").isNull()).count()
out["dup_user_recipe"] = out["n_interactions"] - inter.select("user_id", "recipe_id").distinct().count()
r = inter.agg(F.min("date").cast("string"), F.max("date").cast("string")).first()
out["date_min"], out["date_max"] = r[0], r[1]
out["rating_dist"] = {str(x["rating"]): x["count"] for x in inter.groupBy("rating").count().orderBy("rating").collect()}

pu = inter.groupBy("user_id").agg(F.count("*").alias("n"), F.countDistinct("date").alias("ndays")).cache()
bucket = (F.when(F.col("n") == 1, "a_1").when(F.col("n") == 2, "b_2").when(F.col("n") <= 4, "c_3-4")
          .when(F.col("n") <= 9, "d_5-9").when(F.col("n") <= 19, "e_10-19").when(F.col("n") <= 49, "f_20-49").otherwise("g_50+"))
out["users_by_count"] = {x["b"]: [x["users"], x["inter"]] for x in
                         pu.groupBy(bucket.alias("b")).agg(F.count("*").alias("users"), F.sum("n").alias("inter")).orderBy("b").collect()}
out["user_count_quantiles_50_75_90_99"] = pu.approxQuantile("n", [0.5, 0.75, 0.9, 0.99], 0.001)
out["user_count_mean"] = pu.agg(F.avg("n")).first()[0]
out["users_ge2"] = pu.filter("n>=2").count()
out["users_ge2_multi_day"] = pu.filter("n>=2 and ndays>=2").count()

pi = inter.groupBy("recipe_id").agg(F.count("*").alias("n")).cache()
out["recipes_with_1_rating"] = pi.filter("n=1").count()
tot = out["n_interactions"]
out["share_inter_top1pct_recipes"] = pi.orderBy(F.desc("n")).limit(int(pi.count() * 0.01)).agg(F.sum("n")).first()[0] / tot
out["density"] = tot / (out["n_users"] * out["n_recipes_rated"])
out["by_year"] = {str(x["y"]): x["count"] for x in inter.groupBy(F.year("date").alias("y")).count().orderBy("y").collect()}

# 비정형 텍스트의 규모: 리뷰 본문, 레시피의 이름·설명·조리 단계
t = rev.agg(F.sum((F.length("review") > 0).cast("int")), F.avg(F.length("review")), F.sum(F.length("review"))).first()
out["reviews_nonempty"], out["review_len_mean"], out["review_chars"] = int(t[0]), float(t[1]), int(t[2])
t = rec.agg(F.avg(F.length("steps")), F.sum(F.length("steps")), F.avg(F.length("description")), F.sum(F.length("description")),
            F.sum(F.col("description").isNull().cast("int")), F.avg("n_steps"), F.avg("n_ingredients"),
            F.sum((F.col("ingredients").isNull() | F.col("tags").isNull() | F.col("steps").isNull()).cast("int"))).first()
out["steps_len_mean"], out["steps_chars"], out["desc_len_mean"], out["desc_chars"] = float(t[0]), int(t[1]), float(t[2]), int(t[3])
out["desc_null"], out["n_steps_mean"], out["n_ingredients_mean"], out["recipes_null_text"] = int(t[4]), float(t[5]), float(t[6]), int(t[7])
out["total_sec"] = round(time.time() - t0, 1)
json.dump(out, open(RES + "/eda.json", "w"), ensure_ascii=False, indent=1)
spark.stop()

o = out
print("== 적재: 평가 %d건, 레시피 %d건, 사용자 %d명 (CSV -> Parquet %.1f초)" % (o["n_interactions"], o["n_recipes"], o["n_users"], o["ingest_sec"]))
print("== 점검: 결측 행 %d, (사용자,레시피) 중복 %d, 레시피 표에 없는 평가 대상 %d, 기간 %s ~ %s" % (
    o["null_rows"], o["dup_user_recipe"], o["rated_not_in_recipes"], o["date_min"], o["date_max"]))
print("== 별점 분포:", ", ".join("%s점 %d건(%.1f%%)" % (k, v, 100.0 * v / o["n_interactions"]) for k, v in o["rating_dist"].items()))
print("== 사용자별 평가 수 구간 (사용자 수 / 평가 건수)")
for k, v in o["users_by_count"].items():
    print("   %-6s 사용자 %7d명 (%5.1f%%)  평가 %7d건 (%5.1f%%)" % (k[2:], v[0], 100.0 * v[0] / o["n_users"], v[1], 100.0 * v[1] / o["n_interactions"]))
print("== 사용자별 평가 수: 평균 %.2f, 분위수(50/75/90/99%%) %s" % (o["user_count_mean"], o["user_count_quantiles_50_75_90_99"]))
print("== 평가 2건 이상 사용자 %d명, 그중 평가 날짜가 2일 이상인 사용자 %d명" % (o["users_ge2"], o["users_ge2_multi_day"]))
print("== 평가가 1건뿐인 레시피 %d개, 상위 1%% 레시피의 평가 비중 %.1f%%, 행렬 밀도 %.6f%%" % (
    o["recipes_with_1_rating"], 100 * o["share_inter_top1pct_recipes"], 100 * o["density"]))
print("== 비정형 텍스트: 리뷰 본문 %d건(평균 %.0f자, 합계 %.0f백만 자), 조리 단계 평균 %.0f자(합계 %.0f백만 자), 설명 평균 %.0f자(합계 %.0f백만 자)" % (
    o["reviews_nonempty"], o["review_len_mean"], o["review_chars"] / 1e6, o["steps_len_mean"], o["steps_chars"] / 1e6,
    o["desc_len_mean"], o["desc_chars"] / 1e6))
