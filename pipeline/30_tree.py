# -*- coding: utf-8 -*-
# 5단계 [분석]: 사용자 특성으로 추천 기법을 고르는 Decision Tree (MLlib)와 그 효과 검증
#   - 정답 라벨: 그 사용자에게 NDCG@10이 단독으로 가장 높았던 기법 (세 기법 모두 0점이거나 최고점이 같으면 학습에서 제외)
#   - 가중치: 가중 트리는 라벨마다 (1위 기법 NDCG - 2위 기법 NDCG)를 가중치로 준다. 기법을 잘못 고를 때 잃는 정확도가 큰 사용자를 더 중시한다.
#   - 검증: 사용자를 5묶음으로 나눈 교차검증을 반복한다. 모든 사용자는 자신이 학습에 쓰이지 않은 트리로 기법을 배정받는다.
#   - 비교: 단일 기법(학습 묶음에서 평균이 가장 높은 기법) / 특성 3종 x 가중치 유무 트리 6개 / 상한(사용자별 최고)
import sys, json, re
import numpy as np
from pyspark.sql import functions as F
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.classification import DecisionTreeClassifier
from recsys_common import get_spark, BASE, RES, Lap, boot_ci

DEPTH = int(sys.argv[1]) if len(sys.argv) > 1 else 3
REPS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
NF = 5
spark = get_spark("recsys-30-tree"); spark.conf.set("spark.sql.shuffle.partitions", "8"); lap = Lap()
M = ["pop", "cb", "als"]
FE_RATING = ["n_train", "n_pos", "mean_rating", "avg_log_pop", "span_days"]                              # 평가 기록에서 나온 특성
FE_TEXT = ["n_terms", "conc", "mean_review_len", "n_topics", "topic_entropy", "top_topic_share"]         # 텍스트에서 나온 특성
FSETS = {"n_train": ["n_train"], "rating": FE_RATING, "all": FE_RATING + FE_TEXT}
VARS = {}                                                                                                # 이름 -> (특성 목록, 가중치 사용)
for k, v in FSETS.items():
    VARS["tree_" + k] = (v, False); VARS["tree_" + k + "_w"] = (v, True)
pdf = spark.read.parquet(BASE + "/results/user_table").toPandas().sort_values("user_id").reset_index(drop=True)
n = len(pdf)
nd = pdf[["ndcg_" + m for m in M]].values
srt = np.sort(nd, axis=1); mx = srt[:, -1]; gap = srt[:, -1] - srt[:, -2]
pdf["label"] = nd.argmax(axis=1).astype(float)
pdf["usable"] = gap > 0                                   # 한 기법이 단독 1위인 사용자
pdf["w"] = np.where(pdf["usable"], gap, 0.0)
out = {"depth": DEPTH, "reps": REPS, "folds": NF, "n_users": int(n), "n_all_zero": int((mx == 0).sum()),
       "n_tie_nonzero": int(((mx > 0) & (gap == 0)).sum()), "n_usable": int(pdf["usable"].sum()),
       "label_counts": {M[i]: int(((pdf["label"] == i) & pdf["usable"]).sum()) for i in range(3)},
       "label_gap_sum": {M[i]: float(pdf.loc[(pdf["label"] == i) & pdf["usable"], "w"].sum()) for i in range(3)},
       "features": {"rating": FE_RATING, "text": FE_TEXT}}
for r in range(REPS):
    pdf["f%d" % r] = np.random.RandomState(100 + r).randint(0, NF, n)
cols = ["user_id", "label", "usable", "w"] + FE_RATING + FE_TEXT + ["f%d" % r for r in range(REPS)]
sdf = spark.createDataFrame(pdf[cols].astype({c: float for c in FE_RATING + FE_TEXT})).cache(); sdf.count()
lap("load")

def fit(cols_, weighted, df):
    va = VectorAssembler(inputCols=cols_, outputCol="f")
    kw = {"weightCol": "w"} if weighted else {}
    dt = DecisionTreeClassifier(featuresCol="f", labelCol="label", maxDepth=DEPTH, minInstancesPerNode=20, seed=7, **kw)
    return va, dt.fit(va.transform(df))

# 교차검증: sel[name][r, u] = 반복 r에서 사용자 u가 (자신이 빠진 학습으로 만든 트리에게) 배정받은 기법의 NDCG@10
sel = {k: np.zeros((REPS, n)) for k in VARS}; pick = {k: np.zeros((REPS, n), dtype=int) for k in VARS}
uid = pdf["user_id"].values; pos = {u: i for i, u in enumerate(uid)}
for r in range(REPS):
    fc = "f%d" % r
    for name, (cols_, wt) in VARS.items():
        for f in range(NF):
            va, mdl = fit(cols_, wt, sdf.filter(F.col("usable") & (F.col(fc) != f)))
            pr = mdl.transform(va.transform(sdf.filter(F.col(fc) == f))).select("user_id", "prediction").toPandas()
            ix = np.array([pos[u] for u in pr["user_id"].values]); p = pr["prediction"].astype(int).values
            sel[name][r, ix] = nd[ix, p]; pick[name][r, ix] = p
    print("   반복 %d: pop %.4f cb %.4f als %.4f | 트리(가중치 없음/있음) 평가 수 %.4f/%.4f, 평가 기록 %.4f/%.4f, 전체 특성 %.4f/%.4f | 상한 %.4f" % (
        r + 1, nd[:, 0].mean(), nd[:, 1].mean(), nd[:, 2].mean(),
        sel["tree_n_train"][r].mean(), sel["tree_n_train_w"][r].mean(), sel["tree_rating"][r].mean(), sel["tree_rating_w"][r].mean(),
        sel["tree_all"][r].mean(), sel["tree_all_w"][r].mean(), mx.mean()), flush=True)
lap("cross_validation")

# 단일 기법: 같은 교차검증으로 고른다. 학습 묶음에서 평균 NDCG@10이 가장 높은 기법 하나를 검증 묶음의 모든 사용자에게 적용.
single_sel = np.zeros((REPS, n)); single_pick = []
for r in range(REPS):
    fo = pdf["f%d" % r].values
    for f in range(NF):
        b = int(np.argmax(nd[fo != f].mean(axis=0))); single_pick.append(M[b])
        single_sel[r, fo == f] = nd[fo == f, b]
base = single_sel.mean(axis=0)
bi = int(np.argmax(nd.mean(axis=0)))
out["single"] = {m: list(boot_ci(nd[:, i])) for i, m in enumerate(M)}
out["single_cv"] = list(boot_ci(base))
out["single_pick"] = {m: single_pick.count(m) for m in M}
out["oracle"] = list(boot_ci(mx))
out["best_single"] = M[bi]
out["cv"] = {}
usable = pdf["usable"].values
for name, (cols_, wt) in VARS.items():
    s = sel[name].mean(axis=0)                           # 사용자별로 반복 평균
    d = s - base
    mu, lo, hi = boot_ci(d, n=5000)
    out["cv"][name] = {"features": cols_, "weighted": wt, "ndcg": list(boot_ci(s)), "diff_vs_single": [mu, lo, hi],
                       "rel_gain": mu / base.mean(), "per_rep": [float(v) for v in sel[name].mean(axis=1)],
                       "captured": mu / (mx.mean() - base.mean()),
                       "pick_share": {M[i]: float((pick[name] == i).mean()) for i in range(3)},
                       "label_acc": float((pick[name][:, usable] == pdf["label"].values[usable].astype(int)).mean()),
                       "users_better": int((d > 1e-12).sum()), "users_worse": int((d < -1e-12).sum())}
out["majority_acc"] = float((pdf["label"].values[usable] == bi).mean())                     # 항상 단일 기법을 고를 때의 라벨 적중률
bins = [0, 1, 2, 4, 9, 19, 49, 10**9]; labels = ["1", "2", "3-4", "5-9", "10-19", "20-49", "50+"]
bk = np.array(labels)[np.searchsorted(bins, pdf["n_train"].values, side="left") - 1]
out["by_bucket"] = {b: {"users": int((bk == b).sum()), "single": float(base[bk == b].mean()),
                        **{k: float(sel[k].mean(axis=0)[bk == b].mean()) for k in VARS}, "oracle": float(mx[bk == b].mean())}
                    for b in labels if (bk == b).any()}
lap("bootstrap")

# 전체 사용 가능 사용자로 학습한 최종 트리 (보고서에 싣는 선택 기준): 전체 특성, 가중치 없음 / 있음
def describe(name):
    cols_, wt = VARS[name]
    va, mdl = fit(cols_, wt, sdf.filter("usable"))
    tree = re.sub(r"feature (\d+)", lambda g: cols_[int(g.group(1))], mdl.toDebugString)
    tree = re.sub(r"Predict: (\d)\.0", lambda g: "-> " + M[int(g.group(1))], tree)
    return tree, dict(zip(cols_, [float(v) for v in mdl.featureImportances.toArray()]))
out["final_tree"], out["importances"] = describe("tree_all")
out["final_tree_w"], out["importances_w"] = describe("tree_all_w")
out["sec"] = lap.sec
json.dump(out, open(RES + "/tree.json", "w"), ensure_ascii=False, indent=1)
names = list(VARS)
np.savetxt(RES + "/tree_oof_ndcg.csv", np.column_stack([uid, base] + [sel[k].mean(axis=0) for k in names] + [mx]),
           delimiter=",", header="user_id,single," + ",".join(names) + ",oracle", comments="", fmt=["%d"] + ["%.6f"] * (len(names) + 2))
spark.stop()

T = {"tree_n_train": "평가 수 트리", "tree_rating": "평가 기록 트리", "tree_all": "전체 특성 트리"}
KN = {"pop": "인기 기반", "cb": "콘텐츠 기반", "als": "협업 필터링"}
print("== 사용자 %d명: 세 기법 모두 0점 %d명, 동점 %d명, 라벨로 쓸 수 있는 사용자 %d명" % (n, out["n_all_zero"], out["n_tie_nonzero"], out["n_usable"]),
      out["label_counts"], "1·2위 차이 합", {k: round(v, 1) for k, v in out["label_gap_sum"].items()})
print("== %d묶음 교차검증 %d회 반복, 전체 사용자 평균 NDCG@10 (괄호는 95%% 신뢰구간)" % (NF, REPS))
print("   %-16s %.4f (%.4f~%.4f)  학습 묶음 %d개 가운데 %s" % ("단일 기법", out["single_cv"][0], out["single_cv"][1], out["single_cv"][2], REPS * NF,
      ", ".join("%s %d회" % (KN[m], v) for m, v in out["single_pick"].items() if v)))
for k in names:
    c = out["cv"][k]; lab = T[k.replace("_w", "")] + (" (가중)" if c["weighted"] else "")
    print("   %-16s %.4f (%.4f~%.4f)  단일 대비 %+.4f (%+.4f~%+.4f) %+.1f%%  고른 기법 pop %.0f%% cb %.0f%% als %.0f%%  라벨 적중 %.1f%%" % (
        lab, c["ndcg"][0], c["ndcg"][1], c["ndcg"][2], c["diff_vs_single"][0], c["diff_vs_single"][1], c["diff_vs_single"][2], 100 * c["rel_gain"],
        100 * c["pick_share"]["pop"], 100 * c["pick_share"]["cb"], 100 * c["pick_share"]["als"], 100 * c["label_acc"]))
print("   %-16s %.4f (%.4f~%.4f)   항상 단일 기법을 고를 때 라벨 적중 %.1f%%" % ("상한(사용자별 최고)", out["oracle"][0], out["oracle"][1], out["oracle"][2], 100 * out["majority_acc"]))
for key, tk, ik in [("가중치 없음", "final_tree", "importances"), ("가중치 있음", "final_tree_w", "importances_w")]:
    print("== 최종 트리 (전체 특성, %s, 깊이 %d) 특성 중요도: %s" % (key, DEPTH, ", ".join("%s %.2f" % (k, v) for k, v in sorted(out[ik].items(), key=lambda t: -t[1]) if v > 0)))
    print("\n".join("   " + l for l in out[tk].split("\n")[1:] if l.strip()))
