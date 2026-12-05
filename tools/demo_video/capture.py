"""웹 데모 화면을 실제로 조작하면서 Chrome 화면 전송(screencast) 프레임을 받아 장면별 영상으로 만든다.
사용: python3 capture.py URL OUTDIR [장면이름 ...]
"""
import base64, json, os, shutil, subprocess, sys, time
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
    .col-fridge, .col-side { max-height: calc(100vh - 2rem - %(BAR)dpx) !important; }
    .toast { bottom: %(TB)dpx !important; }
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
        PRESETS = pg.evaluate('fetch("data/presets.json").then(r => r.json())')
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
        def box(sel, nth=0):
            bb = pg.locator(sel).nth(nth).bounding_box()
            return bb
        def to(sel, nth=0, dx=0.5, dy=0.5, dur=0.75):
            bb = box(sel, nth); move(bb['x'] + bb['width'] * dx, bb['y'] + bb['height'] * dy, dur)
        def click(sel, nth=0, dur=0.75):
            to(sel, nth, dur=dur); wait(180); pg.mouse.click(*CUR); wait(250)
        def ripple():
            pg.evaluate('([x, y]) => window.__ripple(x, y)', CUR)
        def scroll_page(y, ms=900):
            pg.evaluate('y => window.scrollTo({ top: y, behavior: "smooth" })', y); wait(ms)
        def scroll_rail(sel, y, ms=900):
            pg.evaluate('([s, y]) => document.querySelector(s).scrollTo({ top: y, behavior: "smooth" })', [sel, y]); wait(ms)
        def rail_to(sel, target, offset=12, ms=1000):
            y = pg.evaluate('([s, t, o]) => { const r = document.querySelector(s); return r.scrollTop + document.querySelector(t).getBoundingClientRect().top - r.getBoundingClientRect().top - o; }', [sel, target, offset])
            scroll_rail(sel, y, ms)
        def setup(hist_idx=None, mode='auto', page_y=0):
            pg.evaluate("""([h, mode]) => { const d = window.__demo;
              document.querySelector('#dlg').open && document.querySelector('#dlg').close();
              document.querySelector('#fridge-example').click();
              d.S.hist = h ? h.map(x => ({ ...x })) : []; d.S.mode = mode; d.S.tree = 'w'; d.S.cat = 'all'; d.S.q = '';
              const t = document.querySelector('#side-tabs [data-tab=nb]'); t && t.click();
              d.render();
              document.querySelector('#toast').classList.remove('show');
              document.querySelector('.col-side').scrollTop = 0; document.querySelector('.col-fridge').scrollTop = 0; }""",
              [PRESETS[hist_idx]['h'] if hist_idx is not None else None, mode])
            pg.evaluate('y => window.scrollTo(0, y)', page_y)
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
            fr = state['frames']
            json.dump({'t0': t0, 't1': t1, 'frames': fr}, open(os.path.join(d, 'frames.json'), 'w'))
            print('%-8s %5.1f s  frames %d' % (name, t1 - t0, len(fr)), flush=True)

        # ---------------------------------------------------------------- 장면
        def s_first():
            cap('처음 온 사용자입니다. 냉장고에 예시 식재료 36종이 있고 평가 기록은 없습니다.', 900)
            to('#tiles .tile', 0, dur=0.8); wait(300); to('#tiles .tile', 4, dur=0.6); wait(700)
            cap('기록이 없으니 결정 트리는 활동 기간 0일, 프로필 항목 0개를 따라 내려가 인기 기반을 고릅니다.')
            to('#route', 0, dx=0.35, dur=0.9); wait(1600); to('#tree', 0, dx=0.15, dy=0.55, dur=0.7); wait(1500)
            cap('레시피마다 냉장고에 있는 재료와 부족한 재료, 세 기법에서의 순위를 함께 보여 줍니다.')
            to('#recs li.rec .ings', 0, dx=0.45, dur=0.9); wait(1400); to('#recs li.rec .ranks', 0, dx=0.25, dur=0.5); wait(1800)

        def s_preset():
            cap('넉 달 동안 요리 9개를 평가한 예시 사용자를 불러옵니다.', 300)
            to('#preset', 0, dx=0.3, dur=0.9); wait(250); ripple(); wait(150)
            pg.select_option('#preset', '1'); wait(1900)
            cap('활동 기간 115일, 범주 다양성 1.494를 따라 트리 오른쪽 끝까지 내려가 협업 필터링(ALS)이 배정됩니다.')
            to('#route', 0, dx=0.4, dur=0.9); wait(1400); to('#tree', 0, dx=0.93, dy=0.9, dur=0.8); wait(1800)
            cap('추천 목록도 ALS 점수 순서로 바뀝니다. 아래에는 평가 수 구간별 정확도 위에 내 위치가 찍힙니다.')
            to('#recs li.rec .ranks', 0, dx=0.4, dur=0.8); wait(1200)
            rail_to('.col-side', '#bucket', 120, 1100); to('#bucket g.me text', 0, dur=0.7); wait(2200)
            cap('내 기록으로 ALS 사용자 요인을 브라우저에서 다시 풀고, 가장 비슷한 학습 사용자 5명을 찾습니다.')
            rail_to('.col-side', '#side-tabs', 10, 1100); to('#map g.mep circle', 0, dur=0.7); wait(1300)
            to('#neighbors li', 0, dx=0.3, dur=0.6); wait(1800)
            scroll_rail('.col-side', 0, 900)

        def s_cook():
            cap('추천 1위 레시피를 요리합니다.', 200)
            click('#recs li.rec [data-cook]', 0, dur=0.9); pg.evaluate('window.__raise()'); wait(600)
            cap('쓴 양만큼 냉장고에서 뺍니다. 원본에 재료의 양이 없어 식재료마다 1회 사용량을 정해 두었고, 고칠 수 있습니다.')
            to('#dlg-use input[data-use]', 0, dur=0.7); wait(900); to('#dlg-use input[data-use]', 2, dur=0.5); wait(1500)
            cap('별점과 리뷰를 남기면, 클러스터에서 학습한 로지스틱 회귀 리뷰 분류기가 긍정 확률을 계산합니다.')
            click('#dlg-stars label.st', 3, dur=0.7); wait(400)
            click('#dlg-review', 0, dur=0.6); pg.keyboard.type('Turned out great, my kids loved it.', delay=48); wait(400)
            to('#dlg-tone', 0, dx=0.3, dur=0.5); wait(1600)
            cap('저장하면 사용한 재료가 줄고, 기록이 10건이 되면서 추천과 트리 계산이 다시 됩니다.')
            click('#dlg-ok', 0, dur=0.7); wait(900)
            to('#tiles .tile', 0, dur=0.8); wait(1400); to('#recs li.rec .name', 0, dx=0.3, dur=0.8); wait(2200)

        def s_edit():
            cap('이틀 동안 디저트 6개를 평가한 예시 사용자입니다. 트리는 콘텐츠 기반을 고릅니다.', 200)
            to('#route', 0, dx=0.4, dur=0.9); wait(1500); to('#recs li.rec .name', 0, dx=0.3, dur=0.8); wait(1200)
            to('#recs li.rec .name', 1, dx=0.3, dur=0.4); wait(800)
            cap('기록의 날짜 하나를 8월 30일로 고쳐 활동 기간을 늘려 봅니다.', 200)
            y = pg.evaluate("window.scrollY + document.querySelector('#hist').getBoundingClientRect().top - 260")
            scroll_page(y, 1300)
            to('#hist li input[data-f=date]', 0, dx=0.3, dur=0.8); wait(300); ripple(); wait(200)
            pg.fill('#hist li input[data-f=date] >> nth=0', '2026-08-30'); wait(900)
            cap('활동 기간이 2일에서 46일로 늘어 트리의 경로가 바뀌고, 배정 기법이 인기 기반으로 바뀝니다.')
            to('#route', 0, dx=0.4, dur=1.0); wait(1500); to('#method-badge .badge', 0, dur=0.6); wait(1700)
            cap('가운데 추천 목록도 인기 기반 순서로 다시 계산됩니다.', 200)
            scroll_page(0, 1200); to('#recs li.rec .ranks', 0, dx=0.2, dur=0.7); wait(2000)

        def s_compare():
            cap('세 기법의 목록을 직접 바꿔 비교할 수 있습니다.', 200)
            for m in ['pop', 'cb', 'als']:
                click('#mode [data-m=%s]' % m, 0, dur=0.6); wait(1500)
            click('#mode [data-m=auto]', 0, dur=0.5); wait(600)
            cap('내 취향 분포 탭에서는 별점 분포, 좋아한 음식 범주, 내 콘텐츠 프로필의 상위 항목을 봅니다.')
            rail_to('.col-side', '#side-tabs', 10, 1100)
            click('#side-tabs [data-tab=dist]', 0, dur=0.7); wait(800)
            to('#dist-cluster', 0, dx=0.4, dy=0.3, dur=0.7); wait(1400); to('#dist-terms', 0, dx=0.4, dy=0.4, dur=0.6); wait(1800)

        scene('first', s_first)
        scene('preset', s_preset)
        scene('cook', s_cook, hist_idx=1)
        scene('edit', s_edit, hist_idx=2)
        scene('compare', s_compare, hist_idx=1)
        print('errors', errs)
        b.close()

run()
