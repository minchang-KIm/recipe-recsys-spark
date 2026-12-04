#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""웹 데모(docs/)가 브라우저에서 계산한 값을 numpy로 따로 계산한 값과 비교하고, 화면 동작 몇 가지를 확인한다.

비교 항목 (예시 사용자 4명 + 임의 기록 1개)
  사용자 특성 11개, Decision Tree가 배정한 기법(가중·비가중), ALS 폴드인 요인, 세 기법의 상위 10개 추천,
  비슷한 사용자 5명과 유사도, 리뷰 어조 확률
화면 확인
  예시 냉장고에서 추천이 나오는지, '요리하고 평가'를 저장하면 기록이 늘고 냉장고 수량이 주는지, 콘솔 오류가 없는지

준비: pip install playwright numpy && python -m playwright install chromium
실행: python tests/check_demo.py            (docs/를 임시 웹 서버로 띄워 검사)
      CHROME=/usr/bin/google-chrome python tests/check_demo.py   (설치된 크롬 사용)
      DEMO_URL=https://minchang-kim.github.io/recipe-recsys-spark/ python tests/check_demo.py   (배포된 페이지 검사)
"""
import functools, http.server, json, math, os, re, sys, threading
from datetime import date
import numpy as np
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.environ.get("DEMO_DOCS", os.path.join(ROOT, "docs"))   # 다른 데이터로 만든 데모를 검사할 때 바꾼다
D = os.path.join(DOCS, "data")
J = lambda f: json.load(open(os.path.join(D, f), encoding="utf-8"))

# ---------------------------------------------------------------- 데이터 (브라우저와 같은 파일)
meta, R, cb, users, lr, presets = J("meta.json"), J("recipes.json"), J("cb.json"), J("users.json"), J("review_lr.json"), J("presets.json")
k = meta["als"]["rank"]; alpha = meta["als"]["alpha"]; reg = meta["als"]["reg"]
n = len(R["id"])
Y = np.fromfile(os.path.join(D, "item_factors.bin"), dtype="<f4").reshape(n, k).astype(np.float64)
Un = np.fromfile(os.path.join(D, "users.bin"), dtype="<f4").reshape(len(users["id"]), k).astype(np.float64)
YtY = np.array(meta["als"]["YtY"], dtype=np.float64)
idf = np.array(cb["idf"], dtype=np.float64)
cnt = np.array(R["cnt"], dtype=np.float64)
cl = np.array(R["cl"])
# 레시피 벡터: 재료·태그 유무 x IDF, 길이 1로 정규화
tw = [idf[t] / (np.linalg.norm(idf[t]) or 1.0) for t in (np.array(L, dtype=int) for L in R["t"])]
V = len(idf)


def ref(hist):
    """numpy 기준 계산"""
    liked = [h["r"] for h in hist if h["rating"] >= 4]
    f = dict.fromkeys(["n_train", "n_pos", "mean_rating", "avg_log_pop", "span_days", "mean_review_len",
                       "n_terms", "conc", "n_topics", "topic_entropy", "top_topic_share"], 0.0)
    if hist:
        rated = [h["rating"] for h in hist if h["rating"] > 0]
        ds = [date.fromisoformat(h["date"]) for h in hist]
        f.update(n_train=len(hist), n_pos=len(liked), mean_rating=float(np.mean(rated)) if rated else 0.0,
                 avg_log_pop=float(np.mean(np.log1p(cnt[[h["r"] for h in hist]]))), span_days=(max(ds) - min(ds)).days,
                 mean_review_len=float(np.mean([len(h.get("review") or "") for h in hist])))
    prof = np.zeros(V)
    for j in liked:
        np.add.at(prof, np.array(R["t"][j], dtype=int), tw[j])
    w = prof[prof > 0]
    f["n_terms"] = int(len(w)); f["conc"] = float((w ** 2).sum() / w.sum() ** 2) if len(w) else 0.0
    c = cl[liked]; c = c[c >= 0]
    if len(c):
        p = np.bincount(c) / len(c); p = p[p > 0]
        f.update(n_topics=int(len(p)), topic_entropy=float(-(p * np.log(p)).sum()), top_topic_share=float(p.max()))
    # 콘텐츠 기반: 프로필 상위 topt개 항목만으로 점수
    order = sorted(np.nonzero(prof)[0], key=lambda t: (-prof[t], t))[: meta["cb"]["topt"]]
    keep = np.zeros(V); keep[order] = prof[order]
    s_cb = np.array([keep[np.array(R["t"][j], dtype=int)] @ tw[j] if R["t"][j] else 0.0 for j in range(n)])
    # 협업 필터링: Spark implicit ALS의 사용자 갱신식으로 요인을 푼다
    x = None
    if liked:
        Yl = Y[liked]
        A = YtY + alpha * Yl.T @ Yl + reg * len(liked) * np.eye(k)
        x = np.linalg.solve(A, (1 + alpha) * Yl.sum(axis=0))
    s_als = Y @ x if x is not None else np.zeros(n)
    scores = {"pop": np.array(R["pos"], dtype=np.float64), "cb": s_cb, "als": s_als}
    seen = {h["r"] for h in hist}
    nb = None
    if x is not None and np.linalg.norm(x) > 1e-9:
        sims = Un @ (x / np.linalg.norm(x))
        nb = {"top": list(np.argsort(-sims, kind="stable")[:5]), "sims": sims}
    return dict(f=f, liked=liked, x=x, scores=scores, seen=seen, nb=nb)


def walk(node, f):
    while "leaf" not in node:
        node = node["l"] if f[node["f"]] <= node["t"] else node["r"]
    return node["leaf"]


def tone(text):
    uni = [w for w in re.split(r"[^a-z]+", (text or "").lower()) if len(w) >= 2]
    toks = uni + [a + " " + b for a, b in zip(uni, uni[1:])]
    ws = [lr["w"][t] for t in toks if t in lr["w"]]
    return None if not ws else 1 / (1 + math.exp(-(lr["b"] + sum(ws))))


def same_top(js_top, s, seen, label, tol=2e-5):
    """상위 10개 비교. 점수가 tol 안으로 같은 레시피끼리는 순서가 바뀌어도 통과."""
    cand = np.array([j for j in range(n) if j not in seen])
    order = cand[np.lexsort((cand, -s[cand]))][:10]
    if list(order) == list(js_top):
        return True
    tenth = s[order[-1]]
    diff = set(order) ^ set(js_top)
    ok = all(abs(s[j] - tenth) <= tol * max(1.0, abs(tenth)) for j in diff) and \
        all(abs(s[a] - s[b]) <= tol * max(1.0, abs(s[a])) for a, b in zip(order, js_top) if a != b)
    if not ok:
        print("   불일치", label, "numpy", list(order), "browser", list(js_top))
    return ok


JS_STATE = """async (hist) => {
  const d = window.__demo, m = await import('./js/model.js');
  d.S.hist = hist.map(h => ({ ...h })); d.render();
  const c = d.compute();
  const cand = [...Array(d.M.n).keys()].filter(j => !c.F.seen.has(j));
  const rk = m.rankCandidates(cand, c.scores);
  const tw = m.walkTree(d.META.tree_w, c.F.f).leaf, tu = m.walkTree(d.META.tree, c.F.f).leaf;
  return { f: c.F.f, liked: c.F.liked, x: c.x ? Array.from(c.x) : null, tw, tu,
           top: Object.fromEntries(m.METHODS.map(k => [k, rk[k].ord.slice(0, 10)])),
           nb: c.nb ? { top: c.nb.top, sims: c.nb.top.map(i => c.nb.sims[i]) } : null,
           tone: hist.map(h => m.reviewTone(h.review, d.LR || null)) };
}"""


def main():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=DOCS)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # DEMO_URL을 주면 배포된 페이지를 검사한다(기준 계산은 로컬 docs/data로 하므로 같은 커밋이어야 한다)
    url = os.environ.get("DEMO_URL") or "http://127.0.0.1:%d/index.html" % srv.server_address[1]
    print("검사 주소:", url)
    cases = [(p["name"], p["h"]) for p in presets]
    r5 = [5, n // 100, n // 17, n // 5, n // 2]
    cases.append(("임의 기록", [
        {"r": r5[0], "rating": 5, "date": "2026-01-03", "review": "Delicious and easy, my family loved it!", "src": "rate"},
        {"r": r5[1], "rating": 2, "date": "2026-02-10", "review": "Way too salty. Sorry, not good.", "src": "cook"},
        {"r": r5[2], "rating": 4, "date": "2026-03-01", "review": "", "src": "rate"},
        {"r": r5[3], "rating": 0, "date": "2026-03-05", "review": "I added more garlic", "src": "rate"},
        {"r": r5[4], "rating": 5, "date": "2026-04-20", "review": "Great weeknight dinner", "src": "cook"}]))
    fails = 0
    errors = []
    with sync_playwright() as p:
        kw = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
        b = p.chromium.launch(args=["--no-sandbox"], **kw)
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(url)
        pg.wait_for_function('document.querySelector("#loading").classList.contains("hide")', timeout=120000)
        pg.evaluate("async () => { window.__demo.LR = await fetch('data/review_lr.json').then(r => r.json()); }")
        for name, hist in cases:
            js = pg.evaluate(JS_STATE, hist)
            rf = ref(hist)
            ok = True
            for key, v in rf["f"].items():
                if not math.isclose(js["f"][key], v, rel_tol=1e-5, abs_tol=1e-6):
                    print("   특성 불일치", key, js["f"][key], v); ok = False
            ok &= js["liked"] == rf["liked"]
            ok &= js["tw"] == walk(meta["tree_w"], rf["f"]) and js["tu"] == walk(meta["tree"], rf["f"])
            if rf["x"] is None:
                ok &= js["x"] is None
            else:
                dx = float(np.abs(np.array(js["x"]) - rf["x"]).max()); ok &= dx < 1e-9
            for m in ("pop", "cb", "als"):
                if m != "pop" and not rf["liked"]:
                    continue
                ok &= same_top(js["top"][m], rf["scores"][m], rf["seen"], name + "/" + m)
            if rf["nb"] is not None:
                js_s = np.array(js["nb"]["sims"]); rf_s = rf["nb"]["sims"][rf["nb"]["top"]]
                ok &= bool(np.allclose(js_s, rf_s, atol=1e-5))
            for h, t in zip(hist, js["tone"]):
                rt = tone(h["review"])
                ok &= (t is None and rt is None) or (t is not None and rt is not None and abs(t - rt) < 1e-9)
            print("%s  %-24s 평가 %2d건  배정 %-3s/%-3s  요인 %s" % ("통과" if ok else "실패", name, len(hist), js["tw"], js["tu"],
                  "-" if rf["x"] is None else "최대 차이 %.1e" % float(np.abs(np.array(js["x"]) - rf["x"]).max())))
            fails += 0 if ok else 1

        # 화면 동작: 예시 냉장고 → 첫 추천을 요리하고 평가
        pg.evaluate("() => { const d = window.__demo; d.S.hist = []; localStorage.clear(); }")
        pg.click("#fridge-example")
        pg.wait_for_selector("#recs li.rec")
        n_rec = pg.locator("#recs li.rec").count()
        before = pg.evaluate("() => ({ ...window.__demo.S.fridge })")
        pg.click("#recs li.rec >> nth=0 >> [data-cook]")
        pg.wait_for_selector("#dlg[open]")
        plan = pg.evaluate("() => Array.from(document.querySelectorAll('#dlg-use input[data-use]')).map(i => [i.dataset.use, +i.value])")
        pg.fill("#dlg-review", "Delicious and easy, my family loved it!")
        pg.click("#dlg-ok")
        pg.wait_for_function("window.__demo.S.hist.length === 1")
        after = pg.evaluate("() => ({ ...window.__demo.S.fridge })")
        dec = all(round(before.get(i, 0) - after.get(i, 0), 6) == round(min(a, before.get(i, 0)), 6) for i, a in plan)
        ui_ok = 1 <= n_rec <= 10 and len(plan) > 0 and dec and not errors
        print("%s  화면: 추천 %d개, 요리에 쓴 식재료 %d종 수량 감소 %s, 콘솔 오류 %d건" % ("통과" if ui_ok else "실패", n_rec, len(plan),
              "확인" if dec else "불일치", len(errors)))
        for e in errors[:5]:
            print("   ", e)
        fails += 0 if ui_ok else 1
        b.close()
    srv.shutdown()
    print("결과: 실패 %d건" % fails)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
