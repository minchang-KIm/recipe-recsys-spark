#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pipeline/50_export_demo.py가 내보낸 모델을 웹 데모(docs/)가 읽는 파일로 바꾼다.

사용 예
  python demo/build_data.py --export data/export --recency results/tree_recency.json --out docs/data
  python demo/build_people.py --export data/export --personas <Nemotron-Personas-Korea parquet> --out docs/data
입력 (--export 폴더)
  recipes.parquet, cb_vocab.parquet, meta.json
  tree.json, experiment.json, bucket_ci.json, recipe_text.json, validation.json, review_text.json, eda.json
출력 (--out 폴더)
  meta.json        설정, 보고서 결과(구간별 정확도, 트리, 교차검증), 쉰 기간 트리, 군집 이름, ALS의 Y^T Y
  items.json       한국 마트 식재료 목록(이름, 분류, 단위, 아이콘)과 예시 냉장고
  recipes.json     데모 레시피(재료, 콘텐츠 기반 단어, 인기 점수, 군집)
  ingredients.json Food.com 재료 문자열과 대응 식재료
  cb.json          콘텐츠 기반 사전(단어, IDF, 화면 표시 이름)
  item_factors.bin ALS 레시피 요인 (float32, 레시피 순서 x rank)
  presets.json     발표용 예시 사용자 '내 냉장고'의 세 시점 (처음 온 날, 하나 만든 직후, 한 달 쓰고 다시 온 날)
  (비슷한 사람 데이터 people.json, people.bin은 build_people.py가 만든다)
"""
import argparse, ast, json, math, os, re, sys
from datetime import date, timedelta
import numpy as np, pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ko_items import ITEMS, CATS, GENERIC, NONFOOD, MY_FRIDGE                    # noqa: E402
from tag_ko import TAG_KO, CLUSTER_KO, CLUSTER_SIG, CLUSTER_ICON                # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--export", default="data/export")
ap.add_argument("--out", default="docs/data")
ap.add_argument("--recency", default="results/tree_recency.json", help="36_tree_recency.py 결과 (쉰 기간을 추가한 선택 기준)")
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
va = J("validation.json"); eda = J("eda.json")
rc = json.load(open(args.recency, encoding="utf-8"))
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
    "tree_gap": parse_tree(rc["final"]["tree_n_gap_w"]["tree"]),
    "gap_cv": {k: {"ndcg": rc["cv"][k]["ndcg"], "diff": rc["cv"][k]["diff_vs_single"], "rel": rc["cv"][k]["rel_gain"]}
               for k in ["tree_n_gap_w", "tree_all_gap_w", "tree_gap_w", "tree_all_w"]},
    # 평가 수 구간 x 다시 평가한 시점별 세 기법의 NDCG@10 (웹 화면의 '실험 결과' 창)
    "gap_cross": [{"b": c["bucket"], "gap": c["gap"], "users": c["users"], "pop": c["ndcg_pop"], "cb": c["ndcg_cb"], "als": c["ndcg_als"],
                   "cb_pop": c["cb_minus_pop"], "als_pop": c["als_minus_pop"]} for c in rc["cross"]],
    "gap_eval": {"n_users": rc["n_users"], "folds": rc["folds"], "reps": rc["reps"], "single": rc["single_cv"]},
    "counts": {"recipes": len(cat), "ingredients": len(used), "cb_terms": len(used_t), "coverage": cov,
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
         "fridge": MY_FRIDGE}

# ---------------------------------------------------------------- 7. 발표용 예시 사용자 '내 냉장고'
# 같은 냉장고로 세 시점을 만든다. d는 '지금'을 0으로 둔 날짜 차이(일)이다.
name2ix = {str(nm): rid2ix[int(r)] for r, nm in zip(cat["recipe_id"].values, cat["name"].values)}
def H(rows):
    # 다른 데이터(예: 표본)에서 데모 레시피에 없는 요리는 빼고 만든다
    out = []
    for nm, rt, d in rows:
        if nm in name2ix:
            out.append({"r": name2ix[nm], "rating": rt, "d": d})
        else:
            print("예시 사용자 기록에서 뺀 요리 (데모 레시피에 없음): %s" % nm)
    return out
MONTH = [("easy stove top macaroni cheese", 5, -35), ("perfect pork tenderloin", 4, -29),
         ("mashed red potatoes with garlic and parmesan", 5, -22), ("grilled cheese diner style", 4, -16),
         ("kittencal s fluffiest scrambled eggs", 5, -11), ("easy fried rice", 5, -7)]
presets = [
    {"key": "day1", "name": "처음 온 날", "fridge": MY_FRIDGE, "h": []},
    {"key": "cooked", "name": "하나 만들고 별점 준 직후", "fridge": MY_FRIDGE, "h": H([("easy stove top macaroni cheese", 5, 0)])},
    {"key": "month", "name": "한 달 쓰고 일주일 만에 다시 온 날", "fridge": MY_FRIDGE, "h": H(MONTH)},
    {"key": "empty", "name": "빈 냉장고에서 시작", "fridge": [], "h": []},
]

# ---------------------------------------------------------------- 저장
def dump(name, obj):
    with open(os.path.join(O, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
for n, o in [("meta.json", meta), ("items.json", items), ("recipes.json", recipes), ("ingredients.json", ingredients),
             ("cb.json", cb), ("presets.json", presets)]:
    dump(n, o)
tot = 0
for f in sorted(os.listdir(O)):
    sz = os.path.getsize(os.path.join(O, f)); tot += sz
    print("  %-18s %8.1f KB" % (f, sz / 1024))
print("합계 %.1f MB" % (tot / 1048576))
