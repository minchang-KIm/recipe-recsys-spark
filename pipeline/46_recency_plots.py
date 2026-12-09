# -*- coding: utf-8 -*-
# 7단계 보충 [시각화]: 다음 평가까지의 간격(36_tree_recency.py의 gap_days, 마지막 학습 평가일부터 평가 구간 첫 평가일까지의 날 수)을
# 넣은 선택 기준의 결과 그래프. (Master에서 python3로 실행)
import json, glob, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import seaborn as sns

P = os.environ.get("RECSYS_HOME", "/home/ubuntu/project") + "/results"
for f in glob.glob("/usr/share/fonts/truetype/nanum/*.ttf"):
    fm.fontManager.addfont(f)
names = {f.name for f in fm.fontManager.ttflist}
FONT = "NanumGothic" if "NanumGothic" in names else "Noto Sans CJK KR"
sns.set_theme(style="whitegrid", font=FONT)
plt.rcParams["axes.unicode_minus"] = False
J = lambda n: json.load(open(P + "/" + n, encoding="utf-8"))
rc, tr = J("tree_recency.json"), J("tree.json")
C = {"pop": "#4C72B0", "cb": "#DD8452", "als": "#55A868"}
NAME = {"pop": "인기 기반", "cb": "콘텐츠 기반", "als": "협업 필터링(ALS)"}
M = ["pop", "cb", "als"]

fig, ax = plt.subplots(1, 2, figsize=(13.2, 4.9), gridspec_kw={"width_ratios": [1.15, 1]})
# 왼쪽: 평가 수 x 다음 평가까지의 간격별 NDCG@10
a = ax[0]; rows = rc["cross"]; x = np.arange(len(rows)); w = 0.26
for k, m in enumerate(M):
    v = [r["ndcg_" + m] for r in rows]; xs = x + (k - 1) * w
    a.bar(xs, v, w, color=C[m], label=NAME[m])
    for p_, q_ in zip(xs, v):
        a.text(p_, q_, ("%.4f" % q_)[1:], ha="center", va="bottom", fontsize=7)
a.set_xticks(x); a.set_xticklabels(["%s\n%s\n(%s명)" % (r["bucket"], r["gap"], format(r["users"], ",")) for r in rows], fontsize=8.5)
for i in range(0, len(rows), 2):
    a.axvspan(i - 0.5, i + 0.5, color="#DD8452", alpha=0.07, lw=0)
a.set_ylabel("NDCG@10"); a.set_title("평가 수와 다음 평가까지의 간격별 정확도 (옅은 주황 = 같은 날 이어서 평가)", fontsize=11)
a.set_ylim(0, max(r["ndcg_" + m] for r in rows for m in M) * 1.12)
a.legend(fontsize=8.5, loc="upper center", bbox_to_anchor=(0.5, 1.0)); a.grid(axis="x", visible=False)
# 오른쪽: 단일 기법 대비 변화율과 95% 신뢰구간 (기존 트리 6종, 간격을 넣은 트리 6종)
b = ax[1]
base_old = tr["single_cv"][0]; base_new = rc["single_cv"][0]
items = []
LO = {"tree_n_train": "평가 수", "tree_rating": "평가 기록 5개", "tree_all": "전체 11개"}
LN = {"tree_gap": "간격", "tree_n_gap": "평가 수 + 간격", "tree_all_gap": "11개 + 간격"}
for k, lab in LO.items():
    for sfx, tag in [("", ""), ("_w", " (가중)")]:
        d = tr["cv"][k + sfx]["diff_vs_single"]; items.append((lab + tag, [100 * v / base_old for v in d], "#8C8C8C"))
for k, lab in LN.items():
    for sfx, tag in [("", ""), ("_w", " (가중)")]:
        d = rc["cv"][k + sfx]["diff_vs_single"]; items.append((lab + tag, [100 * v / base_new for v in d], "#C44E52"))
y = np.arange(len(items))[::-1]
for yi, (lab, d, col) in zip(y, items):
    b.barh(yi, d[0], color=col, height=0.62, alpha=0.9)
    b.plot([d[1], d[2]], [yi, yi], color="#222222", lw=1.3)
    b.text(max(d[2], 0) + 0.6, yi, "%+.1f%%" % d[0], va="center", fontsize=8)
b.axvline(0, color="#222222", lw=1)
b.set_yticks(y); b.set_yticklabels([i[0] for i in items], fontsize=8.5)
b.set_xlabel("인기 기반 하나만 쓸 때 대비 NDCG@10 변화 (%), 선은 95% 신뢰구간", fontsize=9.5)
b.set_title("선택 기준의 효과: 기존 특성(회색)과 간격 추가(빨강)", fontsize=11); b.grid(axis="y", visible=False)
lo = min(i[1][1] for i in items); hi = max(i[1][2] for i in items); b.set_xlim(lo - 2, hi + 6)
fig.tight_layout(); fig.savefig(P + "/fig_n_recency.png", dpi=170); plt.close(fig)
print("saved fig_n_recency.png")
for lab, d, _ in items:
    print("   %-22s %+6.1f%% (%+6.1f%% ~ %+6.1f%%)" % (lab, d[0], d[1], d[2]))
