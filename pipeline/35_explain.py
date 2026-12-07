# -*- coding: utf-8 -*-
# 5단계 [해석 분석]: 세 기법의 정확도 차이가 어디에서 나왔는지 평가 결과를 다시 뜯어본다.
#   20_experiment.py가 HDFS에 저장한 추천 목록(recs_pop, recs_cb, recs_als)과 사용자 특성 테이블을 그대로 쓰고,
#   같은 설정으로 ALS를 다시 학습해 "각 기법이 정답을 몇 등에 두었는지"를 계산한다. (새 추천 기법을 만들지 않는다)
#   A. 정답(평가 구간에서 4점 이상 준 레시피)은 인기 순위의 어디에 있는가
#   B. 각 기법은 정답을 몇 등에 두었는가 (상위 N개 안에 든 정답의 비율)
#   C. 정답은 사용자의 취향과 얼마나 닮았는가 (같은 범주 비율, 프로필과의 코사인 유사도)
#   D. 세 기법의 추천 목록과 맞힌 정답은 얼마나 겹치는가
#   E. 어떤 사용자에게 어느 기법이 맞았는가 (평가 수, 활동 기간, 다음 평가까지의 간격)
#   F. 실제 사용자 세 명의 예: 좋아한 레시피, 세 기법의 추천, 정답
import os, json
import numpy as np, pandas as pd
from pyspark.sql import functions as F, Window
from recsys_common import (get_spark, BASE, RES, Lap, load_split, ItemTerms, user_lists, broadcast_matrix, _keep_top, boot_ci)

NPARTS = int(os.environ.get("RECSYS_NPARTS", "12"))
spark = get_spark("recsys-35-explain"); lap = Lap()
cfg = json.load(open(RES + "/validation.json", encoding="utf-8"))["chosen"]
M = ["pop", "cb", "als"]
out = {"config": cfg}
KEY = ["user_id", "recipe_id"]

# ---------- 0. 20_experiment.py와 같은 분할
x = load_split(spark).cache()
train = x.filter("part <> 'test'").select("user_id", "recipe_id", "rating", "date").cache()
test_all = x.filter("part = 'test'")
test = test_all.filter("rating >= 4").select("user_id", "recipe_id").cache()           # 정답 (사용자, 레시피) 쌍
evalu = test.select("user_id").distinct().cache()
out["n_pairs"] = test.count(); out["n_users"] = evalu.count()
seen = train.join(F.broadcast(evalu), "user_id").cache(); seen.count()
ridx = spark.read.parquet(BASE + "/features/recipe_terms").select("recipe_id", "ridx")
N_ALL = ridx.count(); out["n_recipes"] = N_ALL
names = spark.read.parquet(BASE + "/parquet/recipes").select("recipe_id", "name")
lap("split")

# ---------- A. 정답의 인기 순위: 인기 순위 = 학습 구간에서 4점 이상을 받은 횟수 순서 (인기 기반 추천이 쓰는 순서)
popall = train.groupBy("recipe_id").agg(F.count("*").alias("cnt"), F.sum((F.col("rating") >= 4).cast("int")).alias("c"))
prank = popall.withColumn("prank", F.row_number().over(Window.orderBy(F.desc("c"), "recipe_id"))).cache()
out["n_train_items"] = prank.count()
EDGES = [10, 100, 300, 1000, 10000]
BINS = ["1~10위", "11~100위", "101~300위", "301~1,000위", "1,001~10,000위", "10,001위 이하", "학습 구간에 없음"]
def bin_col(c):
    e = F.when(c.isNull(), F.lit(6))
    for i, v in enumerate(EDGES):
        e = e.when(c <= v, F.lit(i))
    return e.otherwise(F.lit(5)).alias("b")
T = test.join(prank.select("recipe_id", "prank", "c"), "recipe_id", "left").cache()
a1 = T.groupBy(bin_col(F.col("prank"))).count().toPandas().set_index("b")["count"]
a2 = prank.groupBy(bin_col(F.col("prank"))).agg(F.sum("c").alias("pos"), F.count("*").alias("items")).toPandas().set_index("b")
n_pos_train = int(a2["pos"].sum())
out["A"] = {"bins": BINS,
            "test_pairs": [int(a1.get(i, 0)) for i in range(7)],
            "train_pos": [int(a2["pos"].get(i, 0)) for i in range(6)] + [0],
            "items": [int(a2["items"].get(i, 0)) for i in range(6)] + [N_ALL - out["n_train_items"]],
            "n_pos_train": n_pos_train,
            "top10": [{"recipe_id": int(r["recipe_id"]), "c": int(r["c"]), "name": r["name"]}
                      for r in prank.filter("prank <= 10").join(names, "recipe_id").orderBy("prank").collect()]}
lap("A_popularity")

# ---------- B-1. 인기 기반이 정답을 둔 순위 = 인기 순위 - (그보다 앞선 레시피 중 사용자가 이미 평가한 것의 수)
seen_r = seen.join(prank.select("recipe_id", F.col("prank").alias("sp")), "recipe_id").select("user_id", "sp")
adj = (T.filter("prank is not null").select("user_id", "recipe_id", "prank").join(seen_r, "user_id")
       .filter(F.col("sp") < F.col("prank")).groupBy(KEY).count())
rk_pop = (T.select("user_id", "recipe_id", "prank").join(adj, KEY, "left")
          .select("user_id", "recipe_id", (F.col("prank") - F.coalesce(F.col("count"), F.lit(0))).cast("double").alias("rank_pop")))

# ---------- B-2. 협업 필터링(ALS)이 정답을 둔 순위: 20_experiment.py와 같은 설정·시드로 다시 학습
from pyspark.ml.recommendation import ALS
pos = train.filter("rating>=4").select("user_id", "recipe_id", F.lit(1.0).alias("r"))
model = ALS(rank=cfg["als"]["rank"], maxIter=10, regParam=cfg["als"]["reg"], implicitPrefs=True, alpha=cfg["als"]["alpha"],
            userCol="user_id", itemCol="recipe_id", ratingCol="r", coldStartStrategy="drop", seed=7).fit(pos)
itf = model.itemFactors.orderBy("id").toPandas()
item_ids = itf["id"].to_numpy(dtype=np.int32)
VF = np.vstack([np.asarray(v, dtype=np.float32) for v in itf["features"]])
out["n_als_items"] = int(len(item_ids))
bcv = spark.sparkContext.broadcast({"ids": item_ids, "VF": VF})
imap = spark.createDataFrame(pd.DataFrame({"recipe_id": item_ids, "aidx": np.arange(len(item_ids), dtype=np.int32)}))
seen_a = seen.join(F.broadcast(imap), "recipe_id").groupBy("user_id").agg(F.collect_list("aidx").alias("seen"))
test_a = test.join(F.broadcast(imap), "recipe_id").groupBy("user_id").agg(F.collect_list("aidx").alias("tidx"))
inp_a = model.userFactors.withColumnRenamed("id", "user_id").join(test_a, "user_id").join(seen_a, "user_id", "left")

def als_rank_udf(bcv, chunk=64):
    """입력: user_id, features, tidx(정답의 요인 행 번호), seen / 출력: 정답마다 순위 (이미 평가한 레시피는 빼고 센다)"""
    def fn(batches):
        import numpy as np, pandas as pd
        d = bcv.value; ids = d["ids"]; VT = np.ascontiguousarray(d["VF"].T)
        for pdf in batches:
            uid = pdf["user_id"].to_numpy(); ft = pdf["features"].to_numpy(); tx = pdf["tidx"].to_numpy(); sx = pdf["seen"].to_numpy()
            c1, c2, c3 = [], [], []
            for a in range(0, len(uid), chunk):
                b = min(len(uid), a + chunk)
                S = np.vstack([np.asarray(v, dtype=np.float32) for v in ft[a:b]]) @ VT
                for r in range(b - a):
                    s = S[r]; tt = np.asarray(tx[a + r], dtype=np.int64); st = s[tt]
                    if len(tt) > 24:
                        g = len(s) - np.searchsorted(np.sort(s), st, side="right")
                    else:
                        g = np.array([int((s > v).sum()) for v in st], dtype=np.int64)
                    sn = sx[a + r]
                    if sn is not None and len(sn):
                        ss = s[np.asarray(sn, dtype=np.int64)]
                        g = g - np.array([int((ss > v).sum()) for v in st], dtype=np.int64)
                    c1.append(np.full(len(tt), uid[a + r], dtype=np.int32)); c2.append(ids[tt]); c3.append(1.0 + g)
            cat = lambda xs, dt: np.concatenate(xs).astype(dt) if xs else np.zeros(0, dtype=dt)
            yield pd.DataFrame({"user_id": cat(c1, np.int32), "recipe_id": cat(c2, np.int32), "rank_als": cat(c3, np.float64)})
    return fn
rk_als = inp_a.repartition(NPARTS, "user_id").mapInPandas(als_rank_udf(bcv), schema="user_id int, recipe_id int, rank_als double")

# ---------- B-3 / C-2. 콘텐츠 기반이 정답을 둔 순위와, 정답이 사용자 프로필과 닮은 정도(코사인 유사도)
it = ItemTerms(spark)
RT, nv = it.matrix(cfg["cb"]["fields"], cfg["cb"]["max_df"])
bc = broadcast_matrix(spark, RT, it.recipe_ids)
lists = user_lists(seen, ridx)
test_c = test.join(F.broadcast(ridx), "recipe_id").groupBy("user_id").agg(F.collect_list("ridx").alias("tidx"))
inp_c = lists.join(test_c, "user_id")

def cb_rank_udf(bc, topt, cost_max=15000000, group=1024):
    """입력: user_id, seen, liked, tidx / 출력: 정답마다 순위(점수가 0이면 NaN), 프로필과의 코사인, 사용자별 1위 추천·전체 평균의 코사인"""
    def fn(batches):
        import numpy as np, pandas as pd, scipy.sparse as sp
        d = bc.value; V, n_items = d["shape"]
        RT = sp.csr_matrix((d["data"], d["indices"], d["indptr"]), shape=(V, n_items))
        ids = d["recipe_ids"]; plen = np.diff(d["indptr"]).astype(np.float64)
        dense = np.zeros(n_items, dtype=np.float32)
        for pdf in batches:
            uid = pdf["user_id"].to_numpy(); liked = pdf["liked"].to_numpy(); seen = pdf["seen"].to_numpy(); tx = pdf["tidx"].to_numpy()
            c = [[] for _ in range(7)]
            for a in range(0, len(uid), group):
                b = min(len(uid), a + group); g = b - a
                lens = np.fromiter((len(v) for v in liked[a:b]), dtype=np.int64, count=g)
                if lens.sum() == 0:
                    continue
                cols = np.concatenate([np.asarray(v, dtype=np.int32) for v in liked[a:b] if len(v)])
                rows = np.repeat(np.arange(g, dtype=np.int32), lens)
                L = sp.csr_matrix((np.ones(len(cols), dtype=np.float32), (rows, cols)), shape=(g, n_items))
                U = (RT @ L.T.tocsr()).T.tocsr()
                if topt > 0:
                    U = _keep_top(U, topt)
                un = np.sqrt(np.asarray(U.multiply(U).sum(axis=1)).ravel())
                pat = U.copy(); pat.data[:] = 1.0
                cs = np.cumsum(pat @ plen); start = 0
                while start < g:
                    base = cs[start - 1] if start else 0.0
                    end = min(g, max(start + 1, int(np.searchsorted(cs, base + cost_max, side="right"))))
                    S = (U[start:end] @ RT).tocsr()
                    for r in range(end - start):
                        i = a + start + r
                        if lens[start + r] == 0 or un[start + r] == 0:
                            continue
                        lo, hi = S.indptr[r], S.indptr[r + 1]
                        cand = S.indices[lo:hi]; val = S.data[lo:hi]
                        dense[cand] = val
                        tt = np.asarray(tx[i], dtype=np.int64); st = dense[tt].copy()
                        sn = np.asarray(seen[i], dtype=np.int64); ss = dense[sn].copy() if len(sn) else np.zeros(0, dtype=np.float32)
                        if len(tt) > 24:
                            gq = len(val) - np.searchsorted(np.sort(val), st, side="right")
                        else:
                            gq = np.array([int((val > v).sum()) for v in st], dtype=np.int64)
                        gq = gq - np.array([int((ss > v).sum()) for v in st], dtype=np.int64)
                        if len(sn):
                            dense[sn] = 0.0
                        top1 = float(dense[cand].max()) if len(cand) else 0.0
                        dense[cand] = 0.0
                        n = len(tt); u = float(un[start + r])
                        c[0].append(np.full(n, uid[i], dtype=np.int32)); c[1].append(ids[tt])
                        c[2].append(np.where(st > 0, 1.0 + gq, np.nan)); c[3].append(st / u)
                        c[4].append(np.full(n, top1 / u)); c[5].append(np.full(n, float(val.sum()) / n_items / u))
                        c[6].append(np.full(n, len(cand) - int((ss > 0).sum())))
                    start = end
            cat = lambda xs, dt: np.concatenate(xs).astype(dt) if xs else np.zeros(0, dtype=dt)
            yield pd.DataFrame({"user_id": cat(c[0], np.int32), "recipe_id": cat(c[1], np.int32), "rank_cb": cat(c[2], np.float64),
                                "cos": cat(c[3], np.float64), "cos_top1": cat(c[4], np.float64), "cos_mean": cat(c[5], np.float64),
                                "ncand": cat(c[6], np.int32)})
    return fn
rk_cb = inp_c.repartition(NPARTS, "user_id").mapInPandas(
    cb_rank_udf(bc, cfg["cb"]["topt"]),
    schema="user_id int, recipe_id int, rank_cb double, cos double, cos_top1 double, cos_mean double, ncand int")

# ---------- C-1. 정답은 사용자가 전에 좋아한 범주(레시피 군집 40개) 안에 있었는가
rc = spark.read.parquet(BASE + "/features/recipe_cluster").select("recipe_id", "cluster")
csize = rc.groupBy("cluster").count().withColumn("share", F.col("count") / F.lit(N_ALL)).select("cluster", "share")
uc = seen.filter("rating >= 4").join(F.broadcast(rc), "recipe_id").select("user_id", "cluster").distinct().cache()
chance = uc.join(F.broadcast(csize), "cluster").groupBy("user_id").agg(F.sum("share").alias("chance"), F.count("*").alias("n_cl"))
same = (test.join(F.broadcast(rc), "recipe_id").join(uc.withColumn("same", F.lit(1)), ["user_id", "cluster"], "left")
        .select("user_id", "recipe_id", F.coalesce(F.col("same"), F.lit(0)).alias("same")).join(chance, "user_id", "left"))

# ---------- 저장된 추천 목록에서 맞힌 정답 (검산과 D에 쓴다)
recs = {m: spark.read.parquet(BASE + "/results/recs_" + m) for m in M}
R = T.select("user_id", "recipe_id", "prank", "c").join(rk_pop, KEY, "left").join(rk_als, KEY, "left").join(rk_cb, KEY, "left").join(same, KEY, "left")
for m in M:
    R = R.join(recs[m].select("user_id", "recipe_id", F.col("rank").alias("hit_" + m)), KEY, "left")
R.write.mode("overwrite").parquet(BASE + "/results/explain_pairs")
P = spark.read.parquet(BASE + "/results/explain_pairs").toPandas().sort_values(KEY).reset_index(drop=True)
lap("B_C_ranks")
assert len(P) == out["n_pairs"], (len(P), out["n_pairs"])

# 검산: 저장된 추천 목록(상위 10개)에 들어 있던 정답은 다시 계산한 순위도 10위 안이어야 한다
out["check"] = {}
for m in M:
    h = P["hit_" + m].notna(); r = P["rank_" + m]
    out["check"][m] = {"stored_hits": int(h.sum()), "same_rank": int((r[h] == P["hit_" + m][h]).sum()),
                       "recomputed_top10": int((r <= 10).sum()), "recomputed_top10_also_stored": int(((r <= 10) & h).sum())}

NS = [10, 30, 100, 300, 1000, 3000, 10000, 30000, 100000]
n = len(P)
reach = {"pop": out["n_train_items"], "als": out["n_als_items"]}
B = {"N": NS, "recall_at": {}, "unreachable": {}, "pct_mean": {}, "pct_median": {}}
for m in M:
    r = P["rank_" + m].to_numpy(dtype=np.float64)
    B["recall_at"][m] = [float(np.nansum(r <= k) / n) for k in NS]
    B["unreachable"][m] = float(np.isnan(r).mean())
    nr = P["ncand"].fillna(0).to_numpy(dtype=np.float64) if m == "cb" else np.full(n, reach[m], dtype=np.float64)
    eff = np.where(np.isnan(r), nr + (N_ALL - nr) / 2.0, r)          # 순위를 줄 수 없는 정답은 남은 레시피의 한가운데로 본다
    B["pct_mean"][m] = float((eff / N_ALL).mean()); B["pct_median"][m] = float(np.median(eff / N_ALL))
out["B"] = B

hp = P["cos"].notna()
Cq = P[hp]
out["C"] = {"pairs_with_profile": int(hp.sum()),
            "same_cluster": float(P["same"].mean()), "same_cluster_chance": float(P["chance"].fillna(0).mean()),
            "same_cluster_pos_only": float(P.loc[P["chance"].notna(), "same"].mean()),
            "chance_pos_only": float(P.loc[P["chance"].notna(), "chance"].mean()),
            "cos_true_mean": float(Cq["cos"].mean()), "cos_true_median": float(Cq["cos"].median()),
            "cos_true_zero": float((Cq["cos"] == 0).mean()),
            "cos_top1_mean": float(Cq.drop_duplicates("user_id")["cos_top1"].mean()),
            "cos_all_mean": float(Cq.drop_duplicates("user_id")["cos_mean"].mean()),
            "cos_hist": np.histogram(Cq["cos"].to_numpy(), bins=np.linspace(0, 1, 21))[0].tolist(),
            "cos_top1_hist": np.histogram(Cq.drop_duplicates("user_id")["cos_top1"].to_numpy(), bins=np.linspace(0, 1, 21))[0].tolist()}
Cn = P[P["chance"].notna()]
grp = pd.cut(Cn["n_cl"], [0, 1, 3, 9, 40], labels=["1개", "2~3개", "4~9개", "10개 이상"])
out["C"]["by_n_clusters"] = [{"group": g, "pairs": int((grp == g).sum()), "same": float(Cn.loc[grp == g, "same"].mean()) if (grp == g).any() else 0.0,
                              "chance": float(Cn.loc[grp == g, "chance"].mean()) if (grp == g).any() else 0.0}
                             for g in ["1개", "2~3개", "4~9개", "10개 이상"]]
out["C"]["no_profile"] = float((~hp).mean()); out["C"]["zero_overlap"] = float((P["cos"] == 0).mean())
lap("B_C_summary")

# ---------- D. 추천 목록과 맞힌 정답의 겹침
D = {"bins": BINS, "rec_slots": {}, "rec_by_bin": {}, "list_overlap": {}, "hit_pairs": {}, "hit_by_bin": {}, "hit_items": {}}
for m in M:
    rb = recs[m].join(prank.select("recipe_id", "prank"), "recipe_id", "left").groupBy(bin_col(F.col("prank"))).count().toPandas().set_index("b")["count"]
    D["rec_by_bin"][m] = [int(rb.get(i, 0)) for i in range(7)]; D["rec_slots"][m] = int(sum(D["rec_by_bin"][m]))
for a, b in [("pop", "als"), ("pop", "cb"), ("als", "cb")]:
    both = recs[a].select("user_id").distinct().join(recs[b].select("user_id").distinct(), "user_id").count()
    ov = recs[a].select(KEY).join(recs[b].select(KEY), KEY).count()
    D["list_overlap"][a + "_" + b] = {"users_with_both": int(both), "same_slots": int(ov), "mean_same_of_10": float(ov / max(1, both))}
pb = np.where(P["prank"].isna(), 6, np.searchsorted(EDGES, P["prank"].fillna(1).to_numpy(), side="left"))
for m in M:
    h = P["hit_" + m].notna().to_numpy()
    D["hit_pairs"][m] = int(h.sum()); D["hit_by_bin"][m] = [int((h & (pb == i)).sum()) for i in range(7)]
    D["hit_items"][m] = int(P.loc[h, "recipe_id"].nunique())
hc = P["hit_cb"].notna(); ho = P["hit_pop"].notna() | P["hit_als"].notna()
D["cb_hits_also_other"] = int((hc & ho).sum()); D["cb_hits_only"] = int((hc & ~ho).sum())
D["pop_als_same_pair"] = int((P["hit_pop"].notna() & P["hit_als"].notna()).sum())
med = lambda v: float(v.median()) if len(v) else 0.0
D["cb_hit_median_c"] = med(P.loc[hc, "c"].fillna(0)); D["pop_hit_median_c"] = med(P.loc[P["hit_pop"].notna(), "c"])
D["als_hit_median_c"] = med(P.loc[P["hit_als"].notna(), "c"])
out["D"] = D
lap("D_overlap")

# ---------- E. 어떤 사용자에게 어느 기법이 맞았는가
ut = spark.read.parquet(BASE + "/results/user_table").toPandas()
gap = (seen.groupBy("user_id").agg(F.max("date").alias("d0")).join(test_all.groupBy("user_id").agg(F.min("date").alias("d1")), "user_id")
       .select("user_id", F.datediff("d1", "d0").alias("gap_days"))).toPandas()
ut = ut.merge(gap, on="user_id", how="left").sort_values("user_id").reset_index(drop=True)
nd = ut[["ndcg_" + m for m in M]].to_numpy(); mx = nd.max(axis=1)
lab = np.where((nd == mx[:, None]).sum(axis=1) == 1, np.array(M)[nd.argmax(axis=1)], "tie"); lab[mx == 0] = "zero"
ut["label"] = lab
for m in M:
    ut["h_" + m] = (ut["recall_" + m] > 0).astype(int)
def by(col, edges, names, ci=False):
    g = pd.cut(ut[col], edges, labels=names)
    rows = []
    for nm in names:
        s = ut[g == nm]; L = s[s["label"].isin(M)]
        row = {"group": nm, "users": int(len(s)), "labeled": int(len(L)),
               **{"hit_" + m: float(s["h_" + m].mean()) if len(s) else 0.0 for m in M},
               **{"ndcg_" + m: float(s["ndcg_" + m].mean()) if len(s) else 0.0 for m in M},
               **{"best_" + m: int((L["label"] == m).sum()) for m in M}}
        if ci and len(s):                                           # 같은 사용자 짝의 NDCG 차이와 95% 부트스트랩 신뢰구간
            for a, b in [("cb", "pop"), ("cb", "als"), ("als", "pop")]:
                row["%s_minus_%s" % (a, b)] = list(boot_ci(s["ndcg_" + a].to_numpy() - s["ndcg_" + b].to_numpy()))
        rows.append(row)
    return rows
INF = 10 ** 9
E = {"label_counts": {k: int(v) for k, v in ut["label"].value_counts().items()},
     "hit_users": {m: int(ut["h_" + m].sum()) for m in M}, "hit_any": int((ut[["h_" + m for m in M]].sum(axis=1) > 0).sum()),
     "hit_pop_and_als": int(((ut["h_pop"] == 1) & (ut["h_als"] == 1)).sum()),
     "hit_cb_only": int(((ut["h_cb"] == 1) & (ut["h_pop"] == 0) & (ut["h_als"] == 0)).sum()),
     "both_als_higher": int(((ut["h_pop"] == 1) & (ut["h_als"] == 1) & (ut["ndcg_als"] > ut["ndcg_pop"])).sum()),
     "both_pop_higher": int(((ut["h_pop"] == 1) & (ut["h_als"] == 1) & (ut["ndcg_pop"] > ut["ndcg_als"])).sum()),
     "nrel_mean": float(ut["nrel"].mean()), "nrel_one": float((ut["nrel"] == 1).mean()),
     "by_bucket": by("n_train", [0, 1, 2, 4, 9, 19, 49, INF], ["1", "2", "3-4", "5-9", "10-19", "20-49", "50+"]),
     "by_span": by("span_days", [-1, 0, 3, 30, 365, INF], ["같은 날", "1~3일", "4~30일", "31~365일", "1년 초과"]),
     "by_gap": by("gap_days", [-1, 0, 7, 30, 365, INF], ["같은 날", "1~7일 뒤", "8~30일 뒤", "31~365일 뒤", "1년 넘어서"], ci=True),
     "by_pop": by("avg_log_pop", [-1] + [float(v) for v in ut["avg_log_pop"].quantile([0.25, 0.5, 0.75])] + [INF],
                  ["가장 덜 알려진 25%", "25~50%", "50~75%", "가장 유명한 25%"])}
E["hit_regions"] = {"%d%d%d" % k: int(v) for k, v in ut.groupby(["h_pop", "h_cb", "h_als"]).size().items()}   # 자리: pop, cb, als
cols = ["n_train", "n_pos", "span_days", "gap_days", "avg_log_pop", "n_topics", "topic_entropy", "n_terms", "nrel"]
E["persona_median"] = {k: {c: float(v) for c, v in row.items()} for k, row in ut.groupby("label")[cols].median().to_dict("index").items()}
E["win_gap_mean"] = {}
srt = np.sort(nd, axis=1)
for m in M:
    w = ut["label"] == m
    E["win_gap_mean"][m] = float((srt[w.to_numpy(), 2] - srt[w.to_numpy(), 1]).mean()) if w.any() else 0.0
out["E"] = E
lap("E_users")

# ---------- F. 실제 사용자 예: 기법별로 "그 기법이 가장 좋았던 사용자" 가운데 기록이 짧은 사용자(번호가 가장 작은 사람)를 한 명씩
ex_users = {}
for m in M:
    cnd = ut[(ut["label"] == m) & (ut["n_pos"] >= 2) & (ut["n_pos"] <= 6) & (ut["n_train"] <= 8) & (ut["nrel"] <= 3)]
    if len(cnd):
        ex_users[m] = int(cnd["user_id"].min())
out["F"] = []
if ex_users:
    ids = list(ex_users.values())
    tr = seen.filter(F.col("user_id").isin(ids)).join(names, "recipe_id").orderBy("user_id", "date", "recipe_id").toPandas()
    te = test.filter(F.col("user_id").isin(ids)).join(names, "recipe_id").toPandas()
    rr = {k: recs[k].filter(F.col("user_id").isin(ids)).join(names, "recipe_id").orderBy("user_id", "rank").toPandas() for k in M}
    for m, u in ex_users.items():
        truth = set(te.loc[te["user_id"] == u, "recipe_id"])
        out["F"].append({"best": m, "user_id": u,
                         "train": [{"name": r["name"], "rating": int(r["rating"]), "date": str(r["date"])[:10]} for _, r in tr[tr["user_id"] == u].iterrows()],
                         "answers": te.loc[te["user_id"] == u, "name"].tolist(),
                         "recs": {k: [{"rank": int(r["rank"]), "name": r["name"], "hit": bool(r["recipe_id"] in truth)}
                                      for _, r in rr[k][rr[k]["user_id"] == u].iterrows()] for k in M}})
lap("F_examples")

P.to_csv(RES + "/explain_pairs.csv", index=False, float_format="%.6g")
ut[["user_id", "gap_days", "label"]].to_csv(RES + "/explain_users.csv", index=False)
out["sec"] = lap.sec
json.dump(out, open(RES + "/explain.json", "w"), ensure_ascii=False, indent=1)
spark.stop()

# ================================================================ 화면 출력
pc = lambda v: "%5.1f%%" % (100.0 * v)
print("== 대상: 정답 %d쌍(사용자 %d명, 평가 구간에서 4점 이상 준 레시피), 전체 레시피 %d개" % (out["n_pairs"], out["n_users"], N_ALL))
print("== 검산: 저장된 추천 목록의 적중과 다시 계산한 순위 비교")
for m in M:
    k = out["check"][m]
    print("   %-4s 저장된 적중 %5d쌍 중 순위 일치 %5d쌍 | 다시 계산한 10위 안 %5d쌍 중 저장된 적중 %5d쌍" % (
        m, k["stored_hits"], k["same_rank"], k["recomputed_top10"], k["recomputed_top10_also_stored"]))
A = out["A"]
print("== [A] 정답은 인기 순위(학습 구간에서 4점 이상 받은 횟수 순)의 어디에 있는가")
print("   인기 순위            레시피 수   학습 구간 4점 이상 평가   정답(평가 구간)")
for i, b in enumerate(BINS):
    print("   %-16s %9d   %9d (%s)      %7d (%s)" % (b, A["items"][i], A["train_pos"][i], pc(A["train_pos"][i] / n_pos_train),
                                                       A["test_pairs"][i], pc(A["test_pairs"][i] / n)))
print("== [B] 각 기법은 정답을 몇 등에 두었는가: 상위 N개 안에 든 정답의 비율")
print("   N        " + "".join("%8d" % k for k in NS))
for m in M:
    print("   %-8s " % m + "".join("%7.2f%%" % (100 * v) for v in B["recall_at"][m]))
print("   순위를 줄 수 없는 정답: pop %s (학습 구간에 없는 레시피), als %s (4점 이상이 없던 레시피 포함)" % (pc(B["unreachable"]["pop"]), pc(B["unreachable"]["als"])))
print("                           cb  %s (프로필 없음 %s + 프로필과 겹치는 항목 없음 %s)" % (
    pc(B["unreachable"]["cb"]), pc(out["C"]["no_profile"]), pc(out["C"]["zero_overlap"])))
print("   정답의 평균 위치(상위 %%, 낮을수록 좋음, 무작위면 50%%): pop %s  cb %s  als %s" % (
    pc(B["pct_mean"]["pop"]), pc(B["pct_mean"]["cb"]), pc(B["pct_mean"]["als"])))
Cx = out["C"]
print("== [C] 정답은 사용자의 취향과 얼마나 닮았는가")
print("   전에 좋아한 범주(군집 40개) 안에 있던 정답 %s (4점 이상 기록이 있는 사용자만 %s, 무작위로 고르면 %s)" % (
    pc(Cx["same_cluster"]), pc(Cx["same_cluster_pos_only"]), pc(Cx["chance_pos_only"])))
for r in Cx["by_n_clusters"]:
    print("      전에 좋아한 범주가 %-8s 인 사용자의 정답 %6d쌍: 같은 범주 %s (무작위 기대 %s)" % (r["group"], r["pairs"], pc(r["same"]), pc(r["chance"])))
print("   프로필과의 코사인 유사도: 정답 평균 %.3f (0인 정답 %s) | 콘텐츠 기반 1위 추천 평균 %.3f | 전체 레시피 평균 %.3f" % (
    Cx["cos_true_mean"], pc(Cx["cos_true_zero"]), Cx["cos_top1_mean"], Cx["cos_all_mean"]))
print("   인기 1~5위 레시피(4점 이상 횟수): " + " / ".join("%s(%d)" % (" ".join(t["name"].split())[:24], t["c"]) for t in A["top10"][:3]))
print("                                     " + " / ".join("%s(%d)" % (" ".join(t["name"].split())[:24], t["c"]) for t in A["top10"][3:5]))
print("== [D] 추천 목록과 적중의 겹침")
print("   기법   추천 칸 수   인기 300위 안   301~1,000위   1,000위 밖·학습에 없음 | 적중 쌍  적중 레시피 종류  적중 레시피의 인기(중앙값)")
for m in M:
    q = D["rec_slots"][m]; rb = D["rec_by_bin"][m]
    print("   %-4s  %9d      %s        %s          %s          | %6d   %10d      %10d회" % (
        m, q, pc(sum(rb[:3]) / q), pc(rb[3] / q), pc(sum(rb[4:]) / q), D["hit_pairs"][m], D["hit_items"][m], D[m + "_hit_median_c"]))
for k, v in D["list_overlap"].items():
    print("   추천 목록 겹침 %-8s 사용자당 10개 중 평균 %.2f개 같음" % (k, v["mean_same_of_10"]))
print("   콘텐츠 기반이 맞힌 정답 %d쌍 중 다른 기법도 맞힌 것 %d쌍, 콘텐츠 기반만 맞힌 것 %d쌍 (학습 구간에 없던 레시피 %d쌍)" % (
    D["hit_pairs"]["cb"], D["cb_hits_also_other"], D["cb_hits_only"], D["hit_by_bin"]["cb"][6]))
print("== [E] 어떤 사용자에게 어느 기법이 맞았는가 (적중 = 추천 10개 중 정답이 하나라도 있음)")
print("   적중 사용자: pop %d명, cb %d명, als %d명, 하나라도 %d명 (정답이 1개뿐인 사용자 %s)" % (
    E["hit_users"]["pop"], E["hit_users"]["cb"], E["hit_users"]["als"], E["hit_any"], pc(E["nrel_one"])))
print("   pop·als 둘 다 적중 %d명 (als가 정답을 더 앞에 둠 %d명, pop이 더 앞에 둠 %d명) | cb만 적중 %d명" % (
    E["hit_pop_and_als"], E["both_als_higher"], E["both_pop_higher"], E["hit_cb_only"]))
def show(title, rows):
    print("   -- %s" % title)
    print("      구분                  사용자   적중률 pop    cb     als   | 가장 좋았던 기법 pop / cb / als (명)")
    for r in rows:
        print("      %-18s %7d   %6.2f%% %6.2f%% %6.2f%%  | %4d / %4d / %4d" % (
            r["group"], r["users"], 100 * r["hit_pop"], 100 * r["hit_cb"], 100 * r["hit_als"], r["best_pop"], r["best_cb"], r["best_als"]))
show("학습 구간 평가 수", E["by_bucket"])
show("학습 구간 활동 기간", E["by_span"])
show("마지막 학습 평가에서 다음 평가까지의 간격 (평가 구간 정보를 쓰는 사후 분석)", E["by_gap"])
print("   -- 다음 평가까지의 간격별 NDCG@10 (괄호는 같은 사용자 짝 차이의 95% 신뢰구간)")
print("      구분               사용자    pop      cb       als     | cb - pop                      cb - als")
for r in E["by_gap"]:
    d1, d2 = r["cb_minus_pop"], r["cb_minus_als"]
    print("      %-14s %7d   %.4f   %.4f   %.4f  | %+.4f (%+.4f ~ %+.4f)   %+.4f (%+.4f ~ %+.4f)" % (
        r["group"], r["users"], r["ndcg_pop"], r["ndcg_cb"], r["ndcg_als"], d1[0], d1[1], d1[2], d2[0], d2[1], d2[2]))
show("평가한 레시피의 인기도", E["by_pop"])
print("   -- 가장 좋았던 기법별 사용자의 중앙값")
print("      기법   사용자  평가 수  4점 이상  활동 기간(일)  다음 평가 간격(일)  좋아한 범주 수  레시피 인기도")
for m in M:
    q = E["persona_median"].get(m, {})
    if q:
        print("      %-5s %6d  %6.0f  %7.0f  %12.0f  %16.0f  %12.0f  %12.2f" % (
            m, E["label_counts"].get(m, 0), q["n_train"], q["n_pos"], q["span_days"], q["gap_days"], q["n_topics"], q["avg_log_pop"]))
print("== [F] 실제 사용자 예 (★ = 정답과 일치)")
cut = lambda t, k=30: " ".join(t.split())[:k]
for e in out["F"]:
    print("   -- %s이(가) 가장 좋았던 사용자 %d: 학습 구간에 평가 %d건" % (e["best"], e["user_id"], len(e["train"])))
    print("      좋아한 레시피: " + " | ".join("%s(%d점)" % (cut(t["name"], 26), t["rating"]) for t in e["train"][:3])
          + (" 외 %d건" % (len(e["train"]) - 3) if len(e["train"]) > 3 else ""))
    print("      정답(이후 4점 이상): " + " | ".join(cut(t, 40) for t in e["answers"][:2]))
    for k in M:
        hit = [t for t in e["recs"][k] if t["hit"]]
        print("      %-4s 추천 1~3위: " % k + " | ".join(("★" if t["hit"] else "") + cut(t["name"], 27) for t in e["recs"][k][:3])
              + ("  [정답 적중 %d위]" % hit[0]["rank"] if hit else ""))
print("== 소요 시간(초): " + ", ".join("%s %.1f" % kv for kv in out["sec"].items()))
