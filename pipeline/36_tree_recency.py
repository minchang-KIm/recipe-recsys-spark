# -*- coding: utf-8 -*-
# 5단계 보충 [분석]: 추천 시점의 정보인 "쉰 기간"을 선택 기준에 넣어 본다.
#   해석 분석(35_explain.py)에서 콘텐츠 기반은 다음 평가를 같은 날 남긴 사용자에게만 잘 맞았다.
#   쉰 기간(gap_days) = 학습 구간의 마지막 평가일부터 평가 구간의 첫 평가일까지의 날 수.
#   추천을 요청받은 시점에 시스템이 알 수 있는 값이고, 사용자가 무엇을 평가할지는 담고 있지 않다.
#   30_tree.py와 같은 라벨, 같은 가중치, 같은 묶음(난수 100+r)으로 교차검증해 기존 트리와 바로 비교한다.
#   - 특성 조합 3종: 쉰 기간만 / 평가 수 + 쉰 기간 / 기존 11개 + 쉰 기간, 각각 가중치 없음·있음
#   - 대조: 기존 11개 특성의 가중 트리를 다시 계산해 tree.json의 값과 같은지 확인
import sys, json, re
import numpy as np, pandas as pd
from pyspark.sql import functions as F
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.classification import DecisionTreeClassifier
from recsys_common import get_spark, BASE, RES, Lap, boot_ci, load_split

DEPTH = int(sys.argv[1]) if len(sys.argv) > 1 else 3
REPS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
NF = 5
spark = get_spark("recsys-36-tree-recency"); spark.conf.set("spark.sql.shuffle.partitions", "8"); lap = Lap()
M = ["pop", "cb", "als"]
FE_RATING = ["n_train", "n_pos", "mean_rating", "avg_log_pop", "span_days"]
FE_TEXT = ["n_terms", "conc", "mean_review_len", "n_topics", "topic_entropy", "top_topic_share"]
FSETS = {"gap": ["gap_days"], "n_gap": ["n_train", "gap_days"], "all_gap": FE_RATING + FE_TEXT + ["gap_days"], "all": FE_RATING + FE_TEXT}
VARS = {}
for k in ["gap", "n_gap", "all_gap"]:
    VARS["tree_" + k] = (FSETS[k], False); VARS["tree_" + k + "_w"] = (FSETS[k], True)
VARS["tree_all_w"] = (FSETS["all"], True)                 # 대조: 30_tree.py의 전체 특성 가중 트리

# ---------- 쉰 기간: 사용자별 마지막 학습 평가일과 첫 평가 구간 평가일의 차이
x = load_split(spark)
gap = (x.filter("part <> 'test'").groupBy("user_id").agg(F.max("date").alias("d0"))
       .join(x.filter("part = 'test'").groupBy("user_id").agg(F.min("date").alias("d1")), "user_id")
       .select("user_id", F.datediff("d1", "d0").alias("gap_days")))
pdf = (spark.read.parquet(BASE + "/results/user_table").join(gap, "user_id", "left").toPandas()
       .sort_values("user_id").reset_index(drop=True))
assert pdf["gap_days"].notna().all()
n = len(pdf)
nd = pdf[["ndcg_" + m for m in M]].values
srt = np.sort(nd, axis=1); mx = srt[:, -1]; gp = srt[:, -1] - srt[:, -2]
pdf["label"] = nd.argmax(axis=1).astype(float)
pdf["usable"] = gp > 0
pdf["w"] = np.where(pdf["usable"], gp, 0.0)
out = {"depth": DEPTH, "reps": REPS, "folds": NF, "n_users": int(n), "n_usable": int(pdf["usable"].sum()),
       "gap_quantiles": {str(q): float(pdf["gap_days"].quantile(q)) for q in [0.1, 0.25, 0.5, 0.75, 0.9]},
       "same_day_share": float((pdf["gap_days"] == 0).mean())}
for r in range(REPS):
    pdf["f%d" % r] = np.random.RandomState(100 + r).randint(0, NF, n)
FE_ALL = FE_RATING + FE_TEXT + ["gap_days"]
cols = ["user_id", "label", "usable", "w"] + FE_ALL + ["f%d" % r for r in range(REPS)]
sdf = spark.createDataFrame(pdf[cols].astype({c: float for c in FE_ALL})).cache(); sdf.count()
lap("load")

# ---------- 평가 수 x 쉰 기간(같은 날 / 하루 이상)별 평균 NDCG@10
bins = [0, 2, 9, 10**9]; bl = ["1~2건", "3~9건", "10건 이상"]
bk = np.array(bl)[np.searchsorted(bins, pdf["n_train"].values, side="left") - 1]
same = pdf["gap_days"].values == 0
out["cross"] = []
for b in bl:
    for nm_, mk in [("같은 날", same), ("하루 이상 뒤", ~same)]:
        s = (bk == b) & mk
        row = {"bucket": b, "gap": nm_, "users": int(s.sum()), **{"ndcg_" + m: float(nd[s, i].mean()) for i, m in enumerate(M)}}
        row["cb_minus_pop"] = list(boot_ci(nd[s, 1] - nd[s, 0])); row["als_minus_pop"] = list(boot_ci(nd[s, 2] - nd[s, 0]))
        out["cross"].append(row)
lap("cross_table")

def fit(cols_, weighted, df):
    va = VectorAssembler(inputCols=cols_, outputCol="f")
    kw = {"weightCol": "w"} if weighted else {}
    dt = DecisionTreeClassifier(featuresCol="f", labelCol="label", maxDepth=DEPTH, minInstancesPerNode=20, seed=7, **kw)
    return va, dt.fit(va.transform(df))

sel = {k: np.zeros((REPS, n)) for k in VARS}; pick = {k: np.zeros((REPS, n), dtype=int) for k in VARS}
uid = pdf["user_id"].values; pos = {u: i for i, u in enumerate(uid)}
print("== 교차검증 진행 (값은 트리가 고른 기법의 평균 NDCG@10, 가중치 없음/있음 순)", flush=True)
for r in range(REPS):
    fc = "f%d" % r
    for name, (cols_, wt) in VARS.items():
        for f in range(NF):
            va, mdl = fit(cols_, wt, sdf.filter(F.col("usable") & (F.col(fc) != f)))
            pr = mdl.transform(va.transform(sdf.filter(F.col(fc) == f))).select("user_id", "prediction").toPandas()
            ix = np.array([pos[u] for u in pr["user_id"].values]); p = pr["prediction"].astype(int).values
            sel[name][r, ix] = nd[ix, p]; pick[name][r, ix] = p
    print("   반복 %d: 쉰 기간 %.4f/%.4f  평가 수+쉰 기간 %.4f/%.4f  11개+쉰 기간 %.4f/%.4f  대조 %.4f  인기 %.4f  상한 %.4f" % (
        r + 1, sel["tree_gap"][r].mean(), sel["tree_gap_w"][r].mean(), sel["tree_n_gap"][r].mean(), sel["tree_n_gap_w"][r].mean(),
        sel["tree_all_gap"][r].mean(), sel["tree_all_gap_w"][r].mean(), sel["tree_all_w"][r].mean(), nd[:, 0].mean(), mx.mean()), flush=True)
lap("cross_validation")

single_sel = np.zeros((REPS, n)); single_pick = []
for r in range(REPS):
    fo = pdf["f%d" % r].values
    for f in range(NF):
        b = int(np.argmax(nd[fo != f].mean(axis=0))); single_pick.append(M[b])
        single_sel[r, fo == f] = nd[fo == f, b]
base = single_sel.mean(axis=0)
out["single_cv"] = list(boot_ci(base)); out["single_pick"] = {m: single_pick.count(m) for m in M}
out["oracle"] = list(boot_ci(mx))
usable = pdf["usable"].values
out["cv"] = {}
for name, (cols_, wt) in VARS.items():
    s = sel[name].mean(axis=0); d = s - base
    mu, lo, hi = boot_ci(d, n=5000)
    out["cv"][name] = {"features": cols_, "weighted": wt, "ndcg": list(boot_ci(s)), "diff_vs_single": [mu, lo, hi],
                       "rel_gain": mu / base.mean(), "per_rep": [float(v) for v in sel[name].mean(axis=1)],
                       "captured": mu / (mx.mean() - base.mean()),
                       "pick_share": {M[i]: float((pick[name] == i).mean()) for i in range(3)},
                       "label_acc": float((pick[name][:, usable] == pdf["label"].values[usable].astype(int)).mean()),
                       "users_better": int((d > 1e-12).sum()), "users_worse": int((d < -1e-12).sum())}
# 대조: 30_tree.py가 저장한 값과 같은가
try:
    old = json.load(open(RES + "/tree.json", encoding="utf-8"))["cv"]["tree_all_w"]["ndcg"][0]
    out["control"] = {"tree_json": old, "recomputed": out["cv"]["tree_all_w"]["ndcg"][0], "same": bool(abs(old - out["cv"]["tree_all_w"]["ndcg"][0]) < 1e-9)}
except Exception as e:
    out["control"] = {"error": str(e)}
# 쉰 기간 구간별로 가중 트리(평가 수 + 쉰 기간)가 고른 기법과 정확도
gb = [-1, 0, 7, 30, 365, 10**9]; gl = ["같은 날", "1~7일 뒤", "8~30일 뒤", "31~365일 뒤", "1년 넘어서"]
gk = np.array(gl)[np.searchsorted(gb, pdf["gap_days"].values, side="left") - 1]
out["by_gap"] = [{"group": g, "users": int((gk == g).sum()), "single": float(base[gk == g].mean()),
                  **{k: float(sel[k].mean(axis=0)[gk == g].mean()) for k in VARS},
                  "pick": {k: [float((pick[k][:, gk == g] == i).mean()) for i in range(3)] for k in VARS},
                  **{"ndcg_" + m: float(nd[gk == g, i].mean()) for i, m in enumerate(M)},
                  "oracle": float(mx[gk == g].mean())} for g in gl]
SHOW = "tree_n_gap_w"
lap("bootstrap")

def describe(name):
    cols_, wt = VARS[name]
    va, mdl = fit(cols_, wt, sdf.filter("usable"))
    tree = re.sub(r"feature (\d+)", lambda g: cols_[int(g.group(1))], mdl.toDebugString)
    tree = re.sub(r"Predict: (\d)\.0", lambda g: "-> " + M[int(g.group(1))], tree)
    return tree, dict(zip(cols_, [float(v) for v in mdl.featureImportances.toArray()]))
out["final"] = {}
for k in ["tree_gap_w", "tree_n_gap_w", "tree_all_gap_w"]:
    tr_, im_ = describe(k); out["final"][k] = {"tree": tr_, "importances": im_}
out["sec"] = lap.sec
json.dump(out, open(RES + "/tree_recency.json", "w"), ensure_ascii=False, indent=1)
names = list(VARS)
np.savetxt(RES + "/tree_recency_oof_ndcg.csv", np.column_stack([uid, pdf["gap_days"].values, base] + [sel[k].mean(axis=0) for k in names] + [mx]),
           delimiter=",", header="user_id,gap_days,single," + ",".join(names) + ",oracle", comments="", fmt=["%d", "%d"] + ["%.6f"] * (len(names) + 2))
spark.stop()

T = {"tree_gap": "쉰 기간만", "tree_n_gap": "평가 수 + 쉰 기간", "tree_all_gap": "11개 + 쉰 기간", "tree_all": "기존 11개(대조)"}
print("== 쉰 기간(마지막 학습 평가에서 평가 구간 첫 평가까지): 같은 날 %.1f%%, 중앙값 %d일, 사용자 %d명 (라벨 있는 사용자 %d명)" % (
    100 * out["same_day_share"], out["gap_quantiles"]["0.5"], n, out["n_usable"]))
print("== 평가 수 x 쉰 기간별 평균 NDCG@10 (괄호는 같은 사용자 짝 차이의 95% 신뢰구간)")
print("   평가 수     쉰 기간        사용자    pop      cb       als     | cb - pop                      als - pop")
for r in out["cross"]:
    a, b = r["cb_minus_pop"], r["als_minus_pop"]
    print("   %-9s %-11s %7d   %.4f   %.4f   %.4f  | %+.4f (%+.4f ~ %+.4f)   %+.4f (%+.4f ~ %+.4f)" % (
        r["bucket"], r["gap"], r["users"], r["ndcg_pop"], r["ndcg_cb"], r["ndcg_als"], a[0], a[1], a[2], b[0], b[1], b[2]))
print("== %d묶음 교차검증 %d회 반복 (30_tree.py와 같은 묶음), 전체 사용자 평균 NDCG@10 (괄호는 95%% 신뢰구간, 고른 기법은 인기/콘텐츠/협업)" % (NF, REPS))
print("   %-22s %.4f (%.4f~%.4f)" % ("단일 기법(인기 기반)", out["single_cv"][0], out["single_cv"][1], out["single_cv"][2]))
for k in names:
    c = out["cv"][k]; lab = T[k.replace("_w", "")] + (" (가중)" if c["weighted"] else "")
    print("   %-22s %.4f (%.4f~%.4f)  단일 대비 %+.4f (%+.4f~%+.4f) %+5.1f%%  고른 기법 %2.0f/%2.0f/%2.0f%%" % (
        lab, c["ndcg"][0], c["ndcg"][1], c["ndcg"][2], c["diff_vs_single"][0], c["diff_vs_single"][1], c["diff_vs_single"][2], 100 * c["rel_gain"],
        100 * c["pick_share"]["pop"], 100 * c["pick_share"]["cb"], 100 * c["pick_share"]["als"]))
print("   %-22s %.4f (%.4f~%.4f)" % ("상한(사용자별 최고)", out["oracle"][0], out["oracle"][1], out["oracle"][2]))
print("   대조: 기존 11개 특성 가중 트리 tree.json %s / 다시 계산 %.6f" % (
    ("%.6f (%s)" % (out["control"]["tree_json"], "일치" if out["control"]["same"] else "불일치")) if "tree_json" in out["control"] else "없음",
    out["cv"]["tree_all_w"]["ndcg"][0]))
print("== 쉰 기간 구간별 NDCG@10과 가중 트리(평가 수 + 쉰 기간)가 고른 기법")
print("   쉰 기간          사용자    인기     콘텐츠    협업    | 트리가 고른 기법(인기/콘텐츠/협업)    트리      상한")
for r in out["by_gap"]:
    pk = r["pick"][SHOW]
    print("   %-13s %7d   %.4f   %.4f   %.4f  |        %3.0f%% / %3.0f%% / %3.0f%%            %.4f   %.4f" % (
        r["group"], r["users"], r["ndcg_pop"], r["ndcg_cb"], r["ndcg_als"], 100 * pk[0], 100 * pk[1], 100 * pk[2], r[SHOW], r["oracle"]))
def compact(tree):
    """화면 출력용: 조건 줄 바로 아래의 잎을 같은 줄로 올리고 기준값을 소수 셋째 자리까지만 적는다"""
    ls = [re.sub(r"(\d+\.\d{4,})", lambda g: "%.3f" % float(g.group(1)), l) for l in tree.split("\n")[1:] if l.strip()]
    o = []
    for l in ls:
        if l.strip().startswith("->") and o and not o[-1].rstrip().endswith(("pop", "cb", "als")):
            o[-1] = o[-1] + "  " + l.strip()
        else:
            o.append(l)
    return o
for k in ["tree_n_gap_w", "tree_all_gap_w"]:
    fz = out["final"][k]
    print("== 최종 트리 (%s, 가중치 있음, 깊이 %d) 특성 중요도: %s" % (T[k.replace("_w", "")], DEPTH,
          ", ".join("%s %.2f" % (a, v) for a, v in sorted(fz["importances"].items(), key=lambda t: -t[1]) if v > 0)))
    print("\n".join("   " + l for l in compact(fz["tree"])))
print("== 소요 시간(초): " + ", ".join("%s %.1f" % kv for kv in out["sec"].items()))
