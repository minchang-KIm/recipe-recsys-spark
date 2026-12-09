# -*- coding: utf-8 -*-
# 5단계 보충 [분석]: 별점을 높게·낮게 준 기록과 같은 요리를 다시 먹은 기록이 추천에 주는 영향, 데이터셋의 특징
#   결과 파일을 pandas로 후처리한다 (python3, Spark 불필요).
#   입력: results/user_table.csv  (35_explain.py: 사용자별 세 기법의 Recall·NDCG@10, 학습 구간 평가 수, 4점 이상 수)
#         results/eda.json        (10_ingest_eda.py: 별점 분포, (사용자, 레시피) 중복 수)
#         results/review_text.json(15_review_text.py: 별점별 리뷰 어조)
#         docs/data/recipes.json  (50_export_demo.py: 학습 구간 평가 5건 이상인 레시피, 4점 이상 받은 수)
#   출력: results/rating_repeat.json
import os, re, json
import numpy as np
import pandas as pd

R = os.environ.get("RECSYS_HOME", "/home/ubuntu/project") + "/results"
DEMO = os.environ.get("DEMO_DATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "data"))
M = ["pop", "cb", "als"]
t = pd.read_csv(R + "/user_table.csv")
eda = json.load(open(R + "/eda.json", encoding="utf-8"))
rv = json.load(open(R + "/review_text.json", encoding="utf-8"))
for m in M:
    t["hit_" + m] = (t["recall_" + m] > 0).astype(float)          # 추천 10개 안에 정답이 1건 이상
out = {"users": int(len(t))}

# 1) 별점의 높낮이와 반복 기록
rd = {int(k): int(v) for k, v in eda["rating_dist"].items()}
N = sum(rd.values())
out["ratings"] = {"n": N, "good_4_5": (rd[4] + rd[5]) / N, "low_1_3": (rd[1] + rd[2] + rd[3]) / N, "zero": rd[0] / N,
                  "dup_user_recipe": int(eda["dup_user_recipe"])}
g = rv["groups"]
out["tone"] = {k: {"n": int(g[k]["n"]), "pos_share": float(g[k]["pos_share"])} for k in ["3점", "0점", "4점"]}

# 2) 평가 수 구간별로 100명 중 정답을 맞힌 사람
t["b"] = pd.cut(t["n_train"], [0, 1, 2, 4, 9, 19, 49, 10 ** 9], labels=["1", "2", "3-4", "5-9", "10-19", "20-49", "50+"])
out["hit_by_bucket"] = [dict(bucket=str(b), users=int(len(s)), **{m: float(100 * s["hit_" + m].mean()) for m in M})
                        for b, s in t.groupby("b", observed=True)]
out["hit_all"] = {m: float(100 * t["hit_" + m].mean()) for m in M}
# 무작위 기준선: 이미 평가한 레시피를 뺀 후보에서 아무거나 10개를 골랐을 때 정답이 1건 이상 들어 있을 확률 (사용자 평균)
NR = int(eda["n_recipes"])
def p_rand(n_seen, r, k=10):
    n = NR - n_seen
    miss = 1.0
    for i in range(k):
        miss *= (n - r - i) / (n - i)
    return 1.0 - miss
out["random_hit_per100"] = float(100 * np.mean([p_rand(a, b) for a, b in zip(t["n_train"], t["nrel"])]))

# 3) 좋은 별점(4점 이상)이 하나도 없는 사용자
low = t[t["n_pos"] == 0]
out["only_low"] = dict(users=int(len(low)), **{m: {"ndcg": float(low["ndcg_" + m].mean()), "hit": float(100 * low["hit_" + m].mean())} for m in M})
one = t[t["n_train"] == 1]
out["one_rating"] = {k: dict(users=int(len(s)), **{m: float(100 * s["hit_" + m].mean()) for m in M})
                     for k, s in [("good", one[one["n_pos"] == 1]), ("low", one[one["n_pos"] == 0])]}

# 4) 평가 수가 같을 때, 낮은 별점이 섞인 사용자와 모두 4점 이상인 사용자 (부트스트랩 95% 신뢰구간)
rng = np.random.default_rng(7)
mix = []
for n in [2, 3, 4]:
    a = t[(t["n_train"] == n) & (t["n_pos"] == n)]
    b = t[(t["n_train"] == n) & (t["n_pos"] > 0) & (t["n_pos"] < n)]
    for m in M:
        A, B = a["ndcg_" + m].to_numpy(), b["ndcg_" + m].to_numpy()
        d = np.array([rng.choice(B, len(B)).mean() - rng.choice(A, len(A)).mean() for _ in range(2000)])
        mix.append({"n_train": n, "method": m, "all_good": int(len(A)), "mixed": int(len(B)),
                    "ndcg_all_good": float(A.mean()), "ndcg_mixed": float(B.mean()), "diff": float(B.mean() - A.mean()),
                    "ci": [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]})
out["mixed_vs_good"] = mix

# 5) 데이터셋: 추천 후보 레시피의 인기 상위와 한식 레시피
rc = json.load(open(os.path.join(DEMO, "recipes.json"), encoding="utf-8"))
pos = np.array(rc["pos"])
order = np.argsort(-pos, kind="stable")
out["candidates"] = int(len(pos))
out["top10"] = [{"name": rc["name"][j], "pos": int(pos[j])} for j in order[:10]]
KR = re.compile(r"korean|kimchi|kimchee|bulgogi|bulgoki|bibimbap|gochujang|japchae", re.I)
kr = [j for j in range(len(pos)) if KR.search(rc["name"][j])]
rank = {int(j): i + 1 for i, j in enumerate(order)}
out["korean"] = {"pattern": KR.pattern, "recipes": len(kr), "share": len(kr) / len(pos),
                 "top": [{"name": rc["name"][j], "pos": int(pos[j]), "rank": rank[j]} for j in sorted(kr, key=lambda j: -pos[j])[:5]]}

json.dump(out, open(R + "/rating_repeat.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
r = out["ratings"]
print("== 별점: 4~5점 %.1f%%, 1~3점 %.1f%%, 0점 %.1f%%, 같은 사람이 같은 레시피를 다시 평가한 기록 %d건" % (
    100 * r["good_4_5"], 100 * r["low_1_3"], 100 * r["zero"], r["dup_user_recipe"]))
print("== 리뷰 어조: 3점 리뷰의 긍정 %.1f%%, 0점 리뷰의 긍정 %.1f%%" % (100 * out["tone"]["3점"]["pos_share"], 100 * out["tone"]["0점"]["pos_share"]))
print("== 100명 중 정답을 맞힌 사람 (평가 수 구간별)")
for x in out["hit_by_bucket"]:
    print("   %-6s %6d명   인기 %5.2f   콘텐츠 %5.2f   협업 %5.2f" % (x["bucket"], x["users"], x["pop"], x["cb"], x["als"]))
print("== 무작위로 10개를 고를 때 100명 중 맞힐 사람 %.3f명 (인기 기반 %.2f명의 %.0f분의 1)" % (
    out["random_hit_per100"], out["hit_all"]["pop"], out["hit_all"]["pop"] / out["random_hit_per100"]))
o = out["only_low"]
print("== 4점 이상이 없는 사용자 %d명: 100명 중 맞힌 사람 인기 %.2f, 콘텐츠 %.2f, 협업 %.2f" % (o["users"], o["pop"]["hit"], o["cb"]["hit"], o["als"]["hit"]))
for x in out["mixed_vs_good"]:
    print("   평가 %d건 %-3s 모두 4점 이상 %5d명 %.4f | 낮은 별점 섞임 %5d명 %.4f | 차이 %+.4f (%+.4f ~ %+.4f)" % (
        x["n_train"], x["method"], x["all_good"], x["ndcg_all_good"], x["mixed"], x["ndcg_mixed"], x["diff"], x["ci"][0], x["ci"][1]))
k = out["korean"]
print("== 추천 후보 %d개 중 이름에 한식 단어가 있는 레시피 %d개 (%.2f%%), 가장 인기: %s" % (out["candidates"], k["recipes"], 100 * k["share"], k["top"][0]))
print("== 인기 상위 5개:", ", ".join("%s(%d)" % (x["name"], x["pos"]) for x in out["top10"][:5]))
print("saved rating_repeat.json")
