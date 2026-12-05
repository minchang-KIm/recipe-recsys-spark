#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pipeline/50_export_demo.py가 내보낸 모델을 웹 데모(docs/)가 읽는 파일로 바꾼다.

사용 예
  python demo/build_data.py --export data/export --out docs/data
입력 (--export 폴더)
  recipes.parquet, cb_vocab.parquet, users.parquet, review_lr.parquet, meta.json
  tree.json, experiment.json, bucket_ci.json, recipe_text.json, validation.json, review_text.json, eda.json
출력 (--out 폴더)
  meta.json        설정, 보고서 결과(구간별 정확도, 트리, 교차검증), 군집 이름, ALS의 Y^T Y, 사용자 지도 PCA
  items.json       한국 마트 식재료 목록(이름, 분류, 단위, 아이콘)과 예시 냉장고
  recipes.json     데모 레시피(재료, 콘텐츠 기반 단어, 인기 점수, 군집)
  ingredients.json Food.com 재료 문자열과 대응 식재료
  cb.json          콘텐츠 기반 사전(단어, IDF, 화면 표시 이름)
  users.json, users.bin    비슷한 사용자 후보(요인, 지도 좌표, 최근에 좋아한 레시피)
  item_factors.bin ALS 레시피 요인 (float32, 레시피 순서 x rank)
  review_lr.json   리뷰 어조 분류기 가중치
  presets.json     예시 사용자 기록
"""
import argparse, ast, json, math, os, re, sys
from datetime import date, timedelta
import numpy as np, pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ko_items import ITEMS, CATS, GENERIC, NONFOOD, PRESET_FRIDGE, PANTRY_SET   # noqa: E402
from tag_ko import TAG_KO, CLUSTER_KO, CLUSTER_SIG, CLUSTER_ICON                # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--export", default="data/export")
ap.add_argument("--out", default="docs/data")
ap.add_argument("--min-cnt", type=int, default=5, help="학습 구간에서 이 수 이상 평가받은 레시피만 데모에 넣는다")
ap.add_argument("--max-missing-unmapped", type=int, default=0, help="한국 마트 식재료로 대응하지 못한 재료를 이 수까지 허용")
args = ap.parse_args()
E, O = args.export, args.out
os.makedirs(O, exist_ok=True)
J = lambda f: json.load(open(os.path.join(E, f), encoding="utf-8"))
meta_x = J("meta.json")
rank = meta_x["als"]["rank"]

# ---------------------------------------------------------------- 1. 재료 문자열 -> 식재료 대응
comp = [(i, it["id"], re.compile(it["inc"]), re.compile(it["exc"]) if it["exc"] else None) for i, it in enumerate(ITEMS)]
gen = [(re.compile(p), [next(k for k, it in enumerate(ITEMS) if it["id"] == x) for x in ids]) for p, ids in GENERIC]
nonfood = re.compile(NONFOOD)
staple_ix = [i for i, it in enumerate(ITEMS) if it["staple"]]

def match(s):
    m = [i for i, _, inc, exc in comp if inc.search(s) and not (exc and exc.search(s))]
    for g, ids in gen:
        if g.search(s):
            m += [i for i in ids if i not in m]
    return m

rec = pd.read_parquet(os.path.join(E, "recipes.parquet"))
def parse_list(s):
    try:
        return [str(x).strip().lower() for x in ast.literal_eval(s) if str(x).strip()]
    except Exception:
        return []
rec["ing"] = rec["ingredients"].map(parse_list)
uniq = sorted({x for L in rec["ing"] for x in L})
is_nf = {s: bool(nonfood.search(s)) for s in uniq}
mt = {s: ([] if is_nf[s] else match(s)) for s in uniq}
occ = [(x, 1) for L in rec["ing"] for x in L if not is_nf[x]]
cov = sum(1 for x, _ in occ if mt[x]) / max(1, len(occ))
print("재료 문자열 %d개, 음식 재료 등장 %d회 중 대응 %.2f%%" % (len(uniq), len(occ), 100 * cov))
miss = pd.Series([x for x, _ in occ if not mt[x]]).value_counts().head(15)
print("대응하지 못한 재료 (등장 횟수 상위): " + ", ".join("%s %d" % (k, v) for k, v in miss.items()))

# ---------------------------------------------------------------- 2. 데모 레시피 고르기
rec["food"] = [[x for x in L if not is_nf[x]] for L in rec["ing"]]
rec["unmapped"] = [sum(1 for x in L if not mt[x]) for L in rec["food"]]
rec["has_f"] = rec["factor"].map(lambda v: v is not None and len(v) == rank)
cat = rec[(rec["cnt"] >= args.min_cnt) & rec["has_f"] & (rec["unmapped"] <= args.max_missing_unmapped)
          & (rec["food"].map(len) >= 2) & rec["name"].notna()].copy()
cat["name"] = cat["name"].str.replace(r"\s+", " ", regex=True).str.strip()
cat = cat.sort_values(["pos", "recipe_id"], ascending=[False, True]).reset_index(drop=True)   # 인기 순서 = 보고서 pop_recs 정렬
print("데모 레시피 %d개 (학습 평가 %d건 이상, ALS 요인 있음, 재료가 모두 한국 마트 식재료로 대응)" % (len(cat), args.min_cnt))
rid2ix = {int(r): i for i, r in enumerate(cat["recipe_id"].values)}

# 레시피에 쓰인 재료 문자열만 남겨 번호를 다시 붙인다
used = sorted({x for L in cat["food"] for x in L})
ing_ix = {s: i for i, s in enumerate(used)}
ingredients = {"s": used, "items": [mt[s] for s in used]}

# 콘텐츠 기반 사전: 데모 레시피에 나오는 단어만 (프로필의 단어 수 특성 n_terms 계산에 그대로 쓸 수 있다)
cbv = pd.read_parquet(os.path.join(E, "cb_vocab.parquet")).sort_values("cidx")
used_t = sorted({t for L in cat["cb_terms"] for t in L})
t_new = {t: i for i, t in enumerate(used_t)}
cterm = cbv.set_index("cidx").loc[used_t]

def term_label(term):
    kind, body = term[0], term[2:]
    if kind == "i":
        m = mt.get(body) or (match(body) if not nonfood.search(body) else [])
        return ("%s (%s)" % (ITEMS[m[0]]["ko"], body)) if m else body
    return TAG_KO.get(body, body.replace("-", " "))
cb = {"t": [str(x) for x in cterm["term"].values], "idf": [round(float(x), 5) for x in cterm["idf"].values],
      "ko": [term_label(x) for x in cterm["term"].values]}

recipes = {
    "id": [int(x) for x in cat["recipe_id"].values],
    "name": [str(x) for x in cat["name"].values],
    "min": [int(x) if x is not None and x == x else 0 for x in cat["minutes"].values],
    "steps": [int(x) if x == x else 0 for x in cat["n_steps"].values],
    "cnt": [int(x) for x in cat["cnt"].values],
    "pos": [int(x) for x in cat["pos"].values],
    "cl": [int(x) for x in cat["cluster"].values],
    "ing": [[ing_ix[x] for x in L] for L in cat["food"].values],
    "t": [[t_new[t] for t in L] for L in cat["cb_terms"].values],
}
Y = np.vstack(cat["factor"].values).astype(np.float32)
Y.tofile(os.path.join(O, "item_factors.bin"))

# ---------------------------------------------------------------- 3. 비슷한 사용자 후보와 지도(PCA)
us = pd.read_parquet(os.path.join(E, "users.parquet"))
U = np.vstack(us["factor"].values).astype(np.float64)
nrm = np.linalg.norm(U, axis=1)
keep = nrm > 1e-6
us, U, nrm = us[keep].reset_index(drop=True), U[keep], nrm[keep]
Un = U / nrm[:, None]
mu = Un.mean(axis=0)
_, sv, Vt = np.linalg.svd(Un - mu, full_matrices=False)
comps = Vt[:2]
xy = (Un - mu) @ comps.T
expl = (sv[:2] ** 2 / (sv ** 2).sum()).tolist()
Un.astype(np.float32).tofile(os.path.join(O, "users.bin"))
users = {"id": [int(x) for x in us["user_id"].values], "n": [int(x) for x in us["n_train"].values],
         "pos": [int(x) for x in us["n_pos"].values], "span": [int(x) for x in us["span_days"].values],
         "xy": [[round(float(a), 4), round(float(b), 4)] for a, b in xy],
         "liked": [[rid2ix[r] for r in L if r in rid2ix][:5] for L in us["liked"].values]}
print("비슷한 사용자 후보 %d명 (요인이 0에 가까운 %d명 제외), 지도 PCA 설명 비율 %.1f%% + %.1f%%" % (
    len(us), int((~keep).sum()), 100 * expl[0], 100 * expl[1]))

# ---------------------------------------------------------------- 4. 리뷰 어조 분류기
lr = pd.read_parquet(os.path.join(E, "review_lr.parquet"))
review_lr = {"b": round(meta_x["review_lr"]["intercept"], 6),
             "w": {str(t): round(float(w), 5) for t, w in zip(lr["term"].values, lr["weight"].values) if abs(w) >= 1e-5},
             "auc": meta_x["review_lr"]["auc"]}

# ---------------------------------------------------------------- 5. 보고서 결과: 트리, 구간별 정확도, 교차검증
def parse_tree(s):
    """Spark DecisionTreeClassificationModel.toDebugString -> {f, t, l, r} / {leaf}"""
    lines = [ln.rstrip() for ln in s.splitlines() if ln.strip() and not ln.startswith("DecisionTree")]
    pos = [0]
    def node():
        ln = lines[pos[0]].strip(); pos[0] += 1
        if ln.startswith("->"):
            return {"leaf": ln[2:].strip()}
        m = re.match(r"If \((\w+) <= ([-\d.Ee]+)\)", ln)
        left = node()
        pos[0] += 1                                     # Else 줄
        right = node()
        return {"f": m.group(1), "t": float(m.group(2)), "l": left, "r": right}
    return node()
tr = J("tree.json"); ex = J("experiment.json"); bci = J("bucket_ci.json"); rt = J("recipe_text.json")
# 군집 이름: 보고서와 같은 군집 결과일 때만 tag_ko.py의 이름을 쓰고, 아니면 대표 단어 두 개로 만든다
REPORT_CLUSTERS = len(rt["clusters"]) == len(CLUSTER_SIG) and all(
    CLUSTER_SIG.get(c["cluster"]) == c["top_terms"][0] for c in rt["clusters"])
def cluster_name(c):
    if REPORT_CLUSTERS:
        return CLUSTER_KO.get(c["cluster"], "군집 %d" % c["cluster"])
    return "·".join(TAG_KO.get(t[2:], t[2:].replace("-", " ")) for t in c["top_terms"][:2])
print("군집 이름: " + ("보고서 군집 40개 이름" if REPORT_CLUSTERS else "대표 단어로 만든 이름 (보고서와 다른 군집 결과)"))
va = J("validation.json"); rv = J("review_text.json"); eda = J("eda.json")
cvrows = []
for k in ["tree_n_train", "tree_n_train_w", "tree_rating", "tree_rating_w", "tree_all", "tree_all_w"]:
    c = tr["cv"][k]
    cvrows.append({"k": k, "w": c["weighted"], "ndcg": c["ndcg"], "diff": c["diff_vs_single"], "rel": c["rel_gain"]})
meta = {
    "source": {"n_train": meta_x["n_train"], "checks": {"foldin": meta_x["check_foldin"], "recs_als": meta_x["check_recs_als"]},
               "eda": {k: eda[k] for k in ["n_interactions", "n_recipes", "n_users"]}},
    "als": {"rank": rank, "alpha": meta_x["als"]["alpha"], "reg": meta_x["als"]["reg"], "YtY": meta_x["als"]["YtY"]},
    "cb": {"topt": meta_x["config"]["cb"]["topt"], "max_df": meta_x["config"]["cb"]["max_df"]},
    "tree_w": parse_tree(tr["final_tree_w"]), "tree": parse_tree(tr["final_tree"]),
    "tree_cv": {"single": tr["single_cv"], "oracle": tr["oracle"], "rows": cvrows, "n_usable": tr["n_usable"], "n_users": tr["n_users"]},
    "buckets": [{"b": b, **{m: ex["by_bucket"][b]["ndcg_" + m] for m in ["pop", "cb", "als"]}, "users": ex["by_bucket"][b]["users"],
                 "zero": ex["by_bucket"][b]["all_zero"]} for b in ["1", "2", "3-4", "5-9", "10-19", "20-49", "50+"]],
    "bucket_ci": bci, "overall": {m: {"ndcg": ex["overall"][m]["ndcg"], "ci": ex["overall"][m]["ndcg_ci"], "recall": ex["overall"][m]["recall"]}
                                  for m in ["pop", "cb", "als"]},
    "clusters": {str(c["cluster"]): {"ko": cluster_name(c), "size": c["size"],
                                     "icon": CLUSTER_ICON.get(c["cluster"], "fork_and_knife_with_plate") if REPORT_CLUSTERS else "fork_and_knife_with_plate",
                                     "top": [t[2:] for t in c["top_terms"][:6]]} for c in rt["clusters"]},
    "review": {"auc_report": rv["auc"], "auc_demo": meta_x["review_lr"]["auc"], "zero_pos_share": rv["groups"]["0점"]["pos_share"]},
    "map": {"mean": mu.tolist(), "comps": comps.tolist(), "explained": expl},
    "counts": {"recipes": len(cat), "ingredients": len(used), "cb_terms": len(used_t), "users": len(us), "coverage": cov,
               "min_cnt": args.min_cnt},
    "validation": va["chosen"],
}

# ---------------------------------------------------------------- 6. 식재료 목록과 예시 냉장고
n_rec_item = np.zeros(len(ITEMS), dtype=int)
for L in recipes["ing"]:
    for k in {i for x in L for i in ingredients["items"][x]}:
        n_rec_item[k] += 1
items = {"cats": CATS, "list": [{"id": it["id"], "ko": it["ko"], "cat": it["cat"], "unit": it["unit"], "step": it["step"],
                                 "use": it["use"], "icon": it["icon"], "staple": it["staple"], "n": int(n_rec_item[k])}
                                for k, it in enumerate(ITEMS)],
         "fridge": {k: v for k, v in PRESET_FRIDGE.items() if v}, "pantry": PANTRY_SET}

# ---------------------------------------------------------------- 7. 예시 사용자: 서로 다른 기법이 배정되도록 고른 가상의 기록
def pick(clusters, n, max_cnt=None, min_cnt=None, skip=()):
    c = cat[cat["cluster"].isin(clusters)]
    if max_cnt is not None:
        c = c[c["cnt"] <= max_cnt]
    if min_cnt is not None:
        c = c[c["cnt"] >= min_cnt]
    out = [rid2ix[int(r)] for r in c["recipe_id"].values if rid2ix[int(r)] not in skip]
    return out[:n]
d0 = date(2026, 7, 15)   # 가장 긴 예시 기록이 오늘(2026-12-05) 전에 끝나도록
def hist(ixs, ratings, gaps):
    d, h = d0, []
    for i, (ix, r) in enumerate(zip(ixs, ratings)):
        d = d + timedelta(days=gaps[i] if i < len(gaps) else 0)
        h.append({"r": ix, "rating": r, "date": d.isoformat(), "review": "", "src": "rate"})
    return h
if REPORT_CLUSTERS:
    # 보고서 군집 번호로 고른 기록: 닭·돼지고기·파스타 등 여러 범주 / 케이크·쿠키 같은 디저트 / 유명한 레시피
    p1 = pick([1, 20, 23, 9, 39, 28, 25], 40, min_cnt=40)
    p1 = [p1[i] for i in range(0, len(p1), 4)][:9]
    p2 = pick([29, 19, 3, 0], 20, max_cnt=60, min_cnt=8)[:6]
    p3 = pick([20, 25, 12, 11], 12, min_cnt=150)[:4]
    names = ["넉 달 동안 여러 요리를 해 본 사용자", "주말에 디저트를 몰아서 구운 사용자", "인기 요리만 해 본 사용자"]
    descs = ["활동 기간이 길고 좋아한 음식 범주가 다양함", "이틀 동안 덜 알려진 디저트 레시피를 평가함", "한 달 동안 유명한 레시피 몇 개를 평가함"]
else:
    # 다른 데이터: 군집마다 가장 인기 있는 레시피 / 가장 큰 군집의 덜 알려진 레시피 / 전체 인기 상위
    by_cl = cat[cat["cluster"] >= 0].groupby("cluster")
    p1 = [rid2ix[int(g["recipe_id"].iloc[0])] for _, g in sorted(by_cl, key=lambda kv: -len(kv[1]))][:9]
    big = cat["cluster"].value_counts().index[0] if len(cat) else -1
    p2 = [rid2ix[int(r)] for r in cat[cat["cluster"] == big].sort_values(["cnt", "recipe_id"])["recipe_id"].values][:6]
    p3 = list(range(min(4, len(cat))))
    names = ["여러 범주를 오래 평가한 사용자", "한 범주를 이틀 동안 몰아서 평가한 사용자", "인기 요리만 해 본 사용자"]
    descs = ["군집마다 가장 인기 있는 레시피를 넉 달 동안 평가함", "가장 큰 군집의 덜 알려진 레시피를 평가함", "인기 상위 레시피 몇 개를 평가함"]
presets = [
    {"name": "처음 온 사용자", "desc": "기록이 없어 인기 기반만 쓸 수 있는 상태", "h": []},
    {"name": names[0], "desc": descs[0], "h": hist(p1, [5, 4, 5, 5, 4, 5, 3, 5, 4], [0, 15, 14, 16, 13, 15, 14, 12, 16])},
    {"name": names[1], "desc": descs[1], "h": hist(p2, [5, 5, 4, 5, 5, 4], [0, 0, 1, 0, 1, 0])},
    {"name": names[2], "desc": descs[2], "h": hist(p3, [5, 4, 5, 4], [0, 9, 10, 11])},
]

# ---------------------------------------------------------------- 저장
def dump(name, obj):
    with open(os.path.join(O, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
for n, o in [("meta.json", meta), ("items.json", items), ("recipes.json", recipes), ("ingredients.json", ingredients),
             ("cb.json", cb), ("users.json", users), ("review_lr.json", review_lr), ("presets.json", presets)]:
    dump(n, o)
tot = 0
for f in sorted(os.listdir(O)):
    sz = os.path.getsize(os.path.join(O, f)); tot += sz
    print("  %-18s %8.1f KB" % (f, sz / 1024))
print("합계 %.1f MB" % (tot / 1048576))
