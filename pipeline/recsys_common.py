# -*- coding: utf-8 -*-
# 여러 단계가 함께 쓰는 함수 모음
#   - 사용자별 시간순 분할 (fit / val / test)
#   - 상위 K 추천 목록 만들기, Recall@K·NDCG@K 계산
#   - 콘텐츠 기반 점수 계산: (단어 x 레시피) 희소 행렬을 브로드캐스트하고 pandas UDF(mapInPandas)로 사용자별 점수를 구한다
import os, time, json, math
import numpy as np
from pyspark.sql import SparkSession, functions as F, Window

BASE = os.environ.get("RECSYS_BASE", "hdfs:///project/recsys")      # HDFS 작업 경로
HOME = os.environ.get("RECSYS_HOME", "/home/ubuntu/project")        # 드라이버(Master)의 작업 폴더
RES = HOME + "/results"
K = 10
REC_SCHEMA = "user_id int, recipe_id int, rank int, s float"
STAT_SCHEMA = "user_id int, n_terms int, conc double"


def get_spark(app):
    spark = SparkSession.builder.appName(app).getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    # pandas UDF(make_content_udf)가 이 모듈 안에 정의돼 있으므로, 실행기의 파이썬 워커도 이 파일을 import할 수 있게 배포한다.
    spark.sparkContext.addPyFile(os.path.abspath(__file__))
    spark.conf.set("spark.sql.shuffle.partitions", os.environ.get("RECSYS_SHUFFLE", "48"))
    spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "true")
    os.makedirs(RES, exist_ok=True)
    return spark


class Lap:
    """단계별 소요 시간 기록"""
    def __init__(self):
        self.t = time.time(); self.sec = {}
    def __call__(self, name):
        self.sec[name] = round(time.time() - self.t, 1); self.t = time.time()
        print("LAP %-12s %7.1f s" % (name, self.sec[name]), flush=True)


def load_split(spark):
    """사용자별 시간순 분할.
    test: 각 사용자의 마지막 20%(최소 1건, 평가가 1건뿐이면 0건)
    val : test를 뺀 기록의 마지막 1건(남은 기록이 2건 이상일 때) - 모델 선택용
    fit : 나머지"""
    inter = spark.read.parquet(BASE + "/parquet/interactions")
    w = Window.partitionBy("user_id").orderBy("date", "recipe_id")
    x = inter.withColumn("rn", F.row_number().over(w)).withColumn("n", F.count("*").over(Window.partitionBy("user_id")))
    x = x.withColumn("ntest", F.when(F.col("n") >= 2, F.greatest(F.lit(1), F.floor(F.col("n") * 0.2))).otherwise(F.lit(0)).cast("int"))
    x = x.withColumn("ntrain", F.col("n") - F.col("ntest"))
    x = x.withColumn("part", F.when(F.col("rn") > F.col("ntrain"), F.lit("test"))
                     .when((F.col("ntrain") >= 2) & (F.col("rn") == F.col("ntrain")), F.lit("val")).otherwise(F.lit("fit")))
    return x.select("user_id", "recipe_id", "date", "rating", "review_len", "n", "ntrain", "part")


def topk(df, score, seen, k=K):
    """(user_id, recipe_id, 점수)에서 이미 평가한 레시피를 빼고 사용자별 상위 k개를 남긴다."""
    df = df.join(seen.select("user_id", "recipe_id"), ["user_id", "recipe_id"], "left_anti")
    wr = Window.partitionBy("user_id").orderBy(F.desc(score), "recipe_id")
    return df.withColumn("rank", F.row_number().over(wr)).filter(F.col("rank") <= k).select("user_id", "recipe_id", "rank")


def pop_recs(spark, hist, users, seen, k=K, pool=300):
    """인기 기반: hist에서 4점 이상 평가를 가장 많이 받은 레시피 순서. (popall, recs) 반환"""
    popall = hist.groupBy("recipe_id").agg(F.count("*").alias("cnt"), F.sum((F.col("rating") >= 4).cast("int")).alias("c"))
    top = popall.orderBy(F.desc("c"), "recipe_id").limit(pool)
    return popall, topk(users.crossJoin(F.broadcast(top)).select("user_id", "recipe_id", "c"), "c", seen, k)


def als_recs(hist, users, seen, rank, alpha, reg, iters=10, k=K):
    """협업 필터링: 4점 이상을 선호 신호로 둔 암묵적 피드백 ALS"""
    from pyspark.ml.recommendation import ALS
    pos = hist.filter("rating>=4").select("user_id", "recipe_id", F.lit(1.0).alias("r"))
    als = ALS(rank=rank, maxIter=iters, regParam=reg, implicitPrefs=True, alpha=alpha, userCol="user_id",
              itemCol="recipe_id", ratingCol="r", coldStartStrategy="drop", seed=7)
    model = als.fit(pos)
    raw = model.recommendForUserSubset(users, k + 50)
    cand = raw.select("user_id", F.explode("recommendations").alias("x")).select(
        "user_id", F.col("x.recipe_id").alias("recipe_id"), F.col("x.rating").alias("s"))
    return topk(cand, "s", seen, k)


def user_metrics(recs, truth, users, name, k=K):
    """recs(user_id, recipe_id, rank), truth(user_id, recipe_id) -> user_id, recall_<name>, ndcg_<name>"""
    idcg = [sum(1.0 / math.log2(i + 2) for i in range(n)) for n in range(1, k + 1)]
    idcg_arr = F.array(*[F.lit(v) for v in idcg])
    rel = truth.join(F.broadcast(users), "user_id").groupBy("user_id").agg(F.count("*").alias("nrel"))
    hits = recs.join(truth, ["user_id", "recipe_id"]).groupBy("user_id").agg(
        F.count("*").alias("h"), F.sum(1.0 / F.log2(F.col("rank") + 1.0)).alias("dcg"))
    m = rel.join(hits, "user_id", "left").fillna(0, ["h", "dcg"])
    return m.select("user_id", "nrel", (F.col("h") / F.col("nrel")).alias("recall_" + name),
                    (F.col("dcg") / F.element_at(idcg_arr, F.least(F.col("nrel"), F.lit(k)).cast("int"))).alias("ndcg_" + name))


# ---------------------------------------------------------------- 콘텐츠 기반 (브로드캐스트 + pandas UDF)
class ItemTerms:
    """18_recipe_text.py가 저장한 레시피별 단어 목록과 단어 사전을 드라이버로 가져와 가중치 행렬을 만든다."""
    def __init__(self, spark):
        import pyarrow.compute as pc
        t = (spark.read.parquet(BASE + "/features/recipe_terms").orderBy("ridx")
             .select("recipe_id", "tidx").toArrow().combine_chunks())
        self.recipe_ids = t.column("recipe_id").chunk(0).to_numpy(zero_copy_only=False).astype(np.int32)
        col = t.column("tidx").chunk(0)
        lens = pc.list_value_length(col).to_numpy(zero_copy_only=False).astype(np.int64)
        self.indptr = np.concatenate([[0], np.cumsum(lens)]).astype(np.int64)
        self.indices = col.flatten().to_numpy(zero_copy_only=False).astype(np.int32)
        v = spark.read.parquet(BASE + "/features/vocab").orderBy("tidx").toPandas()
        self.terms = v["term"].to_numpy(dtype=object)
        self.kind = np.array([s[0] for s in self.terms])
        self.df = v["df"].to_numpy(dtype=np.int64); self.idf = v["idf"].to_numpy(dtype=np.float64)
        self.n_items = len(self.recipe_ids); self.V = len(self.terms)

    def matrix(self, fields, max_df):
        """fields: 'i'(재료) 't'(태그) 'w'(이름·설명·조리 단계 단어)의 조합, max_df: 이 비율보다 많은 레시피에 나오는 단어 제외.
        반환: (단어 x 레시피) CSR 행렬. 레시피 벡터는 TF-IDF(단어 유무 x idf)를 길이 1로 정규화한 것."""
        import scipy.sparse as sp
        keep = np.isin(self.kind, list(fields)) & (self.df <= max_df * self.n_items)
        wt = np.where(keep, self.idf, 0.0).astype(np.float32)
        R = sp.csr_matrix((wt[self.indices], self.indices, self.indptr), shape=(self.n_items, self.V))
        R.eliminate_zeros()
        nrm = np.sqrt(np.asarray(R.multiply(R).sum(axis=1)).ravel()); nrm[nrm == 0] = 1.0
        R = (sp.diags((1.0 / nrm).astype(np.float32)) @ R).tocsr()
        RT = R.T.tocsr().astype(np.float32); RT.sort_indices()
        return RT, int(keep.sum())


def user_lists(hist, ridx):
    """hist(user_id, recipe_id, rating) -> user_id, seen(평가한 레시피 번호), liked(4점 이상 준 레시피 번호)"""
    j = hist.join(F.broadcast(ridx), "recipe_id")
    return j.groupBy("user_id").agg(F.collect_list("ridx").alias("seen"),
                                    F.collect_list(F.when(F.col("rating") >= 4, F.col("ridx"))).alias("liked"))


def _keep_top(U, t):
    """행마다 값이 큰 t개만 남긴다."""
    keep = np.zeros(len(U.data), dtype=bool); ip = U.indptr
    for r in range(U.shape[0]):
        lo, hi = ip[r], ip[r + 1]
        if hi - lo <= t:
            keep[lo:hi] = True
        else:
            seg = U.data[lo:hi]; keep[lo + np.argpartition(seg, len(seg) - t)[len(seg) - t:]] = True
    U.data[~keep] = 0; U.eliminate_zeros()
    return U


def make_content_udf(bc, k=K, topt=0, mode="recs", cost_max=15000000, group=2048):
    """mapInPandas에 넘길 함수. 입력: user_id, seen, liked / 출력: mode='recs'면 추천 목록, 'stats'면 프로필 통계
    사용자 프로필 U = (좋아한 레시피 벡터의 합), 점수 S = U x (단어 x 레시피 행렬) 을 희소 행렬 곱으로 계산한다."""
    def fn(batches):
        import numpy as np, pandas as pd, scipy.sparse as sp
        d = bc.value
        V, n_items = d["shape"]
        RT = sp.csr_matrix((d["data"], d["indices"], d["indptr"]), shape=(V, n_items))
        ids = d["recipe_ids"]; plen = np.diff(d["indptr"]).astype(np.float64)       # 단어별 레시피 수
        for pdf in batches:
            uid = pdf["user_id"].to_numpy(); liked = pdf["liked"].to_numpy(); seen = pdf["seen"].to_numpy()
            c1, c2, c3, c4 = [], [], [], []
            for a in range(0, len(uid), group):
                b = min(len(uid), a + group); g = b - a
                lens = np.fromiter((len(v) for v in liked[a:b]), dtype=np.int64, count=g)
                if lens.sum() == 0:
                    if mode == "stats":
                        c1.append(uid[a:b]); c2.append(np.zeros(g, dtype=np.int32)); c3.append(np.zeros(g))
                    continue
                cols = np.concatenate([np.asarray(v, dtype=np.int32) for v in liked[a:b] if len(v)])
                rows = np.repeat(np.arange(g, dtype=np.int32), lens)
                L = sp.csr_matrix((np.ones(len(cols), dtype=np.float32), (rows, cols)), shape=(g, n_items))
                U = (RT @ L.T.tocsr()).T.tocsr()                     # g x V 사용자 프로필
                if topt > 0:
                    U = _keep_top(U, topt)
                if mode == "stats":
                    s1 = np.asarray(U.sum(axis=1)).ravel(); s2 = np.asarray(U.multiply(U).sum(axis=1)).ravel()
                    c1.append(uid[a:b]); c2.append(np.diff(U.indptr).astype(np.int32))
                    c3.append(np.divide(s2, s1 * s1, out=np.zeros(g), where=s1 > 0))
                    continue
                pat = U.copy(); pat.data[:] = 1.0
                cs = np.cumsum(pat @ plen); start = 0               # 사용자별 예상 연산량의 누적합
                while start < g:                                    # 한 번에 곱하는 양을 cost_max 이하로 제한
                    base = cs[start - 1] if start else 0.0
                    end = min(g, max(start + 1, int(np.searchsorted(cs, base + cost_max, side="right"))))
                    S = (U[start:end] @ RT).tocsr()
                    for r in range(end - start):
                        lo, hi = S.indptr[r], S.indptr[r + 1]
                        if hi == lo:
                            continue
                        cand = S.indices[lo:hi]; val = S.data[lo:hi]
                        sn = seen[a + start + r]
                        if len(sn):
                            m = ~np.isin(cand, np.asarray(sn, dtype=np.int32)); cand = cand[m]; val = val[m]
                        if len(cand) == 0:
                            continue
                        if len(cand) > k:
                            thr = np.partition(val, len(val) - k)[len(val) - k]
                            m = val >= thr; cand = cand[m]; val = val[m]
                        o = np.lexsort((cand, -val))[:k]            # 점수 내림차순, 같으면 레시피 번호 오름차순
                        c1.append(np.full(len(o), uid[a + start + r], dtype=np.int32)); c2.append(ids[cand[o]])
                        c3.append(np.arange(1, len(o) + 1, dtype=np.int32)); c4.append(val[o].astype(np.float32))
                    start = end
            cat = lambda xs, dt: np.concatenate(xs).astype(dt) if xs else np.zeros(0, dtype=dt)
            if mode == "stats":
                yield pd.DataFrame({"user_id": cat(c1, np.int32), "n_terms": cat(c2, np.int32), "conc": cat(c3, np.float64)})
            else:
                yield pd.DataFrame({"user_id": cat(c1, np.int32), "recipe_id": cat(c2, np.int32),
                                    "rank": cat(c3, np.int32), "s": cat(c4, np.float32)})
    return fn


def broadcast_matrix(spark, RT, recipe_ids):
    return spark.sparkContext.broadcast({"indptr": RT.indptr.astype(np.int32), "indices": RT.indices.astype(np.int32),
                                         "data": RT.data.astype(np.float32), "shape": RT.shape, "recipe_ids": recipe_ids})


def content_recs(lists, bc, k=K, topt=0, nparts=12):
    return lists.repartition(nparts, "user_id").mapInPandas(make_content_udf(bc, k, topt, "recs"), schema=REC_SCHEMA)


def content_stats(lists, bc, nparts=12):
    return lists.repartition(nparts, "user_id").mapInPandas(make_content_udf(bc, K, 0, "stats"), schema=STAT_SCHEMA)


def boot_ci(x, n=2000, seed=7):
    """평균의 95% 부트스트랩 신뢰구간 (사용자 단위 재표집)"""
    rng = np.random.RandomState(seed); x = np.asarray(x, dtype=np.float64); m = len(x)
    bs = np.array([x[rng.randint(0, m, m)].mean() for _ in range(n)])
    return float(x.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))
