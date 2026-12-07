# -*- coding: utf-8 -*-
# 5단계 보충 [분석]: 같은 날 이어서 남긴 평가는 그 사용자의 취향 프로필과 더 닮았는가. (Master에서 python3로 실행, 결과 파일 후처리)
#   입력: results/explain_pairs.csv (35_explain.py: 정답별 순위, 프로필과의 유사도, 범주), explain_users.csv (쉰 기간), user_table.csv (평가 수)
#   출력: results/gap_similarity.json
import os, json
import pandas as pd
R = os.environ.get("RECSYS_HOME", "/home/ubuntu/project") + "/results"
p = pd.read_csv(R + "/explain_pairs.csv"); u = pd.read_csv(R + "/explain_users.csv"); t = pd.read_csv(R + "/user_table.csv")[["user_id", "n_train"]]
d = p.merge(u[["user_id", "gap_days"]], on="user_id").merge(t, on="user_id")
assert len(d) == len(p)
d["cos0"] = d["cos"].fillna(0.0)
d["b"] = pd.cut(d["n_train"], [0, 2, 9, 10**9], labels=["1~2건", "3~9건", "10건 이상"])
d["g"] = (d["gap_days"] == 0).map({True: "같은 날", False: "하루 이상 뒤"})
out = []
print("== 정답 %d쌍: 평가 수와 쉰 기간별로 정답이 취향 프로필과 닮은 정도" % len(d))
print("   평가 수     쉰 기간        정답 쌍   프로필과의 유사도   겹치는 항목이 있는 정답   전에 좋아한 범주 안 (무작위 기대)")
for b in ["1~2건", "3~9건", "10건 이상", "전체"]:
    for g in ["같은 날", "하루 이상 뒤"]:
        s = d[(d["g"] == g) & ((d["b"] == b) if b != "전체" else True)]
        w = s[s["same"].notna()]
        r = {"bucket": b, "gap": g, "pairs": int(len(s)), "users": int(s["user_id"].nunique()), "cos_mean": float(s["cos0"].mean()),
             "overlap": float((s["cos0"] > 0).mean()), "same": float(w["same"].mean()), "chance": float(w["chance"].mean())}
        out.append(r)
        print("   %-9s %-11s %8d       %.3f               %5.1f%%                %5.1f%% (%5.1f%%)" % (
            b, g, r["pairs"], r["cos_mean"], 100 * r["overlap"], 100 * r["same"], 100 * r["chance"]))
json.dump(out, open(R + "/gap_similarity.json", "w"), ensure_ascii=False, indent=1)
print("saved gap_similarity.json")
