# -*- coding: utf-8 -*-
# 7단계 [시각화]: 각 단계가 저장한 결과(JSON, CSV)를 matplotlib·seaborn 그래프로 그린다. (Master에서 python3로 실행)
import json, glob, os
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.patches import FancyBboxPatch
import seaborn as sns

P = os.environ.get("RECSYS_HOME", "/home/ubuntu/project") + "/results"
for f in glob.glob("/usr/share/fonts/truetype/nanum/*.ttf"):
    fm.fontManager.addfont(f)
names = {f.name for f in fm.fontManager.ttflist}
FONT = "NanumGothic" if "NanumGothic" in names else "Noto Sans CJK KR"
sns.set_theme(style="whitegrid", font=FONT)
plt.rcParams["axes.unicode_minus"] = False
J = lambda n: json.load(open(P + "/" + n, encoding="utf-8"))
eda, rv, rt, va, ex, tr = J("eda.json"), J("review_text.json"), J("recipe_text.json"), J("validation.json"), J("experiment.json"), J("tree.json")
C = {"pop": "#4C72B0", "cb": "#DD8452", "als": "#55A868"}
NAME = {"pop": "인기 기반", "cb": "콘텐츠 기반", "als": "협업 필터링(ALS)"}
M = ["pop", "cb", "als"]
def save(fig, name):
    fig.tight_layout(); fig.savefig(P + "/" + name, dpi=170); plt.close(fig)
def bar_labels(ax, xs, ys, fmt="%.1f", dy=0.0, fs=8):
    for a, b in zip(xs, ys):
        ax.text(a, b + dy, fmt % b, ha="center", va="bottom", fontsize=fs)

# ---------- 그림 0: 전체 처리 흐름 (실행 순서)
STEPS = [
 ("수집·저장", "10_ingest_eda.py", "원본 CSV → HDFS → Parquet\n형 변환, 결측·중복 점검\n기초 통계", "#DCE6F4"),
 ("질의", "12_sql_queries.py", "Spark SQL 집계 6종\n(연도·별점·태그 등)", "#DCE6F4"),
 ("전처리: 리뷰 본문", "15_review_text.py", "토큰화 · IDF\n로지스틱 회귀로\n0점 리뷰의 어조 확인", "#FBE6D4"),
 ("전처리: 레시피 텍스트", "18_recipe_text.py", "토큰화 · 불용어 제거\n단어 사전 · IDF\nKMeans 군집", "#FBE6D4"),
 ("모델 선택", "19_validation.py", "시간순 분할 fit/val/test\nALS 설정, 텍스트 필드를\n검증용(val)으로 선택", "#DDEFE1"),
 ("모델링 · 평가", "20_experiment.py", "인기 · 콘텐츠 · ALS 추천\nRecall@10, NDCG@10\n사용자 특성 11개", "#DDEFE1"),
 ("선택 기준 분석", "30_tree.py", "Decision Tree가\n사용자별 기법 선택\n5묶음 교차검증", "#EADFF2"),
 ("성능 평가", "25_perf.py", "실행기 1~3개 실행 시간\n조인 대 pandas UDF", "#EADFF2"),
 ("시각화", "40_plots.py", "matplotlib · seaborn\n그래프 9종", "#F6F0CF"),
]
fig, ax = plt.subplots(figsize=(12.4, 5.0)); ax.set_xlim(0, 12.4); ax.set_ylim(0, 5.0); ax.axis("off")
W, H, GAP = 2.12, 1.62, 0.36
def draw(i, x, y):
    title, script, body, fc = STEPS[i]
    ax.add_patch(FancyBboxPatch((x, y), W, H, boxstyle="round,pad=0.02,rounding_size=0.07", fc=fc, ec="#666666", lw=1.0))
    ax.text(x + 0.12, y + H - 0.20, "%d. %s" % (i + 1, title), ha="left", va="center", fontsize=9.5, fontweight="bold")
    ax.text(x + 0.12, y + H - 0.48, script, ha="left", va="center", fontsize=8, color="#555555", family="DejaVu Sans Mono")
    ax.text(x + W / 2, y + (H - 0.62) / 2, body, ha="center", va="center", fontsize=8.6, linespacing=1.4)
def arr(x1, y1, x2, y2):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color="#444444", lw=1.3))
x0 = 0.1; y1, y2 = 3.05, 0.85
pos = []
for i in range(5):
    pos.append((x0 + i * (W + GAP), y1)); draw(i, *pos[-1])
xr = x0 + 0.5 * (W + GAP)
for i in range(5, 9):
    pos.append((xr + (i - 5) * (W + GAP), y2)); draw(i, *pos[-1])
for i in list(range(4)) + list(range(5, 8)):
    arr(pos[i][0] + W, pos[i][1] + H / 2, pos[i + 1][0], pos[i + 1][1] + H / 2)
# 5번 -> 6번: 아래로 내려와 왼쪽으로
xa = pos[4][0] + W / 2; ym = (y1 + y2 + H) / 2; xb = pos[5][0] + W / 2
ax.plot([xa, xa, xb], [y1, ym, ym], color="#444444", lw=1.3); arr(xb, ym, xb, y2 + H)
ax.text(6.2, 0.32, "실행 환경: Docker 컨테이너 4대(Master 1 + Slave 3)에 구축한 Hadoop 3.5.0 클러스터의 YARN 위에서 PySpark 4.1.1로 실행.  데이터는 HDFS의 raw → parquet → features → results 순서로 쌓인다.",
        ha="center", va="center", fontsize=8.5, color="#444444")
fig.savefig(P + "/fig_0_pipeline.png", dpi=170, bbox_inches="tight"); plt.close(fig)

# ---------- 그림 A: 데이터 분포
fig, ax = plt.subplots(1, 3, figsize=(13, 3.7))
keys = sorted(eda["users_by_count"]); lab = [k[2:] for k in keys]
u = np.array([eda["users_by_count"][k][0] for k in keys]) / eda["n_users"] * 100
i = np.array([eda["users_by_count"][k][1] for k in keys]) / eda["n_interactions"] * 100
xx = np.arange(len(lab))
ax[0].bar(xx - 0.2, u, 0.4, label="사용자 비율", color="#4C72B0"); ax[0].bar(xx + 0.2, i, 0.4, label="평가 건수 비율", color="#C44E52")
bar_labels(ax[0], xx - 0.2, u, dy=0.5, fs=7); bar_labels(ax[0], xx + 0.2, i, dy=0.5, fs=7)
ax[0].set_xticks(xx); ax[0].set_xticklabels(lab); ax[0].set_xlabel("사용자가 남긴 평가 수"); ax[0].set_ylabel("비율 (%)"); ax[0].legend(fontsize=8); ax[0].set_title("사용자별 평가 수 분포")
rk = sorted(eda["rating_dist"], key=int); rvv = np.array([eda["rating_dist"][k] for k in rk]) / eda["n_interactions"] * 100
ax[1].bar([k + "점" for k in rk], rvv, color="#8172B3"); bar_labels(ax[1], range(len(rk)), rvv, dy=0.5)
ax[1].set_ylabel("비율 (%)"); ax[1].set_title("별점 분포 (0점 = 별점 없이 리뷰만 남김)")
yr = sorted(eda["by_year"], key=int)
ax[2].plot([int(y) for y in yr], [eda["by_year"][y] / 1000 for y in yr], marker="o", ms=4, color="#55A868")
ax[2].set_xlabel("연도"); ax[2].set_ylabel("평가 수 (천 건)"); ax[2].set_title("연도별 평가 수"); ax[2].set_xticks([int(y) for y in yr][::3])
save(fig, "fig_a_data.png")

# ---------- 그림 B: 리뷰 본문 분류
fig, ax = plt.subplots(1, 2, figsize=(12, 3.9), gridspec_kw={"width_ratios": [1, 1.25]})
order = ["1-2점(검증용)", "3점", "0점", "4점", "5점(검증용)"]; lab = ["1~2점", "3점", "0점\n(별점 없음)", "4점", "5점"]
ps = [100 * rv["groups"][g]["pos_share"] for g in order]
ax[0].bar(lab, ps, color=["#C44E52", "#CCB974", "#8C8C8C", "#64B5CD", "#4C72B0"]); bar_labels(ax[0], range(len(ps)), ps, dy=0.8, fs=9)
ax[0].set_ylim(0, 108); ax[0].set_ylabel("긍정으로 분류된 리뷰 비율 (%)"); ax[0].set_title("별점별 리뷰 본문의 어조 (AUC %.3f)" % rv["auc"])
tn = rv["top_negative"][:10][::-1]; tp = rv["top_positive"][:10]
terms = [t for t, _ in tn] + [t for t, _ in tp][::-1]; vals = [v for _, v in tn] + [v for _, v in tp][::-1]
ax[1].barh(terms, vals, color=["#C44E52" if v < 0 else "#4C72B0" for v in vals]); ax[1].tick_params(axis="y", labelsize=8)
ax[1].set_xlabel("로지스틱 회귀 계수 (음수: 부정, 양수: 긍정)"); ax[1].set_title("분류에 가장 크게 작용한 표현")
save(fig, "fig_b_review.png")

# ---------- 그림 C: 레시피 군집
cl = sorted(rt["clusters"], key=lambda c: c["size"])
def uniq(ts, n=5):
    o = []
    for t in ts:
        t = t[2:]
        if t not in o: o.append(t)
    return ", ".join(o[:n])
fig, ax = plt.subplots(figsize=(11, 0.3 * len(cl) + 1.2))
ax.barh(["#%d  %s" % (c["cluster"], uniq(c["top_terms"])) for c in cl], [c["size"] / 1000 for c in cl], color="#64B5CD")
ax.tick_params(axis="y", labelsize=8); ax.set_xlabel("레시피 수 (천 건)")
ax.set_title("KMeans 군집 %d개의 크기와 대표 단어 (실루엣 %.3f)" % (rt["k"], rt["silhouette"]))
save(fig, "fig_c_clusters.png")

# ---------- 그림 D: 모델 선택 (검증용 분할)
fig, ax = plt.subplots(1, 2, figsize=(12, 3.8), gridspec_kw={"width_ratios": [1, 1.5]})
g = pd.DataFrame(va["als"]).pivot(index="rank", columns="alpha", values="ndcg")
sns.heatmap(g, annot=True, fmt=".4f", cmap="Greens", cbar=False, ax=ax[0], annot_kws={"fontsize": 9})
ax[0].set_xlabel("alpha (신뢰도 계수)"); ax[0].set_ylabel("rank (차원)"); ax[0].set_title("ALS 설정별 검증 NDCG@10")
FN = {"it": "재료+태그", "w": "텍스트", "itw": "재료+태그\n+텍스트"}
cb = va["cb"]; lab = ["%s\nmaxDF %.0f%%%s" % (FN[r["fields"]], 100 * r["max_df"], "\n프로필 상위 25" if r["topt"] else "") for r in cb]
best = max(range(len(cb)), key=lambda k: cb[k]["ndcg"])
ax[1].bar(range(len(cb)), [r["ndcg"] for r in cb], color=["#DD8452" if k == best else "#E9C6A8" for k in range(len(cb))])
ax[1].axhline(va["pop"]["ndcg"], color="#4C72B0", ls="--", lw=1.2, label="인기 기반 %.4f" % va["pop"]["ndcg"])
bar_labels(ax[1], range(len(cb)), [r["ndcg"] for r in cb], fmt="%.4f", fs=8)
ax[1].set_xticks(range(len(cb))); ax[1].set_xticklabels(lab, fontsize=8); ax[1].legend(fontsize=8)
ax[1].set_ylabel("검증 NDCG@10"); ax[1].set_title("콘텐츠 기반: 텍스트 필드와 흔한 단어 제외 기준(maxDF)")
save(fig, "fig_d_validation.png")

# ---------- 그림 E: 평가 수 구간별 정확도 (+ 협업 필터링과 인기 기반의 차이, 사용자 단위 부트스트랩 95% 신뢰구간)
ut = pd.read_csv(P + "/user_table.csv")
bins = [0, 1, 2, 4, 9, 19, 49, 10**9]; labels = ["1", "2", "3-4", "5-9", "10-19", "20-49", "50+"]
ut["bucket"] = np.array(labels)[np.searchsorted(bins, ut["n_train"].values, side="left") - 1]
rng = np.random.RandomState(7); bci = {}
for b in labels:
    s_ = ut[ut["bucket"] == b]; row = {"users": int(len(s_))}
    for a, c in [("als", "pop"), ("cb", "pop"), ("cb", "als")]:
        dd = (s_["ndcg_" + a] - s_["ndcg_" + c]).values
        bs = np.array([dd[rng.randint(0, len(dd), len(dd))].mean() for _ in range(2000)])
        row["%s_minus_%s" % (a, c)] = [float(dd.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
    bci[b] = row
json.dump(bci, open(P + "/bucket_ci.json", "w"), ensure_ascii=False, indent=1)
fig, ax = plt.subplots(1, 3, figsize=(14.5, 3.9), gridspec_kw={"width_ratios": [1.25, 1, 0.9]})
bk = labels; xx = np.arange(len(bk))
for j, m in enumerate(M):
    ax[0].bar(xx + (j - 1) * 0.27, [ex["by_bucket"][b]["ndcg_" + m] for b in bk], 0.27, label=NAME[m], color=C[m])
ax[0].set_xticks(xx); ax[0].set_xticklabels(bk); ax[0].set_xlabel("추천에 사용한 평가 수 (학습 구간)"); ax[0].set_ylabel("NDCG@10"); ax[0].legend(fontsize=8); ax[0].set_title("평가 수 구간별 추천 정확도")
mu = np.array([bci[b]["als_minus_pop"][0] for b in bk]); lo = np.array([bci[b]["als_minus_pop"][1] for b in bk]); hi = np.array([bci[b]["als_minus_pop"][2] for b in bk])
ax[1].errorbar(xx, mu, yerr=[mu - lo, hi - mu], fmt="o", color=C["als"], ecolor="#555555", capsize=4)
ax[1].axhline(0, color="#4C72B0", lw=1.2, ls="--")
ax[1].set_xticks(xx); ax[1].set_xticklabels(bk); ax[1].set_xlabel("추천에 사용한 평가 수 (학습 구간)"); ax[1].set_ylabel("협업 필터링 - 인기 기반")
ax[1].set_title("협업 필터링과 인기 기반의 NDCG@10 차이 (95% 신뢰구간)", fontsize=11)
az = [100 * ex["by_bucket"][b]["all_zero"] for b in bk]
ax[2].bar(xx, az, color="#937860"); bar_labels(ax[2], xx, az, dy=0.8, fs=7.5)
ax[2].set_xticks(xx); ax[2].set_xticklabels(bk, fontsize=8.5); ax[2].set_ylim(0, 108); ax[2].set_xlabel("추천에 사용한 평가 수 (학습 구간)"); ax[2].set_ylabel("사용자 비율 (%)"); ax[2].set_title("세 기법 모두 정답을 못 맞힌 사용자")
save(fig, "fig_e_bucket.png")

# ---------- 그림 F: 정확도와 추천 다양성
fig, ax = plt.subplots(1, 2, figsize=(11, 3.7))
mu = [ex["overall"][m]["ndcg"] for m in M]; lo = [mu[k] - ex["overall"][m]["ndcg_ci"][0] for k, m in enumerate(M)]; hi = [ex["overall"][m]["ndcg_ci"][1] - mu[k] for k, m in enumerate(M)]
ax[0].bar([NAME[m] for m in M], mu, yerr=[lo, hi], capsize=5, color=[C[m] for m in M])
for k, v in enumerate(mu): ax[0].text(k + 0.18, v, "%.4f" % v, ha="left", va="bottom", fontsize=9)
ax[0].set_ylabel("NDCG@10 (오차 막대: 95% 신뢰구간)"); ax[0].set_title("기법별 추천 정확도")
dv = [ex["distinct_recipes"][m] for m in M]
ax[1].bar([NAME[m] for m in M], dv, color=[C[m] for m in M]); ax[1].set_yscale("log")
for k, v in enumerate(dv): ax[1].text(k, v * 1.15, "%s개\n(%.2f%%)" % (format(v, ","), 100.0 * v / ex["n_recipes"]), ha="center", va="bottom", fontsize=9)
ax[1].set_ylim(1, max(dv) * 12); ax[1].set_ylabel("추천에 등장한 레시피 종류 (로그 눈금)"); ax[1].set_title("추천 다양성: 전체 레시피 %s개 중" % format(ex["n_recipes"], ","))
save(fig, "fig_f_methods.png")

# ---------- 그림 G: 선택 방식 비교, 특성 중요도
fig, ax = plt.subplots(1, 2, figsize=(13, 4.1), gridspec_kw={"width_ratios": [1.25, 1]})
grp = [("평가 수만", "tree_n_train"), ("평가 기록 5개", "tree_rating"), ("전체 11개\n(텍스트 포함)", "tree_all")]
xx = np.arange(len(grp)); wdt = 0.36
for j, (suf, lab, col) in enumerate([("", "가중치 없음", "#CCB974"), ("_w", "가중치 있음(1·2위 NDCG 차이)", "#55A868")]):
    vals = [tr["cv"][k + suf]["ndcg"] for _, k in grp]
    mu_ = np.array([v[0] for v in vals]); lo_ = np.array([v[1] for v in vals]); hi_ = np.array([v[2] for v in vals])
    ax[0].bar(xx + (j - 0.5) * wdt, mu_, wdt, yerr=[mu_ - lo_, hi_ - mu_], capsize=4, color=col, label="트리: " + lab)
    for a_, v_ in zip(xx + (j - 0.5) * wdt, mu_): ax[0].text(a_, v_ * 0.5, "%.4f" % v_, ha="center", va="center", fontsize=8, rotation=90, color="white")
sc_ = tr["single_cv"]; orc = tr["oracle"]
ax[0].axhline(sc_[0], color=C[tr["best_single"]], ls="--", lw=1.3, label="단일 기법(%s) %.4f" % (NAME[tr["best_single"]], sc_[0]))
ax[0].axhspan(sc_[1], sc_[2], color=C[tr["best_single"]], alpha=0.12)
ax[0].axhline(orc[0], color="#8C8C8C", ls=":", lw=1.3, label="상한(사용자별 최고) %.4f" % orc[0])
ax[0].set_xticks(xx); ax[0].set_xticklabels(["트리 입력: " + g for g, _ in grp], fontsize=8.5)
ax[0].set_ylim(0, orc[2] * 1.18); ax[0].legend(fontsize=7.5, loc="upper left", ncol=2)
ax[0].set_ylabel("NDCG@10 (오차 막대: 95% 신뢰구간)"); ax[0].set_title("기법 선택 방식별 정확도 (5묶음 교차검증 3회)")
FNM = {"n_train": "평가 수", "n_pos": "4점 이상 평가 수", "mean_rating": "평균 별점", "avg_log_pop": "평가한 레시피의 인기도", "span_days": "활동 기간(일)",
       "n_terms": "프로필 항목 수", "conc": "프로필 집중도", "mean_review_len": "평균 리뷰 길이", "n_topics": "좋아한 음식 범주 수",
       "topic_entropy": "취향 다양성(범주 엔트로피)", "top_topic_share": "대표 범주 비중"}
keys = [k for k in tr["features"]["rating"] + tr["features"]["text"]]
keys = sorted(keys, key=lambda k: tr["importances"].get(k, 0) + tr["importances_w"].get(k, 0))
yy = np.arange(len(keys))
ax[1].barh(yy + 0.2, [tr["importances"].get(k, 0) for k in keys], 0.38, color="#CCB974", label="가중치 없음")
ax[1].barh(yy - 0.2, [tr["importances_w"].get(k, 0) for k in keys], 0.38, color="#55A868", label="가중치 있음")
ax[1].set_yticks(yy); ax[1].set_yticklabels([FNM[k] + (" *" if k in tr["features"]["text"] else "") for k in keys], fontsize=8.5)
ax[1].legend(fontsize=8, loc="lower right"); ax[1].set_xlabel("특성 중요도 (* 텍스트에서 나온 특성)")
ax[1].set_title("최종 트리(전체 특성)의 특성 중요도")
save(fig, "fig_g_tree.png")

# ---------- 그림 H: 성능 평가 (실행기 수, 구현 방식)
sc = [json.load(open(f)) for f in sorted(glob.glob(P + "/perf_scale_*.json"))]
if sc:
    has_b = os.path.exists(P + "/perf_bench.json")
    fig, ax = plt.subplots(1, 2 if has_b else 1, figsize=(12 if has_b else 6.5, 3.8)); ax = np.atleast_1d(ax)
    ne = sorted({d["executors"] for d in sc})
    for key, label, col in [("content_udf", "콘텐츠 기반 점수 계산 (pandas UDF)", "#DD8452"), ("review_vocab", "리뷰 토큰화 + 단어 사전", "#8172B3"), ("als_fit", "ALS 학습", "#55A868")]:
        mean = [np.mean([d["sec"][key] for d in sc if d["executors"] == e]) for e in ne]
        ax[0].plot(ne, mean, marker="o", color=col, label="%s (%.1f배)" % (label, mean[0] / mean[-1]))
        for d in sc: ax[0].scatter(d["executors"], d["sec"][key], color=col, s=14, alpha=0.5)
        for e, v in zip(ne, mean): ax[0].text(e, v, " %.0f초" % v, fontsize=8, va="bottom")
    ax[0].set_xticks(ne); ax[0].set_xticklabels(["실행기 %d개\n(%d코어)" % (e, 2 * e) for e in ne]); ax[0].set_ylim(0, None)
    ax[0].set_ylabel("실행 시간 (초)"); ax[0].set_ylim(0, ax[0].get_ylim()[1] * 1.45)
    ax[0].legend(fontsize=8, loc="upper right", title="괄호: 실행기 %d개 대비 %d개일 때의 속도" % (ne[0], ne[-1]), title_fontsize=8); ax[0].set_title("실행기 수에 따른 실행 시간")
    if has_b:
        b = J("perf_bench.json")
        ax[1].bar(["DataFrame 조인\n(처음 구현)", "브로드캐스트 + pandas UDF\n(현재 구현)"], [b["sec_join"], b["sec_udf"]], color=["#937860", "#DD8452"])
        for k, v in enumerate([b["sec_join"], b["sec_udf"]]): ax[1].text(k, v, "%.1f초" % v, ha="center", va="bottom", fontsize=10)
        ax[1].set_ylim(0, b["sec_join"] * 1.18)
        ax[1].set_ylabel("실행 시간 (초)"); ax[1].set_title("같은 사용자 %s명의 콘텐츠 기반 점수 계산 (%.0f배 차이)" % (format(b["users"], ","), b["speedup"]))
    save(fig, "fig_h_perf.png")
print("saved:", ", ".join(os.path.basename(f) for f in sorted(glob.glob(P + "/fig_*.png"))))
