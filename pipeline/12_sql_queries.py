# -*- coding: utf-8 -*-
# 1단계 보조 [질의]: Parquet 테이블에 Spark SQL 질의를 실행해 데이터의 구조를 확인한다. 질의문은 results/sql/queries.sql 로 저장한다.
import os, json
from recsys_common import get_spark, BASE, RES

spark = get_spark("recsys-12-sql")
spark.read.parquet(BASE + "/parquet/interactions").createOrReplaceTempView("interactions")
spark.read.parquet(BASE + "/parquet/recipes").createOrReplaceTempView("recipes")

Q = [
 ("q1_rating_by_year", "연도별 평가 수, 평균 별점(0점 제외), 0점 비율", """
SELECT year(date) AS year, count(*) AS n_ratings, count(DISTINCT user_id) AS n_users,
       round(avg(CASE WHEN rating > 0 THEN rating END), 3) AS avg_rating,
       round(100.0 * sum(CASE WHEN rating = 0 THEN 1 ELSE 0 END) / count(*), 2) AS zero_pct
FROM interactions GROUP BY year(date) ORDER BY year"""),
 ("q2_user_activity", "사용자별 평가 수 구간", """
SELECT bucket, count(*) AS n_users, sum(n) AS n_ratings FROM (
  SELECT user_id, count(*) AS n,
         CASE WHEN count(*) = 1 THEN '1' WHEN count(*) = 2 THEN '2' WHEN count(*) <= 4 THEN '3-4'
              WHEN count(*) <= 9 THEN '5-9' WHEN count(*) <= 19 THEN '10-19' WHEN count(*) <= 49 THEN '20-49' ELSE '50+' END AS bucket
  FROM interactions GROUP BY user_id) t
GROUP BY bucket ORDER BY min(n)"""),
 ("q3_top_recipes", "4점 이상 평가를 가장 많이 받은 레시피 10개", """
SELECT r.recipe_id, r.name, p.n_pos, p.n_all, r.n_ingredients, r.minutes
FROM (SELECT recipe_id, sum(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) AS n_pos, count(*) AS n_all
      FROM interactions GROUP BY recipe_id) p
JOIN recipes r ON r.recipe_id = p.recipe_id ORDER BY p.n_pos DESC, r.recipe_id LIMIT 10"""),
 ("q4_review_len_by_rating", "별점별 리뷰 길이", """
SELECT rating, count(*) AS n, round(avg(review_len), 1) AS avg_review_len,
       percentile_approx(review_len, 0.5) AS median_review_len
FROM interactions GROUP BY rating ORDER BY rating"""),
 ("q5_top_tags", "가장 많이 쓰인 태그 15개 (문자열 목록을 풀어서 집계)", """
SELECT tag, count(*) AS n_recipes, round(100.0 * count(*) / (SELECT count(*) FROM recipes), 1) AS pct
FROM (SELECT explode(split(regexp_replace(tags, "[\\\\[\\\\]' ]", ''), ',')) AS tag FROM recipes) t
WHERE length(tag) > 0 GROUP BY tag ORDER BY n_recipes DESC LIMIT 15"""),
 ("q6_recipe_shape", "레시피의 재료 수·단계 수·조리 시간", """
SELECT count(*) AS n_recipes, round(avg(n_ingredients), 2) AS avg_ingredients, round(avg(n_steps), 2) AS avg_steps,
       percentile_approx(minutes, 0.5) AS median_minutes, min(submitted) AS first_submitted, max(submitted) AS last_submitted
FROM recipes"""),
]
os.makedirs(RES + "/sql", exist_ok=True)
with open(RES + "/sql/queries.sql", "w", encoding="utf-8") as f:
    for name, title, q in Q:
        f.write("-- %s: %s\n%s;\n\n" % (name, title, q.strip()))
out = {}
for name, title, q in Q:
    pdf = spark.sql(q).toPandas()
    pdf.to_csv(RES + "/sql/%s.csv" % name, index=False)
    out[name] = {"title": title, "rows": int(len(pdf))}
    print("== %s (%s) -> %d행" % (name, title, len(pdf)))
    show = pdf if len(pdf) <= 7 else pdf.head(3)
    for line in show.to_string(index=False, max_colwidth=38).split("\n"):
        print("   " + line)
    if len(pdf) > 7:
        print("   ... (전체 %d행은 results/sql/%s.csv)" % (len(pdf), name))
json.dump(out, open(RES + "/sql/index.json", "w"), ensure_ascii=False, indent=1)
spark.stop()
