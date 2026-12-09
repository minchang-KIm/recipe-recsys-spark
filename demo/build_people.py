#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""웹 데모의 '사람 지도' 데이터를 만든다.

학습 구간에서 4점 이상 평가가 5건 이상인 사용자(데모 export의 users.parquet) 가운데 일부를 고르고,
각 사용자에게 NVIDIA Nemotron-Personas-Korea(CC BY 4.0)의 가상 인물 한 명을 짝지어 보여 준다.
인물은 사용자가 좋아한 요리의 음식 범주와 인물의 음식 취향 문장(culinary_persona)의 낱말이 맞도록 고른다.
비슷한 사람 찾기는 브라우저에서 같은 요리를 좋아했는지와 ALS 사용자 요인의 코사인 유사도로 계산한다.
ALS 사용자 요인을 t-SNE로 펼친 '사람 지도'의 좌표도 함께 만든다(scikit-learn).

사용 예
  python demo/build_people.py --export data/export --personas ~/personas/train-00000.parquet --out docs/data
  python demo/build_people.py --export data/export --personas none --out docs/data   (인물 데이터 없이: '이웃 001' 같은 이름만 만든다)
출력
  people.json  인물 정보, 평가 수, 좋아한 레시피(데모 레시피 번호, 최근 8개까지), 음식 범주, 사람 지도 좌표(0~9999)
  people.bin   ALS 사용자 요인(길이 1로 정규화, float32, 인물 순서 x rank)
"""
import argparse, json, os, re
import numpy as np, pandas as pd, pyarrow.parquet as pq

ap = argparse.ArgumentParser()
ap.add_argument("--export", default="data/export")
ap.add_argument("--personas", required=True)
ap.add_argument("--out", default="docs/data")
ap.add_argument("--n", type=int, default=6000)
ap.add_argument("--seed", type=int, default=7)
a = ap.parse_args()
rng = np.random.default_rng(a.seed)

recipes = json.load(open(os.path.join(a.out, "recipes.json"), encoding="utf-8"))
rid2ix = {rid: i for i, rid in enumerate(recipes["id"])}
cl = np.array(recipes["cl"])

# ---------------------------------------------------------------- 음식 범주 (레시피 군집 40개를 7묶음으로)
GROUPS = [
    ("sweet", "디저트·빵", [0, 3, 4, 7, 10, 15, 19, 26, 27, 29, 31, 34, 38],
     r"빵|베이커리|케이크|디저트|쿠키|제과|베이킹|머핀|와플|팬케이크|도넛|마카롱|타르트|파이|초콜릿|달콤|브런치|팥빙수|떡"),
    ("meat", "고기 요리", [5, 12, 16, 20, 23, 30, 33, 39],
     r"고기|삼겹살|갈비|스테이크|치킨|닭|바비큐|불고기|구이|족발|보쌈|수육|돈가스|곱창|한우|목살"),
    ("asia", "아시아식·카레", [1, 28],
     r"짜장|짬뽕|탕수육|중식|중국|마라|쌀국수|팟타이|카레|커리|동남아|일식|라멘|덮밥|볶음밥|딤섬|훠궈|떡볶이|매콤|매운"),
    ("sea", "생선·해산물", [6, 18, 35],
     r"회|초밥|생선|해산물|조개|새우|게장|대게|굴|오징어|낙지|횟집|해물|고등어|연어|갈치|아귀|물회|전복"),
    ("west", "파스타·치즈·샌드위치", [2, 21, 24, 25, 37],
     r"파스타|피자|까르보나라|리조또|이탈리안|양식|치즈|그라탕|샌드위치|햄버거|버거|토스트"),
    ("light", "국물·채소·달걀", [9, 11, 17, 32, 36],
     r"나물|비빔밥|된장|청국장|찌개|국밥|샐러드|채소|채식|두부|국수|죽|백반|쌈|수프|탕|칼국수|계란|달걀"),
    ("drink", "음료·소스", [8, 13, 14, 22],
     r"커피|카페|스무디|주스|칵테일|와인|맥주|막걸리|소주|라떼|차를|녹차|하이볼"),
]
cl2g = {}
for gi, (_, _, cls, _) in enumerate(GROUPS):
    for c in cls:
        cl2g[c] = gi

# ---------------------------------------------------------------- 사용자 고르기
us = pd.read_parquet(os.path.join(a.export, "users.parquet"))
U = np.vstack(us["factor"].values).astype(np.float64)
nrm = np.linalg.norm(U, axis=1)
liked = [[rid2ix[r] for r in L if r in rid2ix] for L in us["liked"].values]
ok = (nrm > 1e-6) & (np.array([len(L) for L in liked]) >= 5)
cand = np.flatnonzero(ok)
pick = np.sort(rng.choice(cand, size=min(a.n, len(cand)), replace=False))
Un = (U[pick] / nrm[pick, None]).astype(np.float32)
liked = [liked[i] for i in pick]
grp = []
for L in liked:
    cnt = np.bincount([cl2g.get(int(cl[j]), 5) for j in L], minlength=len(GROUPS))
    grp.append(int(np.argmax(cnt)))
grp = np.array(grp)
print("사용자 %d명 선택 (후보 %d명), 음식 범주 분포 %s" % (len(pick), len(cand), np.bincount(grp, minlength=len(GROUPS)).tolist()))

# ---------------------------------------------------------------- 가상 인물 짝짓기
cols = ["uuid", "culinary_persona", "sex", "age", "district", "occupation"]
if a.personas == "none":
    m = len(pick)
    P = pd.DataFrame({"uuid": [str(i) for i in range(m)], "culinary_persona": ["이웃%04d 씨는 " % (i + 1) for i in range(m)],
                      "sex": rng.choice(["남자", "여자"], m), "age": rng.integers(20, 80, m), "district": [""] * m, "occupation": [""] * m})
else:
    P = pq.read_table(a.personas, columns=cols).to_pandas()
P["name"] = P["culinary_persona"].str.extract(r"^(\S{2,6}) 씨")
P = P[P["name"].notna()].reset_index(drop=True)

def first_sentence(s, limit=92):
    body = re.sub(r"^\S{2,6} 씨는\s*", "", s.strip())
    sent = re.split(r"(?<=[다요])\.\s", body)[0].rstrip(".")
    if len(sent) <= limit:
        return sent
    # 긴 문장은 쉼표나 연결어미(~며, ~고, ~거나) 뒤에서 끊는다
    cut = -1
    for m in re.finditer(r"(,|며|고|거나|는데|지만)\s", sent):
        if 30 <= m.end() <= limit:
            cut = m.start() + (0 if m.group(1) == "," else len(m.group(1)))
    if cut < 0:
        cut = sent.rfind(" ", 0, limit)
    return sent[:cut].rstrip(" ,") + "…"

P["food"] = P["culinary_persona"].map(first_sentence)
hits = np.zeros((len(P), len(GROUPS)), dtype=np.int32)
for gi, (_, _, _, pat) in enumerate(GROUPS):
    hits[:, gi] = P["food"].str.count(pat).values
used = np.zeros(len(P), dtype=bool)
order = rng.permutation(len(pick))
assign = np.full(len(pick), -1)
pools = {}
for gi in range(len(GROUPS)):
    others = np.delete(hits, gi, axis=1).max(axis=1)
    strong = np.flatnonzero((hits[:, gi] > 0) & (hits[:, gi] >= others))
    pools[gi] = list(rng.permutation(strong))
generic = list(rng.permutation(len(P)))
for k in order:
    pool = pools[grp[k]]
    while pool and used[pool[-1]]:
        pool.pop()
    if pool:
        assign[k] = pool.pop()
    else:
        while used[generic[-1]]:
            generic.pop()
        assign[k] = generic.pop()
    used[assign[k]] = True
matched = np.mean([hits[assign[k], grp[k]] > 0 for k in range(len(pick))])
print("음식 범주 낱말이 맞는 인물 비율 %.1f%%" % (100 * matched))

SIDO = {"경상북": "경북", "경상남": "경남", "전라남": "전남", "전라북": "전북", "충청남": "충남", "충청북": "충북"}
def region(d):
    p = str(d).split("-")
    p[0] = SIDO.get(p[0], p[0])
    return " ".join(p[:2])

people = []
for k in range(len(pick)):
    r = P.iloc[assign[k]]
    occ = str(r["occupation"])
    occ = "" if occ in ("무직", "nan") else re.sub(r"^그 외\s*", "", occ)
    people.append([r["name"], int(r["age"]), 1 if r["sex"] == "여자" else 0, region(r["district"]), occ, r["food"]])
# ---------------------------------------------------------------- 사람 지도 (2차원 배치)
# ALS 사용자 요인(길이 1)을 코사인 거리의 t-SNE로 평면에 펼친다. 가까운 점일수록 요인이 비슷한 사람이다.
# 브라우저는 내 요인과 코사인 유사도가 큰 사람들의 자리로 내 위치를 정하므로, 같은 공간에서 계산한 지도를 쓴다.
from sklearn.manifold import TSNE
m = len(liked)
if m >= 8:
    emb = TSNE(n_components=2, metric="cosine", init="pca", perplexity=min(40.0, (m - 1) / 3.0),
               random_state=a.seed).fit_transform(Un.astype(np.float64))
else:                                  # 사람이 너무 적으면 원 위에 놓는다
    th = np.linspace(0, 2 * np.pi, m, endpoint=False)
    emb = np.c_[np.cos(th), np.sin(th)]
lo, hi = emb.min(axis=0), emb.max(axis=0)
xy = np.round((emb - lo) / np.maximum(hi - lo, 1e-9) * 9999).astype(int)
print("사람 지도: %d명, ALS 요인의 t-SNE 배치" % m)

out = {
    "groups": [{"k": g[0], "ko": g[1]} for g in GROUPS],
    "src": None if a.personas == "none" else {"name": "NVIDIA Nemotron-Personas-Korea", "license": "CC BY 4.0",
                                             "url": "https://huggingface.co/datasets/nvidia/Nemotron-Personas-Korea"},
    "p": people,
    "g": grp.tolist(),
    "n": [int(x) for x in us["n_train"].values[pick]],
    "liked": liked,
    "xy": xy.ravel().tolist(),
}
with open(os.path.join(a.out, "people.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
Un.tofile(os.path.join(a.out, "people.bin"))
print("people.json %.0f KB, people.bin %.0f KB" % (os.path.getsize(os.path.join(a.out, "people.json")) / 1024,
                                                   os.path.getsize(os.path.join(a.out, "people.bin")) / 1024))
