# -*- coding: utf-8 -*-
# 48_rating_repeat.py 결과 그래프: 별점의 높낮이에 따른 세 기법의 정확도
#   입력: results/rating_repeat.json   출력: results/figures/fig_o_rating.png
import os, glob, json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

R = os.environ.get("RECSYS_HOME", "/home/ubuntu/project") + "/results"
for f in glob.glob("/usr/share/fonts/truetype/nanum/*.ttf"):
    fm.fontManager.addfont(f)
names = {f.name for f in fm.fontManager.ttflist}
FONT = next((n for n in ["NanumGothic", "Noto Sans CJK KR", "Noto Sans CJK JP"] if n in names), "DejaVu Sans")
plt.rcParams.update({"font.family": FONT, "axes.unicode_minus": False, "font.size": 11})
COL = {"pop": "#d9761a", "cb": "#1f8456", "als": "#2a5bb0"}
NM = {"pop": "인기 기반", "cb": "콘텐츠 기반", "als": "협업 필터링"}
r = json.load(open(R + "/rating_repeat.json", encoding="utf-8"))

fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.6), gridspec_kw={"width_ratios": [1, 1.25]})
# 왼쪽: 평가가 1건인 사용자, 그 1건이 4점 이상인가
o = r["one_rating"]
groups = [("good", "4점 이상 1건\n(%s명)" % format(o["good"]["users"], ",")), ("low", "4점 미만 1건\n(%s명)" % format(o["low"]["users"], ","))]
w = 0.26
for k, m in enumerate(["pop", "cb", "als"]):
    xs = [i + (k - 1) * w for i in range(2)]
    ys = [o[g][m] for g, _ in groups]
    ax[0].bar(xs, ys, w, color=COL[m], label=NM[m])
    for x, y in zip(xs, ys):
        ax[0].text(x, y + 0.04, "%.2f" % y, ha="center", va="bottom", fontsize=10)
ax[0].set_xticks(range(2)); ax[0].set_xticklabels([g[1] for g in groups])
ax[0].set_ylabel("정답을 맞힌 사람의 비율 (%)")
ax[0].set_title("평가가 1건인 사용자: 그 1건의 별점에 따른 적중")
ax[0].legend(frameon=False, fontsize=10)
ax[0].set_ylim(0, max(o["good"]["pop"], o["low"]["pop"]) * 1.25)

# 오른쪽: 평가 수가 같을 때 4점 미만이 섞인 사용자 - 모두 4점 이상인 사용자
mix = r["mixed_vs_good"]
ns = sorted({x["n_train"] for x in mix})
for k, m in enumerate(["pop", "cb", "als"]):
    rows = [x for x in mix if x["method"] == m]
    xs = [ns.index(x["n_train"]) + (k - 1) * 0.22 for x in rows]
    ys = [x["diff"] for x in rows]
    lo = [x["diff"] - x["ci"][0] for x in rows]; hi = [x["ci"][1] - x["diff"] for x in rows]
    ax[1].errorbar(xs, ys, yerr=[lo, hi], fmt="o", color=COL[m], capsize=4, label=NM[m])
ax[1].axhline(0, color="#333", lw=1)
ax[1].set_xticks(range(len(ns)))
ax[1].set_xticklabels(["평가 %d건\n(%s명 / %s명)" % (n, format(next(x["mixed"] for x in mix if x["n_train"] == n), ","),
                       format(next(x["all_good"] for x in mix if x["n_train"] == n), ",")) for n in ns])
ax[1].set_ylabel("NDCG@10 차이 (4점 미만 섞임 − 모두 4점 이상)")
ax[1].set_title("평가 수가 같을 때 4점 미만이 섞인 영향 (95% 신뢰구간)")
ax[1].legend(frameon=False, fontsize=10, loc="upper left")
for a in ax:
    a.spines[["top", "right"]].set_visible(False)
plt.tight_layout()
os.makedirs(R + "/figures", exist_ok=True)
plt.savefig(R + "/figures/fig_o_rating.png", dpi=150)
print("saved fig_o_rating.png", FONT)
