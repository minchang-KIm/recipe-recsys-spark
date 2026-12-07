# -*- coding: utf-8 -*-
# 7단계 보충 [시각화]: 해석 분석(35_explain.py)의 결과를 matplotlib·seaborn 그래프로 그린다. (Master에서 python3로 실행)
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
ex, xp, bc = J("experiment.json"), J("explain.json"), J("bucket_ci.json")
C = {"pop": "#4C72B0", "cb": "#DD8452", "als": "#55A868"}
NAME = {"pop": "인기 기반", "cb": "콘텐츠 기반", "als": "협업 필터링(ALS)"}
M = ["pop", "cb", "als"]
def save(fig, name):
    fig.tight_layout(); fig.savefig(P + "/" + name, dpi=170); plt.close(fig)
    print("saved", name)
def grouped(ax, groups, series, fmt="%.2f", fs=7.5, width=0.26):
    """groups: x축 이름, series: {기법: 값 목록}"""
    x = np.arange(len(groups))
    for k, m in enumerate(M):
        v = series[m]; xs = x + (k - 1) * width
        ax.bar(xs, v, width, color=C[m], label=NAME[m])
        for a, b in zip(xs, v):
            ax.text(a, b, fmt % b, ha="center", va="bottom", fontsize=fs)
    ax.set_xticks(x); ax.set_xticklabels(groups)

# 그림 I의 구역 설명이 구간별 신뢰구간(bucket_ci.json)과 맞는지 확인한다
for b_, want in [("1", "neg"), ("2", "neg"), ("3-4", "zero"), ("5-9", "zero"), ("10-19", "zero+"), ("20-49", "zero+"), ("50+", "zero+")]:
    d_, lo_, hi_ = bc[b_]["als_minus_pop"]
    ok = (hi_ < 0) if want == "neg" else (lo_ <= 0 <= hi_ and (want == "zero" or d_ > 0))
    if not ok:
        print("주의: 구간 %s의 ALS-인기 차이 %.4f [%.4f, %.4f]가 그림 I의 구역 설명과 다르다" % (b_, d_, lo_, hi_))
# ---------- 그림 I: 평가 수 구간별 정확도를 세 구역으로 읽기 + 구간별로 가장 좋았던 기법
BK = ["1", "2", "3-4", "5-9", "10-19", "20-49", "50+"]
bb = ex["by_bucket"]; E = xp["E"]
fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.9), gridspec_kw={"width_ratios": [1.25, 1]})
ax = axes[0]; x = np.arange(len(BK))
top = max(bb[b]["ndcg_" + m] for b in BK for m in M) * 1.28
for lo, hi, col, txt in [(-0.5, 1.5, "#4C72B0", "① 1~2건\n인기 기반이\n뚜렷하게 앞섬"), (1.5, 3.5, "#888888", "② 3~9건\n인기 기반과 협업 필터링을\n구분할 수 없음"),
                         (3.5, 6.5, "#55A868", "③ 10건 이상\n협업 필터링 평균이 조금 높음\n(차이는 구분되지 않음)")]:
    ax.axvspan(lo, hi, color=col, alpha=0.08, lw=0)
    ax.text((lo + hi) / 2, top * 0.985, txt, ha="center", va="top", fontsize=9, color="#222222", linespacing=1.35)
for m in M:
    ax.plot(x, [bb[b]["ndcg_" + m] for b in BK], marker="o", lw=2.2, color=C[m], label=NAME[m])
ax.set_ylim(0, top); ax.set_xlim(-0.5, 6.5); ax.set_xticks(x); ax.set_xticklabels([b + "건" for b in BK])
ax.set_xlabel("학습 구간의 평가 수"); ax.set_ylabel("NDCG@10 (사용자 평균)")
ax.set_title("평가 수 구간별 평균 정확도", fontsize=12, fontweight="bold"); ax.legend(loc="center left", fontsize=9, frameon=True)
ax = axes[1]; rows = E["by_bucket"]; bot = np.zeros(len(rows))
for m in M:
    v = np.array([100.0 * r["best_" + m] / max(1, r["labeled"]) for r in rows])
    ax.bar(x, v, 0.68, bottom=bot, color=C[m], label=NAME[m])
    for a, b0, b1 in zip(x, bot, v):
        if b1 >= 5:
            ax.text(a, b0 + b1 / 2, "%.0f%%" % b1, ha="center", va="center", fontsize=8.5, color="white", fontweight="bold")
    bot += v
ax.set_xticks(x); ax.set_xticklabels(["%s건\n(%d명)" % (r["group"], r["labeled"]) for r in rows], fontsize=8.5)
ax.set_ylim(0, 100); ax.set_ylabel("가장 좋았던 기법의 비율 (%)")
ax.set_title("적중이 있던 사용자 가운데 누가 가장 잘 맞혔나", fontsize=12, fontweight="bold")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3, fontsize=9, frameon=False)
save(fig, "fig_i_story.png")

# ---------- 그림 J: 정답은 어디에 있었나 (인기 순위 분포) + 각 기법이 정답을 몇 등에 두었나
A, B = xp["A"], xp["B"]; n = xp["n_pairs"]
fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.8), gridspec_kw={"width_ratios": [1.1, 1]})
ax = axes[0]; x = np.arange(7)
ts = [100.0 * v / n for v in A["test_pairs"]]; tr = [100.0 * v / A["n_pos_train"] for v in A["train_pos"]]
ax.bar(x - 0.2, tr, 0.4, color="#B8B8B8", label="학습 구간의 4점 이상 평가")
ax.bar(x + 0.2, ts, 0.4, color="#C44E52", label="정답 (평가 구간의 4점 이상 평가)")
for a, b in zip(x - 0.2, tr):
    ax.text(a, b, "%.1f" % b, ha="center", va="bottom", fontsize=8)
for a, b in zip(x + 0.2, ts):
    ax.text(a, b, "%.1f" % b, ha="center", va="bottom", fontsize=8, fontweight="bold")
ax.set_xticks(x); ax.set_xticklabels([b.replace("위 이하", "위\n이하").replace("학습 구간에 없음", "학습 구간에\n없던 레시피") + "\n(%s개)" % format(k, ",")
                                      for b, k in zip(A["bins"], A["items"])], fontsize=8)
ax.set_ylabel("비율 (%)"); ax.set_xlabel("레시피의 인기 순위 (학습 구간에서 4점 이상 받은 횟수 순)")
ax.set_title("정답은 인기 순위의 어디에 있었나", fontsize=12, fontweight="bold"); ax.legend(fontsize=9)
ax = axes[1]
for m in M:
    ax.plot(B["N"], [100 * v for v in B["recall_at"][m]], marker="o", lw=2.2, color=C[m], label=NAME[m])
ax.set_xscale("log"); ax.set_xlabel("추천 개수 N (로그 눈금)"); ax.set_ylabel("상위 N개 안에 든 정답의 비율 (%)")
ax.axvline(10, color="#444444", ls="--", lw=1); ax.text(11, ax.get_ylim()[1] * 0.93, "실험의 기준\nN = 10", fontsize=9, va="top")
ax.set_title("추천 개수를 늘리면 정답이 얼마나 들어오나", fontsize=12, fontweight="bold"); ax.legend(fontsize=9, loc="lower right")
save(fig, "fig_j_answers.png")

# ---------- 그림 K: 정답은 내 취향과 얼마나 닮았나
Cx = xp["C"]
fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.6))
ax = axes[0]; rows = Cx["by_n_clusters"]; x = np.arange(len(rows))
s1 = [100 * r["same"] for r in rows]; s0 = [100 * r["chance"] for r in rows]
ax.bar(x - 0.2, s1, 0.4, color="#DD8452", label="정답이 전에 좋아한 범주 안에 있던 비율")
ax.bar(x + 0.2, s0, 0.4, color="#B8B8B8", label="레시피를 무작위로 골랐을 때의 기대 비율")
for a, b in zip(x - 0.2, s1):
    ax.text(a, b, "%.1f" % b, ha="center", va="bottom", fontsize=8.5, fontweight="bold")
for a, b in zip(x + 0.2, s0):
    ax.text(a, b, "%.1f" % b, ha="center", va="bottom", fontsize=8.5)
ax.set_xticks(x); ax.set_xticklabels(["%s\n(정답 %s쌍)" % (r["group"], format(r["pairs"], ",")) for r in rows], fontsize=9)
ax.set_xlabel("학습 구간에서 4점 이상 준 레시피의 범주 수 (전체 40개 범주)"); ax.set_ylabel("비율 (%)")
ax.set_title("다음에 좋아한 레시피는 전에 좋아한 범주였나", fontsize=12, fontweight="bold"); ax.legend(fontsize=9, loc="upper left")
ax = axes[1]; edges = np.linspace(0, 1, 21); mid = (edges[:-1] + edges[1:]) / 2
h1 = np.array(Cx["cos_hist"], dtype=float); h2 = np.array(Cx["cos_top1_hist"], dtype=float)
ax.bar(mid - 0.011, 100 * h1 / h1.sum(), 0.022, color="#C44E52", label="정답 (평균 %.3f)" % Cx["cos_true_mean"])
ax.bar(mid + 0.011, 100 * h2 / h2.sum(), 0.022, color="#DD8452", label="콘텐츠 기반의 1위 추천 (평균 %.3f)" % Cx["cos_top1_mean"])
ax.set_xlabel("사용자 프로필과의 코사인 유사도"); ax.set_ylabel("비율 (%)")
ax.set_title("정답과 추천이 내 프로필과 닮은 정도", fontsize=12, fontweight="bold"); ax.legend(fontsize=9)
save(fig, "fig_k_taste.png")

# ---------- 그림 L: 어떤 사용자에게 어느 기법이 맞았나
fig, axes = plt.subplots(2, 2, figsize=(13.2, 8.6))
rows = E["by_gap"]; ax = axes[0][0]
grouped(ax, ["%s\n(%s명)" % (r["group"], format(r["users"], ",")) for r in rows], {m: [r["ndcg_" + m] for r in rows] for m in M}, fmt="%.4f", fs=7)
ax.tick_params(axis="x", labelsize=8); ax.set_xlabel("마지막 학습 평가에서 다음 평가까지 (평가 구간 정보를 쓰는 사후 분석)"); ax.set_ylabel("NDCG@10 (사용자 평균)")
ax.set_title("다음 평가까지의 간격별 정확도", fontsize=12, fontweight="bold"); ax.legend(fontsize=9, loc="upper right")
for ax, key, title, xl in [(axes[0][1], "by_gap", "다음 평가까지의 간격별 적중률", "마지막 학습 평가에서 다음 평가까지 (사후 분석)"),
                           (axes[1][0], "by_span", "활동 기간별 적중률", "학습 구간의 첫 평가와 마지막 평가 사이"),
                           (axes[1][1], "by_pop", "평가한 레시피의 인기도별 적중률", "학습 구간에 평가한 레시피의 평균 인기도")]:
    rows = E[key]
    grouped(ax, ["%s\n(%s명)" % (r["group"], format(r["users"], ",")) for r in rows], {m: [100 * r["hit_" + m] for r in rows] for m in M})
    ax.tick_params(axis="x", labelsize=8); ax.set_xlabel(xl); ax.set_ylabel("적중 사용자 비율 (%)")
    ax.set_title(title, fontsize=12, fontweight="bold")
save(fig, "fig_l_users.png")

# ---------- 그림 M: 세 기법은 무엇을 추천했고, 누구를 맞혔나
D = xp["D"]
fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.4), gridspec_kw={"width_ratios": [1.25, 1]})
ax = axes[0]; cols = ["#1F3B73", "#3F64A6", "#7C9BCB", "#B9C9E3", "#E6C9A8", "#DD8452", "#8C4A1F"]
left = np.zeros(3)
for i, b in enumerate(D["bins"]):
    v = np.array([100.0 * D["rec_by_bin"][m][i] / max(1, D["rec_slots"][m]) for m in M])
    ax.barh(np.arange(3), v, 0.6, left=left, color=cols[i], label=b)
    for y, l0, w in zip(range(3), left, v):
        if w >= 6:
            ax.text(l0 + w / 2, y, "%.0f%%" % w, ha="center", va="center", fontsize=8.5, color="white" if i in (0, 1, 5, 6) else "#222222")
    left += v
ax.set_yticks(range(3)); ax.set_yticklabels([NAME[m] + "\n(%s종)" % format(ex["distinct_recipes"][m], ",") for m in M]); ax.invert_yaxis()
ax.set_xlim(0, 100); ax.set_xlabel("추천한 레시피의 인기 순위 분포 (%)")
ax.set_title("세 기법은 어떤 레시피를 추천했나", fontsize=12, fontweight="bold")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=4, fontsize=8, frameon=False)
ax = axes[1]
R = E["hit_regions"]; g = lambda k: R.get(k, 0)
lab = ["인기 기반만", "인기 기반과\n협업 필터링", "협업 필터링만", "콘텐츠 기반만", "콘텐츠 기반과\n다른 기법 함께"]
val = [g("100"), g("101"), g("001"), g("010"), g("110") + g("011") + g("111")]; cc = [C["pop"], "#51919A", C["als"], C["cb"], "#B8B8B8"]
ax.bar(range(5), val, 0.62, color=cc)
for a, b in zip(range(5), val):
    ax.text(a, b, format(b, ","), ha="center", va="bottom", fontsize=9, fontweight="bold")
ax.set_xticks(range(5)); ax.set_xticklabels(lab, fontsize=8.5); ax.set_ylabel("적중 사용자 수 (명)")
ax.set_title("추천 10개 중 정답이 있던 사용자는 누구에게 맞았나", fontsize=12, fontweight="bold")
save(fig, "fig_m_overlap.png")
print("== 해석 그림 5개 생성 (글꼴 %s)" % FONT)
