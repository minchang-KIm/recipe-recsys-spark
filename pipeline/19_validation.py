# -*- coding: utf-8 -*-
# 3단계 [모델 선택]: 평가용(test) 기록을 건드리지 않고, 검증용(val) 분할로 ALS 설정과 콘텐츠 기반 방식의 변형을 고른다.
#   fit 기록으로 추천 목록을 만들고, 사용자의 val 레시피(4점 이상)를 맞히는지 NDCG@10으로 비교한다.
import os, sys, json
import numpy as np
from pyspark.sql import functions as F
from recsys_common import (get_spark, BASE, RES, K, Lap, load_split, pop_recs, als_recs, user_metrics,
                           ItemTerms, user_lists, broadcast_matrix, content_recs)

VAL_N = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
NPARTS = int(os.environ.get("RECSYS_NPARTS", "12"))
spark = get_spark("recsys-19-validation"); lap = Lap(); out = {"val_n": VAL_N}
x = load_split(spark).cache()
fit = x.filter("part = 'fit'").select("user_id", "recipe_id", "rating").cache()
val = x.filter("part = 'val' and rating >= 4").select("user_id", "recipe_id")
out["n_fit"] = fit.count(); out["val_users_total"] = val.select("user_id").distinct().count()
users = val.select("user_id").distinct().orderBy(F.xxhash64("user_id")).limit(VAL_N).cache()      # 고정된 무작위 표본
out["val_users"] = users.count()
truth = val.join(F.broadcast(users), "user_id").cache()
seen = fit.join(F.broadcast(users), "user_id").cache(); seen.count()
lap("split")

def score(recs, name="m"):
    r = user_metrics(recs, truth, users, name).agg(F.avg("ndcg_" + name), F.avg("recall_" + name)).first()
    return float(r[0]), float(r[1])

# ---------- 인기 기반 (비교 기준)
_, rp = pop_recs(spark, fit, users, seen)
out["pop"] = dict(zip(["ndcg", "recall"], score(rp))); lap("pop")
print(".. pop                        NDCG@10 %.4f" % out["pop"]["ndcg"], flush=True)

# ---------- ALS: 차원(rank) x 신뢰도 계수(alpha) 격자
RANKS = [8, 16, 32, 64]; ALPHAS = [0.1, 1.0, 10.0, 40.0]
out["als"] = []
for rank in RANKS:
    for alpha in ALPHAS:
        nd, rc = score(als_recs(fit, users, seen, rank, alpha, 0.05))
        out["als"].append({"rank": rank, "alpha": alpha, "reg": 0.05, "ndcg": nd, "recall": rc})
        print(".. als rank=%-3d alpha=%-5g   NDCG@10 %.4f" % (rank, alpha, nd), flush=True)
lap("als_grid")

# ---------- 콘텐츠 기반: 사용하는 텍스트 필드 x 흔한 단어 제외 기준(maxDF), 그리고 프로필을 상위 25개 단어로 자른 이전 설정
it = ItemTerms(spark)
ridx = spark.read.parquet(BASE + "/features/recipe_terms").select("recipe_id", "ridx")
lists = user_lists(seen, ridx).cache(); lists.count()
lap("load_terms")
NAME = {"it": "재료+태그", "w": "텍스트", "itw": "재료+태그+텍스트"}
out["cb"] = []
for fields, maxdf, topt in [("it", 0.03, 25), ("it", 0.03, 0), ("it", 0.20, 0), ("w", 0.03, 0), ("w", 0.20, 0), ("itw", 0.03, 0), ("itw", 0.20, 0)]:
    RT, nv = it.matrix(fields, maxdf)
    bc = broadcast_matrix(spark, RT, it.recipe_ids)
    nd, rc = score(content_recs(lists, bc, K, topt, NPARTS))
    bc.destroy()
    out["cb"].append({"fields": fields, "max_df": maxdf, "topt": topt, "vocab": nv, "nnz": int(RT.nnz), "ndcg": nd, "recall": rc})
    print(".. cb %-6s maxDF=%.2f topt=%-3d NDCG@10 %.4f (단어 %d개)" % (fields, maxdf, topt, nd, nv), flush=True)
lap("cb_variants")

ba = max(out["als"], key=lambda r: r["ndcg"]); bc_ = max(out["cb"], key=lambda r: r["ndcg"])
out["chosen"] = {"als": {k: ba[k] for k in ["rank", "alpha", "reg"]}, "cb": {k: bc_[k] for k in ["fields", "max_df", "topt"]}}
out["sec"] = lap.sec
json.dump(out, open(RES + "/validation.json", "w"), ensure_ascii=False, indent=1)
spark.stop()

print("== 검증용 분할: fit %d건, 검증 대상 사용자 %d명 중 %d명 표본" % (out["n_fit"], out["val_users_total"], out["val_users"]))
print("== 인기 기반 NDCG@10 %.4f (Recall@10 %.4f)" % (out["pop"]["ndcg"], out["pop"]["recall"]))
print("== ALS 격자 (NDCG@10)   " + "".join("alpha=%-6g" % a for a in ALPHAS))
for rank in RANKS:
    print("   rank=%-3d            %s" % (rank, "".join("%.4f      " % r["ndcg"] for r in out["als"] if r["rank"] == rank)))
print("== 콘텐츠 기반 변형 (NDCG@10)")
for r in out["cb"]:
    print("   %-10s maxDF %2.0f%%  %-14s %.4f  (단어 %d개)" % (NAME[r["fields"]], 100 * r["max_df"],
          "프로필 상위 25개" if r["topt"] else "프로필 전체", r["ndcg"], r["vocab"]))
print("== 선택: ALS rank=%d alpha=%g / 콘텐츠 기반 %s, maxDF %.0f%%, %s" % (
    ba["rank"], ba["alpha"], NAME[bc_["fields"]], 100 * bc_["max_df"], "프로필 상위 25개" if bc_["topt"] else "프로필 전체"))
