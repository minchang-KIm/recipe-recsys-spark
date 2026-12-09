#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""웹 데모(docs/)가 브라우저에서 계산한 값을 numpy로 따로 계산한 값과 비교하고, 화면 동작을 확인한다.

비교 항목 (발표용 예시 사용자 세 시점 + 임의 기록)
  다음 평가까지의 간격을 넣은 트리가 고른 기법, ALS 폴드인 요인, 냉장고로 만들 수 있는 후보와 세 기법의 상위 8개,
  비슷한 사람 6명(같이 좋아한 요리 + ALS 코사인), 콘텐츠 기반의 겹치는 재료
화면 확인
  처음 화면이 인기 기반인지, 별점을 주면 콘텐츠 기반으로 바뀌는지, '안 먹어요'로 숨긴 요리가 목록에서 빠지고
  되돌릴 수 있는지, 평가 6건 예시에서 협업 필터링과 가장 가까운 사람이 보이는지, '1,130일 이상 뒤'를 누르면 인기 기반이 되는지,
  콘솔 오류가 없는지

준비: pip install playwright numpy && python -m playwright install chromium
실행: python tests/check_demo.py            (docs/를 임시 웹 서버로 띄워 검사)
      DEMO_URL=https://minchang-kim.github.io/recipe-recsys-spark/ python tests/check_demo.py   (배포된 페이지 검사)
      DEMO_DOCS=<docs 폴더> DEMO_SAMPLE=1 python tests/check_demo.py   (다른 데이터로 만든 데모: 발표용 예시의 기법 이름 확인은 빼고
                                                                    브라우저 계산과 numpy 계산의 비교, 화면 동작만 확인)
"""
import functools, http.server, json, math, os, sys, threading
from datetime import date, timedelta
import numpy as np
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRICT = not os.environ.get("DEMO_SAMPLE")   # 발표용 예시(전체 데이터)에서만 기대하는 기법 이름을 확인한다
expect = lambda got, want: (not STRICT) or got == want
DOCS = os.environ.get("DEMO_DOCS", os.path.join(ROOT, "docs"))
D = os.path.join(DOCS, "data")
J = lambda f: json.load(open(os.path.join(D, f), encoding="utf-8"))

meta, R, cb, ing, items, people, presets = J("meta.json"), J("recipes.json"), J("cb.json"), J("ingredients.json"), J("items.json"), J("people.json"), J("presets.json")
k = meta["als"]["rank"]; alpha = meta["als"]["alpha"]; reg = meta["als"]["reg"]
n = len(R["id"])
Y = np.fromfile(os.path.join(D, "item_factors.bin"), dtype="<f4").reshape(n, k).astype(np.float64)
PU = np.fromfile(os.path.join(D, "people.bin"), dtype="<f4").reshape(len(people["p"]), k).astype(np.float64)
XY = np.array(people["xy"], dtype=np.float64).reshape(-1, 2)
NEAR, PLACE_K = 300, 10                                    # docs/js/model.js와 같은 값
YtY = np.array(meta["als"]["YtY"], dtype=np.float64)
idf = np.array(cb["idf"], dtype=np.float64)
pos = np.array(R["pos"], dtype=np.float64)
tw = [idf[t] / (np.linalg.norm(idf[t]) or 1.0) for t in (np.array(L, dtype=int) for L in R["t"])]
V = len(idf)
IT = items["list"]; staple = np.array([1 if it["staple"] else 0 for it in IT])
likers = {}
for i, L in enumerate(people["liked"]):
    for j in L:
        likers.setdefault(j, []).append(i)


def walk(node, x):
    while "leaf" not in node:
        node = node["l"] if x[node["f"]] <= node["t"] else node["r"]
    return node["leaf"]


def avail(fridge):
    # miss: 없는 재료 가짓수, miss_g: 하나만 없을 때 그 재료 번호
    have = np.array([1 if (it["id"] in fridge or it["staple"]) else 0 for it in IT])
    ok, st_only = [], []
    for L in ing["items"]:
        hv = [x for x in L if have[x]]
        ok.append(bool(hv)); st_only.append(bool(hv) and all(staple[x] for x in hv))
    miss = np.zeros(n, int); need = np.zeros(n, int); uses = np.zeros(n, bool); miss_g = np.full(n, -1)
    def rep(g):
        L = ing["items"][g]
        return next((x for x in L if not staple[x]), L[0])
    for j, L in enumerate(R["ing"]):
        gs = {g for g in L if not ok[g]}
        miss[j] = len(gs)
        need[j] = len({rep(g) for g in gs})
        if len(gs) == 1:
            miss_g[j] = next(iter(gs))
        uses[j] = any(ok[g] and not st_only[g] for g in L)
    return miss, uses, miss_g, need


def key_items(s, ranked, miss_g, skip, show=8, k=6):
    # 하나만 없는 요리를 채워 줄 식재료: 목록 위 show개에 새로 들어올 요리 수, 더 만들 수 있는 요리 수 순
    last = ranked[show - 1] if len(ranked) >= show else -1
    by = {}
    for j in range(n):
        if miss_g[j] < 0 or j in skip:
            continue
        for it in set(ing["items"][miss_g[j]]):
            if staple[it]:
                continue
            e = by.setdefault(it, [0, 0])
            e[0] += 1
            if last < 0 or s[j] > s[last] or (s[j] == s[last] and j < last):
                e[1] += 1
    return [it for it, _ in sorted(by.items(), key=lambda kv: (-kv[1][1], -kv[1][0], kv[0]))[:k]]


def ref(hist, now, fridge, hidden=(), want=(), view=None, more=False):
    liked = [h["r"] for h in hist if h["rating"] >= 4]
    gap = (date.fromisoformat(now) - max(date.fromisoformat(h["date"]) for h in hist)).days if hist else None
    method = walk(meta["tree_gap"], {"n_train": len(hist), "gap_days": gap}) if hist else "pop"
    prof = np.zeros(V)
    for j in liked:
        np.add.at(prof, np.array(R["t"][j], dtype=int), tw[j])
    order = sorted(np.nonzero(prof)[0], key=lambda t: (-prof[t], t))[: meta["cb"]["topt"]]
    keep = np.zeros(V); keep[order] = prof[order]
    s_cb = np.array([keep[np.array(R["t"][j], dtype=int)] @ tw[j] if R["t"][j] else 0.0 for j in range(n)])
    x = None
    if liked:
        Yl = Y[liked]
        A = YtY + alpha * Yl.T @ Yl + reg * len(liked) * np.eye(k)
        x = np.linalg.solve(A, (1 + alpha) * Yl.sum(axis=0))
    scores = {"pop": pos, "cb": s_cb, "als": Y @ x if x is not None else np.zeros(n)}
    miss, uses, miss_g, need = avail(set(fridge) | set(want))
    seen = {h["r"] for h in hist}
    # 기본: 재료를 모두 갖춘 요리. '1~2개 모자라도 보기'를 켜면 더 사야 할 식재료가 2개까지인 요리도 함께
    cand0 = np.array([j for j in range(n) if j not in seen and j not in hidden and miss[j] == 0 and uses[j]], dtype=int)
    cand = np.array([j for j in range(n) if j not in seen and j not in hidden and need[j] <= 2 and uses[j]], dtype=int) if more else cand0
    tops = {m: list(cand[np.lexsort((cand, -s[cand]))][:8]) for m, s in scores.items()}
    vm = view or method
    ranked = list(cand0[np.lexsort((cand0, -scores[vm][cand0]))])
    keys = key_items(scores[vm], ranked, miss_g, seen | set(hidden))
    ppl = me = None
    if x is not None and liked:
        # 비슷한 사람: ALS 요인 코사인 유사도 상위 NEAR명 가운데 (함께 좋아한 요리 가중합 + 코사인) 상위 6명
        cos = PU @ (x / np.linalg.norm(x))
        order = np.argsort(-cos, kind="stable")
        sh = np.zeros(len(cos))
        for j in liked:
            for i in likers.get(j, []):
                sh[i] += math.log(1 + 3000 / max(1.0, pos[j]))
        near = order[:NEAR]
        sc = sh[near] + cos[near]
        ppl = [int(near[t]) for t in np.lexsort((near, -sc))[:6]]
        # 지도에서 내 위치: 코사인 유사도 상위 PLACE_K명의 자리를 유사도로 가중 평균
        k10 = order[:PLACE_K]
        w = np.maximum(cos[k10], 0.01)
        me = (XY[k10] * w[:, None]).sum(axis=0) / w.sum() / 9999
    return dict(method=method, x=x, scores=scores, tops=tops, people=ppl, me=me, cand=cand, keys=keys, miss=miss)


def same_top(js_top, s, cand, label, tol=2e-5):
    order = list(cand[np.lexsort((cand, -s[cand]))][:8])
    if order == list(js_top):
        return True
    last = s[order[-1]]
    diff = set(order) ^ set(js_top)
    ok = all(abs(s[j] - last) <= tol * max(1.0, abs(last)) for j in diff) and \
        all(abs(s[a] - s[b]) <= tol * max(1.0, abs(s[a])) for a, b in zip(order, js_top) if a != b)
    if not ok:
        print("   불일치", label, "numpy", order, "browser", list(js_top))
    return ok


JS = """() => { const d = window.__demo, c = d.C;
  return { now: c.now, method: c.method, x: c.x ? Array.from(c.x) : null, n: c.F.n,
           top: { pop: c.ranks.pop.slice(0, 8), cb: c.ranks.cb.slice(0, 8), als: c.ranks.als.slice(0, 8) },
           people: c.people ? c.people.map(p => p.i) : null, me: c.pmap ? c.pmap.me : null, fridge: [...d.S.fridge], hist: d.S.hist, hidden: d.S.hidden,
           keys: c.keys.map(e => e.it), want: d.U.want, view: d.U.view, more: d.U.more }; }"""


def check(pg, label):
    st = pg.evaluate(JS)
    r = ref(st["hist"], st["now"], st["fridge"], set(st["hidden"]), st["want"], st["view"], st["more"])
    ok = st["method"] == r["method"]
    if not ok:
        print("   기법 불일치", st["method"], r["method"])
    if r["x"] is not None:
        d = float(np.max(np.abs(np.array(st["x"]) - r["x"])))
        ok &= d < 1e-6
    for m in ["pop", "cb", "als"]:
        if m != "pop" and r["x"] is None:
            continue
        ok &= same_top(st["top"][m], r["scores"][m], r["cand"], label + " " + m)
    if st["keys"] != [int(i) for i in r["keys"]]:
        print("   재료 추천 불일치", st["keys"], r["keys"]); ok = False
    if r["people"] is not None:
        same = st["people"] == [int(i) for i in r["people"]]
        if not same:
            print("   비슷한 사람 불일치", st["people"], r["people"])
        ok &= same
        dme = float(np.max(np.abs(np.array(st["me"]) - r["me"]))) if st["me"] else 1.0
        if dme > 1e-6:
            print("   지도 위치 불일치", st["me"], list(r["me"])); ok = False
    print(("  통과" if ok else "  실패"), label, "| 기법", st["method"], "| 기록", st["n"], "| 비교 시각", st["now"])
    return ok


def main():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=DOCS))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = os.environ.get("DEMO_URL") or "http://127.0.0.1:%d/index.html" % srv.server_address[1]
    print("검사 주소:", url)
    errors, fails = [], 0
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(url)
        pg.wait_for_function('document.querySelector("#loading").classList.contains("hide")', timeout=120000)

        # 1. 처음 화면: 발표용 예시 '기록 0건'
        print("1. 처음 화면")
        fails += not check(pg, "기록 0건")
        ok = pg.locator("#method").get_attribute("class") == "method m-pop" and (not STRICT or pg.locator(".rec").count() == 8)
        print(("  통과" if ok else "  실패"), "처음 화면은 인기 기반, 추천", pg.locator(".rec").count(), "개")
        fails += not ok

        # 1-1. 기본 목록은 지금 재료로 다 만들 수 있는 요리만. 재료를 고르면 그 재료까지 있는 요리로 순위가 바뀐다
        print("1-1. 이 재료가 있으면")
        base = [x.get_attribute("data-j") for x in pg.locator(".rec").all()]
        ok = pg.locator(".rec .ing.miss").count() == 0 and pg.locator(".wchip").count() > 0
        print(("  통과" if ok else "  실패"), "없는 재료가 있는 요리는 기본 목록에 없음, 재료 추천", pg.locator(".wchip").count(), "개")
        fails += not ok
        first_key = pg.evaluate("() => window.__demo.C.keys[0]")
        pg.locator(".wchip").first.click()
        pg.wait_for_timeout(400)
        st = pg.evaluate(JS)
        ok = st["want"] == [items["list"][first_key["it"]]["id"]] and check(pg, "재료를 고른 뒤")
        ok &= (pg.locator(".rec .ing.buy").count() > 0) == (first_key["top"] > 0)
        ok &= items["list"][first_key["it"]]["ko"].split("(")[0].strip() in pg.locator("#recs-title").inner_text()
        print(("  통과" if ok else "  실패"), "고른 재료:", items["list"][first_key["it"]]["ko"], "| 새로 들어온 요리", first_key["top"], "개")
        fails += not ok
        pg.locator(".wchip.on").first.click()
        pg.wait_for_timeout(400)
        ok = pg.evaluate(JS)["want"] == [] and [x.get_attribute("data-j") for x in pg.locator(".rec").all()] == base
        print(("  통과" if ok else "  실패"), "고른 재료를 빼면 처음 목록으로 돌아감")
        fails += not ok

        # 1-2. '재료 1~2개 모자라도 보기': 켜면 더 사야 할 식재료가 2개까지인 요리도 같은 점수로 들어오고, 끄면 돌아온다
        print("1-2. 재료 1~2개 모자라도 보기")
        pg.locator("#more").click()
        pg.wait_for_timeout(400)
        ok = check(pg, "모자라도 보기")
        badges = [int(t.split("개")[0]) for t in pg.locator(".rec .meta .short").all_inner_texts()]
        ok &= pg.evaluate(JS)["more"] is True and len(badges) > 0 and max(badges) <= 2 and min(badges) >= 1
        print(("  통과" if ok else "  실패"), "모자란 요리 포함:", len(badges), "개 (최대", max(badges) if badges else 0, "개 모자람)")
        fails += not ok
        pg.locator("#more").click()
        pg.wait_for_timeout(400)
        ok = pg.evaluate(JS)["more"] is False and [x.get_attribute("data-j") for x in pg.locator(".rec").all()] == base \
            and pg.locator(".rec .meta .short").count() == 0
        print(("  통과" if ok else "  실패"), "끄면 다 있는 요리만 남음")
        fails += not ok

        # 2. 두 번째 요리에 별점 5점
        print("2. 별점 주기")
        name = pg.locator(".rec").nth(1).locator(".name").inner_text()
        pg.locator(".rec").nth(1).locator(".cook").click()
        pg.locator(".rec").nth(1).locator(".star").nth(4).click()
        pg.wait_for_timeout(300)
        st = pg.evaluate(JS)
        ok = st["n"] == 1 and expect(st["method"], "cb") and (not STRICT or "콘텐츠 기반" in pg.locator("#toast").inner_text())
        print(("  통과" if ok else "  실패"), "별점 저장:", name, "->", st["method"])
        fails += not ok
        fails += not check(pg, "별점 준 뒤")
        # 1위 후보의 콘텐츠 기반 점수가 0보다 크면 겹치는 재료·태그가, 0이면 '겹치는 재료가 없어요'가 보여야 한다
        top_cb = pg.evaluate("() => { const c = window.__demo.C; return c.ranks.cb.length ? c.scores.cb[c.ranks.cb[0]] : 0; }")
        nt = pg.locator(".flow .term").count()
        ok = st["method"] != "cb" or (nt > 0 if top_cb > 0 else "겹치는 재료가 없어요" in pg.locator(".why-title").first.inner_text())
        print(("  통과" if ok else "  실패"), "콘텐츠 기반 근거 화면의 겹치는 재료·태그 %d개 (1위 점수 %.4f)" % (nt, top_cb))
        fails += not ok

        # 2-1. 표를 누르면 표의 근거가 된 실험 결과가 뜬다 (내 칸에 해당하는 묶음이 표시되고 값은 meta.json과 같다)
        print("2-1. 표의 실험 결과")
        pg.locator(".g-cell.me").click()
        pg.wait_for_timeout(300)
        X = meta["gap_cross"]
        on = pg.locator("#ev .eg.on")
        ok = pg.locator("#ev").is_visible() and pg.locator("#ev .eg").count() == len(X) and on.count() == 1
        if ok:
            g = next(g for g in X if g["b"] == "1~2건" and g["gap"] == "같은 날") if STRICT else None
            vals = on.locator(".ev-v").all_inner_texts()
            ok &= g is None or vals == ["%.3f" % g[m] for m in ["pop", "cb", "als"]]
            ok &= pg.locator("#ev .cv-row").count() >= 3 and pg.locator("#ev .rule").count() >= 2
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(200)
        ok &= not pg.locator("#ev").is_visible()
        pg.locator(".g-ev").click()
        pg.wait_for_timeout(200)
        ok &= pg.locator("#ev").is_visible() and pg.locator("#ev .eg.on").count() == 0
        pg.mouse.click(5, 5)
        pg.wait_for_timeout(200)
        ok &= not pg.locator("#ev").is_visible()
        print(("  통과" if ok else "  실패"), "표를 누르면 실험 결과 창이 열리고 닫힘")
        fails += not ok

        # 3. 안 먹어요
        print("3. 안 먹어요")
        first = pg.locator(".rec").first.get_attribute("data-j")
        pg.locator(".rec").first.locator(".nope").click()
        pg.wait_for_timeout(500)
        st = pg.evaluate(JS)
        ok = int(first) in st["hidden"] and pg.locator(f'.rec[data-j="{first}"]').count() == 0 and pg.locator(".rec").count() == 8
        fails += not check(pg, "숨긴 뒤")
        pg.locator("#toast [data-undo]").click()
        pg.wait_for_timeout(300)
        ok &= pg.locator(f'.rec[data-j="{first}"]').count() == 1
        print(("  통과" if ok else "  실패"), "숨기기와 되돌리기")
        fails += not ok

        # 4. 평가 6건 예시: 협업 필터링과 비슷한 사람
        print("4. 평가 6건, 7일 뒤")
        pg.locator("#preset-btn").click()
        pg.locator('[data-preset="month"]').click()
        pg.wait_for_timeout(400)
        fails += not check(pg, "평가 6건 7일 뒤")
        st = pg.evaluate(JS)
        top = people["p"][st["people"][0]][0] if st["people"] else None
        if st["method"] != "als":
            pg.locator('#why-tabs [data-view="als"]').click(); pg.wait_for_timeout(300)
        ok = expect(st["method"], "als") and pg.locator(".person .p-head b").inner_text() == top
        print(("  통과" if ok else "  실패"), "가장 가까운 사람:", top)
        fails += not ok
        # 4-1. 사람 지도: 가장 가까운 사람의 점에 마우스를 올리면 렌즈가 켜지고 그 사람 이름이 뜬다
        box = pg.locator("#pmap").bounding_box()
        i0 = st["people"][0]
        px, py = people["xy"][2 * i0] / 9999, people["xy"][2 * i0 + 1] / 9999
        pg.mouse.move(box["x"] + 16 + (box["width"] - 32) * px, box["y"] + 16 + (box["height"] - 32) * py)
        pg.wait_for_timeout(600)
        tip = pg.locator(".pmap-tip")
        txt = tip.inner_text().strip() if tip.is_visible() else ""
        ok = box["width"] > 200 and box["height"] > 200 and txt.startswith(people["p"][i0][0])
        print(("  통과" if ok else "  실패"), "사람 지도와 마우스 렌즈:", txt or "-")
        fails += not ok
        pg.mouse.move(2, 998)

        # 5. 1,130일 이상 뒤로 바꾸면 인기 기반
        print("5. 다시 온 날 바꾸기")
        pg.locator('[data-visit="1461"]').click()
        pg.wait_for_timeout(300)
        fails += not check(pg, "1,130일 이상 뒤")
        ok = expect(pg.evaluate(JS)["method"], "pop")
        pg.locator('[data-visit="0"]').click()
        pg.wait_for_timeout(300)
        fails += not check(pg, "같은 날")
        ok &= expect(pg.evaluate(JS)["method"], "cb")
        print(("  통과" if ok else "  실패"), "1,130일 이상 뒤 -> 인기 기반, 같은 날(6건) -> 콘텐츠 기반")
        fails += not ok

        # 5-1. 마우스를 올려 둔 채로도 고른 '다시 온 날' 글자가 보인다 (배경과 글자색이 달라야 함)
        pg.locator('[data-visit="1461"]').click()
        pg.wait_for_timeout(300)
        bg, fg = pg.evaluate("() => { const s = getComputedStyle(document.querySelector('.g-row.on')); return [s.backgroundColor, s.color]; }")
        ok = bg != fg
        print(("  통과" if ok else "  실패"), "고른 칸 위에 마우스를 둬도 글자가 보임", bg, fg)
        fails += not ok

        # 5-2. 숨긴 요리는 예시 사용자를 바꿔도 어디에도 다시 나오지 않는다
        print("5-2. 숨긴 요리 유지")
        top = pg.locator(".rec").first.get_attribute("data-j")
        name = pg.locator(".rec").first.locator(".name").inner_text().strip()
        pg.locator(".rec").first.locator(".nope").click()
        pg.wait_for_timeout(400)
        pg.locator("#preset-btn").click()
        pg.locator('[data-preset="cooked"]').click()
        pg.wait_for_timeout(500)
        st = pg.evaluate(JS)
        ok = int(top) in st["hidden"] and pg.locator(f'.rec[data-j="{top}"]').count() == 0 \
            and name not in pg.locator(".col-why").inner_text()
        fails += not check(pg, "예시 바꾼 뒤")
        print(("  통과" if ok else "  실패"), "기록이 있는 예시로 바꿔도 숨긴 요리 유지:", name)
        fails += not ok
        # '기록 0건'은 아무것도 숨기기 전이므로 숨긴 요리를 비운다 (발표 전에 다시 고르면 처음 상태로 돌아감)
        pg.locator("#preset-btn").click()
        pg.locator('[data-preset="day1"]').click()
        pg.wait_for_timeout(500)
        ok = pg.evaluate(JS)["hidden"] == [] and pg.locator(f'.rec[data-j="{top}"]').count() == 1
        print(("  통과" if ok else "  실패"), "'기록 0건'을 고르면 숨긴 요리 없음")
        fails += not ok

        # 6. 임의 기록 (같은 날 평가 12건 -> 협업, 20건 -> 인기)
        print("6. 임의 기록")
        for cnt, want in [(12, "als"), (20, "pop")]:
            js = [n // (i + 3) for i in range(cnt)]
            pg.evaluate("(h) => { const d = window.__demo; d.S.hist = h; d.S.visit = 0; d.render(); }",
                        [{"r": int(j), "rating": 5 if i % 3 else 3, "date": "2026-11-01"} for i, j in enumerate(js)])
            ok = check(pg, "같은 날 %d건" % cnt) and expect(pg.evaluate(JS)["method"], want)
            fails += not ok
        b.close()
    srv.shutdown()
    if errors:
        print("콘솔 오류:", errors[:5]); fails += 1
    print("결과:", "모두 통과" if not fails else "실패 %d건" % fails)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
