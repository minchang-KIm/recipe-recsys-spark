# -*- coding: utf-8 -*-
# 스크립트 사전 점검용 표본 만들기: 사용자 4%의 평가와 그 레시피(+무작위 레시피 4천 건)만 뽑는다. (master에서 python3로 실행)
import pandas as pd, numpy as np, os
P = "/home/ubuntu/project/data"
it = pd.read_csv(P + "/RAW_interactions.csv")
rc = pd.read_csv(P + "/RAW_recipes.csv")
s = it[it["user_id"] % 25 == 3]
rng = np.random.RandomState(7)
extra = rng.choice(rc["id"].values, 4000, replace=False)
keep = set(s["recipe_id"].unique()) | set(extra)
r = rc[rc["id"].isin(keep)]
os.makedirs(P + "/sample", exist_ok=True)
s.to_csv(P + "/sample/RAW_interactions.csv", index=False)
r.to_csv(P + "/sample/RAW_recipes.csv", index=False)
print("full", len(it), len(rc), "sample", len(s), len(r), "users", s["user_id"].nunique())
