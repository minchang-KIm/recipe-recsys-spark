# -*- coding: utf-8 -*-
"""원본 CSV에서 사전 점검용 표본을 만든다. cluster/setup/06_make_sample.py와 같은 규칙에 경로만 인자로 받는다.
   user_id를 25로 나눈 나머지가 3인 사용자(약 4%)의 평가 전부와, 그 평가에 나온 레시피 + 무작위 레시피 4천 건을 남긴다.
사용: python pipeline/make_sample.py data/raw data/sample
"""
import os, sys
import numpy as np, pandas as pd

src = sys.argv[1] if len(sys.argv) > 1 else "data/raw"
dst = sys.argv[2] if len(sys.argv) > 2 else "data/sample"
it = pd.read_csv(os.path.join(src, "RAW_interactions.csv"))
rc = pd.read_csv(os.path.join(src, "RAW_recipes.csv"))
s = it[it["user_id"] % 25 == 3]
rng = np.random.RandomState(7)
extra = rng.choice(rc["id"].values, min(4000, len(rc)), replace=False)
keep = set(s["recipe_id"].unique()) | set(extra)
r = rc[rc["id"].isin(keep)]
os.makedirs(dst, exist_ok=True)
s.to_csv(os.path.join(dst, "RAW_interactions.csv"), index=False)
r.to_csv(os.path.join(dst, "RAW_recipes.csv"), index=False)
print("full", len(it), len(rc), "sample", len(s), len(r), "users", s["user_id"].nunique())
