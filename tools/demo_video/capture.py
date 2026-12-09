"""새 웹 데모를 발표 시연 순서대로 조작하면서 Chrome 화면 전송(screencast) 프레임을 받아 장면별로 저장한다.
사용: python3 capture.py URL OUTDIR [장면이름 ...]
"""
import base64, json, os, shutil, sys, time
from playwright.sync_api import sync_playwright

URL, OUT = sys.argv[1], sys.argv[2]
ONLY = set(sys.argv[3:])
W, H, BAR = 1920, 1080, 92
os.makedirs(OUT, exist_ok=True)

OVERLAY_JS = r"""
(() => {
  if (document.getElementById('cap-bar')) return;
  const st = document.createElement('style');
  st.textContent = `
    #cap-bar { position: fixed; inset: auto 0 0 0; height: %(BAR)dpx; margin: 0; border: 0; padding: 0 3rem; width: 100%%; max-width: none;
      background: #1e2a32; color: #fff; display: flex; align-items: center; justify-content: center; text-align: center;
      font: 600 29px/1.35 'Pretendard Variable', Pretendard, sans-serif; letter-spacing: -0.01em; overflow: visible; }
    #cap-bar span { transition: opacity .25s ease; }
    #cap-cur { position: fixed; left: 0; top: 0; width: 34px; height: 34px; margin: 0; padding: 0; border: 0; background: transparent;
      overflow: visible; pointer-events: none; inset: auto; transform: translate(-100px, -100px); }
    .cap-ring { position: fixed; width: 44px; height: 44px; margin: -22px 0 0 -22px; border-radius: 50%%; border: 4px solid #e0413a;
      pointer-events: none; animation: capring .55s ease-out forwards; z-index: 2147483647; }
    @keyframes capring { from { transform: scale(.35); opacity: 1; } to { transform: scale(1.35); opacity: 0; } }
    .col-fridge, .col-why, .fridge { max-height: calc(100vh - 1.6rem - %(BAR)dpx) !important; }
    .layout { padding-bottom: %(BAR)dpx; }
    .toast { bottom: %(TB)dpx !important; }
    .ev { padding-bottom: calc(1.2rem + %(BAR)dpx) !important; }
    .ev-box { max-height: calc(100vh - 2.4rem - %(BAR)dpx) !important; }
    html { scrollbar-width: none; }
  `;
  document.head.appendChild(st);
  const bar = document.createElement('div'); bar.id = 'cap-bar'; bar.setAttribute('popover', 'manual'); bar.innerHTML = '<span></span>';
  const cur = document.createElement('div'); cur.id = 'cap-cur'; cur.setAttribute('popover', 'manual');
  cur.innerHTML = '<svg width="34" height="34" viewBox="0 0 24 24"><path d="M4 2.5 L4 19.5 L8.6 15.4 L11.5 21.8 L14.4 20.5 L11.6 14.2 L17.8 14.2 Z" fill="#1e2a32" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  document.body.append(bar, cur);
  bar.showPopover(); cur.showPopover();
  window.addEventListener('mousemove', e => { cur.style.transform = `translate(${e.clientX - 5}px, ${e.clientY - 3}px)`; }, true);
  window.addEventListener('mousedown', e => {
    const r = document.createElement('div'); r.className = 'cap-ring'; r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
    r.setAttribute('popover', 'manual'); r.style.inset = 'auto'; r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
    document.body.appendChild(r); r.showPopover(); setTimeout(() => r.remove(), 600);
  }, true);
  window.__cap = (t) => { const s = bar.querySelector('span'); s.style.opacity = 0; setTimeout(() => { s.textContent = t; s.style.opacity = 1; }, 220); };
  window.__raise = () => { for (const el of [bar, cur]) { el.hidePopover(); el.showPopover(); } };
  window.__ripple = (x, y) => window.dispatchEvent(new MouseEvent('mousedown', { clientX: x, clientY: y }));
})();
""" % {'BAR': BAR, 'TB': BAR + 18}

def run():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--hide-scrollbars'])
        ctx = b.new_context(viewport={'width': W, 'height': H}, device_scale_factor=1, locale='ko-KR')
        pg = ctx.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        ready = 'document.querySelector("#loading").classList.contains("hide")'
        pg.goto(URL); pg.wait_for_function(ready, timeout=180000)
        pg.evaluate('() => localStorage.clear()'); pg.reload(); pg.wait_for_function(ready, timeout=180000)
        pg.evaluate('document.fonts.ready'); pg.wait_for_timeout(800)
        pg.evaluate(OVERLAY_JS)
        cdp = ctx.new_cdp_session(pg)
        state = {'frames': [], 'on': False, 'dir': None}

        def on_frame(params):
            try:
                cdp.send('Page.screencastFrameAck', {'sessionId': params['sessionId']})
            except Exception:
                pass
            if not state['on']:
                return
            fn = os.path.join(state['dir'], 'f%05d.jpg' % len(state['frames']))
            with open(fn, 'wb') as f:
                f.write(base64.b64decode(params['data']))
            state['frames'].append((params['metadata']['timestamp'], fn))
        cdp.on('Page.screencastFrame', on_frame)

        CUR = [1000.0, 620.0]
        def wait(ms): pg.wait_for_timeout(ms)
        def cap(t, hold=0):
            pg.evaluate('t => window.__cap(t)', t); wait(300 + hold)
        def move(x, y, dur=0.75):
            x0, y0 = CUR; n = max(10, int(dur * 50))
            for i in range(1, n + 1):
                t = i / n; e = t * t * (3 - 2 * t)
                pg.mouse.move(x0 + (x - x0) * e, y0 + (y - y0) * e); wait(int(1000 * dur / n))
            CUR[:] = [x, y]
        def to(sel, nth=0, dx=0.5, dy=0.5, dur=0.75):
            bb = pg.locator(sel).nth(nth).bounding_box(); move(bb['x'] + bb['width'] * dx, bb['y'] + bb['height'] * dy, dur)
        def click(sel, nth=0, dur=0.75):
            to(sel, nth, dur=dur); wait(180); pg.mouse.click(*CUR); wait(250)
        def rail(sel, target, offset=12, ms=1000):
            y = pg.evaluate('([s, t, o]) => { const r = document.querySelector(s); return r.scrollTop + document.querySelector(t).getBoundingClientRect().top - r.getBoundingClientRect().top - o; }', [sel, target, offset])
            pg.evaluate('([s, y]) => document.querySelector(s).scrollTo({ top: y, behavior: "smooth" })', [sel, y]); wait(ms)
        def setup(preset='day1'):
            if preset is None:
                pg.evaluate("document.querySelector('#toast').classList.remove('show')"); pg.evaluate('window.__cap("")'); wait(700); return
            pg.evaluate("""k => { const d = window.__demo; d.applyPreset(d.PRESETS.find(p => p.key === k));
              document.querySelector('#toast').classList.remove('show');
              document.querySelector('.col-why').scrollTop = 0; document.querySelector('#have').scrollTop = 0; window.scrollTo(0, 0); }""", preset)
            pg.evaluate('window.__cap("")'); pg.mouse.move(*CUR); wait(900)

        def scene(name, fn, **kw):
            if ONLY and name not in ONLY:
                return
            d = os.path.join(OUT, name); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
            setup(**kw)
            state.update(frames=[], dir=d, on=True)
            cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 92, 'maxWidth': W, 'maxHeight': H, 'everyNthFrame': 1})
            wait(400)
            t0 = time.time()
            fn()
            wait(200)
            t1 = time.time()
            cdp.send('Page.stopScreencast'); wait(300)
            state['on'] = False
            json.dump({'t0': t0, 't1': t1, 'frames': state['frames']}, open(os.path.join(d, 'frames.json'), 'w'))
            print('%-8s %5.1f s  frames %d' % (name, t1 - t0, len(state['frames'])), flush=True)

        # ---------------------------------------------------------------- 장면
        def s_first():
            cap('기록이 없을 때는 4점 이상 준 사람이 많은 요리부터 보여 줍니다.', 600)
            to('.m-pill', 0, dur=0.9); wait(1000); to('.g-cell.me', 0, dur=0.7); wait(1100)
            to('.why-title', 0, dx=0.3, dur=0.9); wait(1400)
            cap('목록에는 지금 냉장고 재료로 다 만들 수 있는 요리만 나옵니다.')
            to('#have .tile', 3, dur=0.9); wait(800); to('.rec .ings', 0, dx=0.35, dur=0.9); wait(1800)

        def s_hide():
            cap('팬 코팅제는 요리가 아니니 안 먹어요를 누릅니다. 숨긴 요리는 어디에도 다시 나오지 않습니다.', 300)
            click('.rec .nope', 3, dur=0.9); wait(1300)
            to('#hidden-btn', 0, dur=0.8); wait(1500)

        def s_want():
            cap('재료 하나를 고르면, 그 재료까지 있을 때 만들 수 있는 요리로 순위가 바뀝니다.', 300)
            to('.w-lab', 0, dur=0.9); wait(700)
            click('.wchip', 0, dur=0.7); wait(900)
            to('#recs-title', 0, dx=0.3, dur=0.8); wait(900)
            to('.rec .ing.buy', 0, dur=0.8); wait(1700)
            cap('다시 누르면 빠집니다.')
            click('.wchip.on', 0, dur=0.8); wait(1200)

        def s_more():
            cap('재료가 1~2개 모자란 요리도 함께 보려면 이 버튼을 켭니다.', 300)
            click('#more', 0, dur=0.9); wait(1400)
            to('.rec .meta .short', 0, dur=0.8); wait(800)
            to('.rec .ing.miss', 0, dur=0.8); wait(1000)
            cap('모자란 재료는 빨간색으로 표시되고, 카드마다 4점 이상 준 사람 수가 나옵니다.')
            to('.rec .meta .likes', 0, dur=0.8); wait(2000)
            cap('다시 누르면 지금 만들 수 있는 요리만 남습니다.')
            click('#more', 0, dur=0.8); wait(1400)

        def s_cook():
            cap('Easy Stove Top Macaroni Cheese를 만들고 별 다섯 개를 줍니다.', 300)
            click('.rec .cook', 0, dur=0.9); wait(500)
            click('.rec .rate .star', 4, dur=0.6); wait(1400)
            cap('표의 내 칸이 같은 날, 1~3건으로 옮겨 가고 콘텐츠 기반이 재료가 겹치는 요리를 올립니다.')
            to('.g-cell.me', 0, dur=0.9); wait(1200); to('.flow-terms .term', 0, dur=0.9); wait(1400)
            to('.rec .name', 0, dx=0.3, dur=0.9); wait(1500)

        def s_evidence():
            cap('표를 누르면 이 표의 근거가 된 실험 결과가 나옵니다.', 300)
            click('.g-cell.me', 0, dur=0.9); wait(1300)
            to('#ev .eg.on', 0, dx=0.5, dy=0.62, dur=0.9); wait(600)
            cap('평가 1~2건이고 같은 날 다시 평가한 사용자에게는 콘텐츠 기반이 세 배 넘게 정확했습니다.')
            wait(2600)
            to('#ev .cv-row.me', 0, dx=0.55, dur=0.9); wait(600)
            cap('이 표대로 고르면 모두에게 인기 기반을 쓸 때보다 10.9% 더 정확했습니다.')
            wait(2400)
            click('#ev .ev-x', 0, dur=0.8); wait(800)

        def mepos():
            me = pg.evaluate("() => window.__demo.C.pmap.me"); bb = pg.locator('#pmap').bounding_box()
            return bb['x'] + 16 + (bb['width'] - 32) * me[0], bb['y'] + 16 + (bb['height'] - 32) * me[1]

        def s_month():
            cap('평가 6건, 7일 뒤의 기록을 불러옵니다.', 300)
            click('#preset-btn', 0, dur=0.9); wait(500); click('[data-preset=month]', 0, dur=0.7); wait(1600)
            cap('협업 필터링 화면에는 6,000명 지도에 내 위치(빨간 점)와 입맛이 비슷한 6명이 나타납니다.')
            to('.g-cell.me', 0, dur=0.9); wait(900)
            mx, my = mepos(); move(mx - 140, my - 70, 0.9); wait(400)
            cap('지도에 마우스를 올리면 그 근처를 크게 벌려 보여 줍니다.')
            move(mx + 25, my + 12, 1.8); wait(1300); move(mx + 70, my + 55, 1.1); wait(1000)
            to('.nb', 0, dur=0.8); wait(1000)
            cap('아래에는 고른 사람과 둘 다 좋아한 요리, 그 사람이 좋아한 요리와 처음 써 보는 재료(초록색)가 나옵니다.')
            rail('.col-why', '.person', 20, 1000); to('.dish-chips span', 0, dx=0.4, dur=0.8); wait(1400)
            to('.their .fresh span', 0, dur=0.7); wait(1700)
            rail('.col-why', '.why-tabs', 0, 800)
            cap('요리를 하나 더 평가하면 내 위치와 비슷한 사람이 다시 계산됩니다.', 300)
            click('.rec .cook', 0, dur=0.9); wait(500); click('.rec .rate .star', 4, dur=0.6); wait(1200)
            click('#why-tabs [data-view="als"]', 0, dur=0.8); wait(400)
            mx, my = mepos(); move(mx + 40, my - 90, 0.9); wait(1900)

        def s_visit():
            cap('같은 기록이라도 다시 온 날을 바꾸면 기법이 바뀝니다. 1~1,129일 뒤면 협업 필터링,', 300)
            click('[data-visit="7"]', 0, dur=0.9); wait(1700)
            cap('1,130일 이상 지나면 인기 기반입니다. 숨긴 팬 코팅제는 여기에도 나오지 않습니다.')
            click('[data-visit="1461"]', 0, dur=0.8); wait(1200); to('.rec .name', 1, dx=0.3, dur=0.8); wait(1600)

        scene('first', s_first, preset='day1')
        scene('hide', s_hide, preset=None)
        scene('want', s_want, preset=None)
        scene('more', s_more, preset=None)
        scene('cook', s_cook, preset=None)
        scene('evidence', s_evidence, preset=None)
        scene('month', s_month, preset=None)
        scene('visit', s_visit, preset=None)
        print('errors', errs)
        b.close()

run()
