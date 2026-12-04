-- q1_rating_by_year: 연도별 평가 수, 평균 별점(0점 제외), 0점 비율
SELECT year(date) AS year, count(*) AS n_ratings, count(DISTINCT user_id) AS n_users,
       round(avg(CASE WHEN rating > 0 THEN rating END), 3) AS avg_rating,
       round(100.0 * sum(CASE WHEN rating = 0 THEN 1 ELSE 0 END) / count(*), 2) AS zero_pct
FROM interactions GROUP BY year(date) ORDER BY year;

-- q2_user_activity: 사용자별 평가 수 구간
SELECT bucket, count(*) AS n_users, sum(n) AS n_ratings FROM (
  SELECT user_id, count(*) AS n,
         CASE WHEN count(*) = 1 THEN '1' WHEN count(*) = 2 THEN '2' WHEN count(*) <= 4 THEN '3-4'
              WHEN count(*) <= 9 THEN '5-9' WHEN count(*) <= 19 THEN '10-19' WHEN count(*) <= 49 THEN '20-49' ELSE '50+' END AS bucket
  FROM interactions GROUP BY user_id) t
GROUP BY bucket ORDER BY min(n);

-- q3_top_recipes: 4점 이상 평가를 가장 많이 받은 레시피 10개
SELECT r.recipe_id, r.name, p.n_pos, p.n_all, r.n_ingredients, r.minutes
FROM (SELECT recipe_id, sum(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) AS n_pos, count(*) AS n_all
      FROM interactions GROUP BY recipe_id) p
JOIN recipes r ON r.recipe_id = p.recipe_id ORDER BY p.n_pos DESC, r.recipe_id LIMIT 10;

-- q4_review_len_by_rating: 별점별 리뷰 길이
SELECT rating, count(*) AS n, round(avg(review_len), 1) AS avg_review_len,
       percentile_approx(review_len, 0.5) AS median_review_len
FROM interactions GROUP BY rating ORDER BY rating;

-- q5_top_tags: 가장 많이 쓰인 태그 15개 (문자열 목록을 풀어서 집계)
SELECT tag, count(*) AS n_recipes, round(100.0 * count(*) / (SELECT count(*) FROM recipes), 1) AS pct
FROM (SELECT explode(split(regexp_replace(tags, "[\\[\\]' ]", ''), ',')) AS tag FROM recipes) t
WHERE length(tag) > 0 GROUP BY tag ORDER BY n_recipes DESC LIMIT 15;

-- q6_recipe_shape: 레시피의 재료 수·단계 수·조리 시간
SELECT count(*) AS n_recipes, round(avg(n_ingredients), 2) AS avg_ingredients, round(avg(n_steps), 2) AS avg_steps,
       percentile_approx(minutes, 0.5) AS median_minutes, min(submitted) AS first_submitted, max(submitted) AS last_submitted
FROM recipes;

