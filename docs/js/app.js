// 냉장고 레시피 추천 데모: 화면 상태와 그리기
import { METHODS, METHOD_KO, prepare, features, chooseMethod, foldIn, profileTop, scoreAll, availability, keyItems,
         rankCandidates, recipeItems, nearest, similarPeople, mapPlace, NEAR, likersOf, cbExplain, foodUrl } from './model.js?v=20261209e';

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const KEY = 'fridge-recsys-v2';
const VER = '20261209e';                                         // 배포마다 바꿔 브라우저가 예전 파일을 쓰지 않게 한다
const SHOW = 8;                                            // 목록에 보여 줄 요리 수
const MORE = 2;                                            // '모자라도 보기'에서 허용하는 없는 재료 수
// 다시 온 날: 보고서의 규칙표와 같은 구간 (마지막 평가일부터 다음 평가일까지 0일, 1~1,129일, 1,130일 이상). d는 그 구간에서 고른 대표 날 수
const VISITS = [{ d: 0, ko: '같은 날' }, { d: 7, ko: '1~1,129일 뒤' }, { d: 1461, ko: '1,130일 이상 뒤' }];
const COLS = [{ n: 0, ko: '0건' }, { n: 2, ko: '1~3건' }, { n: 6, ko: '4~8건' }, { n: 12, ko: '9~15건' }, { n: 20, ko: '16건 이상' }];
const SHORT = { pop: '인기', cb: '콘텐츠', als: '협업' };
const GROUP_COL = ['#f3d3df', '#ecd9c8', '#f6e2bd', '#cde9e4', '#ddd9f6', '#d9ead0', '#dde3ea'];

const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const addDays = (d, k) => { const t = new Date(d + 'T00:00:00Z'); t.setUTCDate(t.getUTCDate() + k); return t.toISOString().slice(0, 10); };
// Food.com 이름은 소문자이고 아포스트로피가 빠져 있다 ("beth s melt"). 화면에서는 "Beth's Melt"로 보여 준다.
const nm = (j) => M.R.name[j].replace(/([a-z]) s(?=\s|$)/g, "$1's").replace(/(^|\s)([a-z])/g, (m, a, b) => a + b.toUpperCase());

let M, META, PRESETS;
const S = { fridge: new Set(), hist: [], hidden: [], visit: 0, preset: null };
const U = { histOpen: false, ftab: 'in', cat: 'all', q: '', view: null, sel: null, person: null, rate: null, hint: true, adding: false, want: [], more: false };
let C = null;

// ---------------------------------------------------------------- 불러오기와 저장
async function load() {
  const j = (f) => fetch('data/' + f + '?v=' + VER).then(r => { if (!r.ok) throw new Error(f + ' ' + r.status); return r.json(); });
  const b = (f) => fetch('data/' + f + '?v=' + VER).then(r => { if (!r.ok) throw new Error(f + ' ' + r.status); return r.arrayBuffer(); });
  const [meta, items, recipes, ingredients, cb, people, presets, yb, pb] = await Promise.all([
    j('meta.json'), j('items.json'), j('recipes.json'), j('ingredients.json'), j('cb.json'), j('people.json'), j('presets.json'),
    b('item_factors.bin'), b('people.bin')]);
  META = meta; PRESETS = presets;
  M = prepare({ meta, items, recipes, ingredients, cb, people, Y: new Float32Array(yb), PU: new Float32Array(pb) });
}
function save() {
  try { localStorage.setItem(KEY, JSON.stringify({ fridge: [...S.fridge], hist: S.hist, hidden: S.hidden, visit: S.visit, preset: S.preset })); } catch (e) { /* 저장할 수 없는 환경 */ }
}
function restore() {
  let s = null;
  try { s = JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { s = null; }
  if (!s) { applyPreset(PRESETS[0], false); return; }
  S.fridge = new Set((s.fridge || []).filter(id => id in M.itemIndex));
  S.hist = (s.hist || []).filter(h => h.r >= 0 && h.r < M.n);
  S.hidden = (s.hidden || []).filter(j => j >= 0 && j < M.n);
  S.visit = s.visit || 0; S.preset = s.preset || null;
}
function applyPreset(p, announce = true) {
  const t = today();
  S.fridge = new Set(p.fridge);
  S.hist = p.h.map(h => ({ r: h.r, rating: h.rating, date: addDays(t, h.d) }));
  S.visit = p.h.length ? -Math.max(...p.h.map(h => h.d)) : 0;
  if (!p.h.length) S.hidden = [];                                // 기록이 없는 예시에서는 숨긴 요리도 비운다. 기록이 있는 예시로 바꿀 때는 그대로 둔다
  S.preset = p.key;
  Object.assign(U, { view: null, sel: null, person: null, rate: null, hint: !p.h.length, adding: false, histOpen: false, want: [], ftab: p.fridge.length ? 'in' : 'add' });
  if (announce) render();
}

// ---------------------------------------------------------------- 계산
const lastDate = () => S.hist.reduce((d, h) => (h.date > d ? h.date : d), '');
const nowISO = () => (S.hist.length ? addDays(lastDate(), S.visit) : today());
function compute() {
  const now = nowISO();
  const F = features(S.hist, now, M);
  const pick = chooseMethod(META.tree_gap, F);
  const top = profileTop(F.prof, META.cb.topt);
  const x = foldIn(F.liked, M);
  const scores = scoreAll(top, x, M);
  // 지금 냉장고(와 고른 재료)로 재료를 모두 갖춘 요리만 후보로 삼는다
  U.want = U.want.filter(id => id in M.itemIndex && !S.fridge.has(id));
  const av = availability(U.want.length ? new Set([...S.fridge, ...U.want]) : S.fridge, M);
  // '1~2개 모자라도 보기'를 켜면 없는 재료가 두 가지까지인 요리도 같은 점수로 함께 줄 세운다
  const hid = new Set(S.hidden), cand = [], cand0 = [], lim = U.more ? MORE : 0;
  for (let j = 0; j < M.n; j++) {
    if (F.seen.has(j) || hid.has(j) || !av.usesFridge[j]) continue;
    if (av.missing[j] === 0) cand0.push(j);
    if (av.need[j] <= lim) cand.push(j);
  }
  const ranks = rankCandidates(cand, scores), ranks0 = U.more ? rankCandidates(cand0, scores) : ranks;
  const vm = U.view || pick.leaf;
  const keys = keyItems(av, (j) => F.seen.has(j) || hid.has(j), scores[vm], ranks0[vm], M, SHOW, 6);
  const nb = nearest(x, M);
  const people = similarPeople(F.liked, x, M, 6, nb);
  const pmap = people ? { me: mapPlace(nb, M), near: nb.order.slice(0, NEAR) } : null;
  return { now, F, pick, method: pick.leaf, top, x, scores, av, cand, ranks, keys, people, pmap };
}
function render() {
  const before = C ? C.method : null;
  C = compute();
  renderFridge(); renderMethod(before); renderHist(); renderRecs(); renderWhy(); renderPreset();
  save();
  return before;
}

// ---------------------------------------------------------------- 냉장고
const iconFile = (name) => 'icons/' + name.toLowerCase().replace(/[ -]/g, '_') + '.svg';
const itemShort = (it) => it.ko.split('(')[0].trim();
function itemIcon(it) { return it.icon ? `<img src="${iconFile(it.icon)}" alt="" loading="lazy">` : `<span class="glyph">${esc(it.ko[0])}</span>`; }
function renderFridge() {
  const cats = Object.keys(M.raw.items.cats);
  const order = (a, b) => cats.indexOf(a.cat) - cats.indexOf(b.cat) || a.ko.localeCompare(b.ko, 'ko');
  $('#ftab-in').className = U.ftab === 'in' ? 'on' : '';
  $('#ftab-add').className = U.ftab === 'add' ? 'on' : '';
  $('#have').hidden = U.ftab !== 'in'; $('#shop').hidden = U.ftab !== 'add';
  if (U.ftab === 'in') {
    const have = M.items.filter(it => !it.staple && S.fridge.has(it.id)).sort(order);
    $('#have').innerHTML = have.length
      ? have.map(it => `<button class="tile on" data-del="${it.id}" title="${esc(it.ko)} 빼기">${itemIcon(it)}<span>${esc(itemShort(it))}</span><i aria-hidden="true">×</i></button>`).join('')
      : '<button class="empty-have" data-ftab="add">냉장고가 비었어요<br><b>재료 더 넣기</b></button>';
    return;
  }
  const tabs = [['all', '전체'], ...Object.entries(M.raw.items.cats)];
  $('#cat-tabs').innerHTML = tabs.map(([k, v]) => `<button data-c="${k}" class="${U.cat === k ? 'on' : ''}">${esc(v)}</button>`).join('');
  const q = U.q.trim().toLowerCase();
  let list = M.items.filter(it => !it.staple && !S.fridge.has(it.id));
  if (U.cat !== 'all') list = list.filter(it => it.cat === U.cat);
  if (q) list = list.filter(it => it.ko.toLowerCase().includes(q) || it.id.includes(q));
  list.sort((a, b) => b.n - a.n);
  $('#tiles').innerHTML = list.map(it => `<button class="tile" data-add="${it.id}" title="${esc(it.ko)} 넣기">${itemIcon(it)}<span>${esc(itemShort(it))}</span><i aria-hidden="true">+</i></button>`).join('')
    || '<p class="muted">찾는 재료가 없어요</p>';
}

// ---------------------------------------------------------------- 추천 기법과 그 이유
const METHOD_DESC = {
  pop: '4점 이상 준 사람이 많은 요리부터',
  cb: '내가 좋아한 요리와 재료·태그가 겹치는 요리부터',
  als: '나와 같은 요리를 좋아한 사람들이 좋아한 요리부터',
};
function reasonText(C) {
  return METHOD_DESC[C.method];
}
const colOf = (n) => (n === 0 ? 0 : n <= 3 ? 1 : n <= 8 ? 2 : n <= 15 ? 3 : 4);
const rowOf = (gap) => (gap === null ? 0 : gap <= 0.5 ? 0 : gap <= 1129.5 ? 1 : 2);
function renderMethod(before) {
  const m = C.method, f = C.F, mc = colOf(f.n), mr = rowOf(f.gap), live = f.n > 0;
  const cell = (r, c) => {
    const leaf = chooseMethod(META.tree_gap, { n: COLS[c].n, gap: VISITS[r].d }).leaf;
    const me = c === mc && (c === 0 || r === mr);
    return `<div class="g-cell ${leaf}${me ? ' me' : ''}" data-ev="${r},${c}" role="button" tabindex="0" aria-label="${VISITS[r].ko} ${COLS[c].ko}: ${METHOD_KO[leaf]}" style="grid-row:${r + 2};grid-column:${c + 2}">${SHORT[leaf]}${me ? '<b class="dot-me">나</b>' : ''}</div>`;
  };
  let grid = '<button class="g-ev" data-ev="all" aria-label="이 표의 근거가 된 실험 결과">실험 결과</button>' + COLS.map((c, i) => `<div class="g-col" style="grid-column:${i + 2}">${c.ko}</div>`).join('');
  grid += VISITS.map((v, r) => `<button class="g-row${live && r === mr ? ' on' : ''}" data-visit="${v.d}" style="grid-row:${r + 2}" ${live ? '' : 'disabled'}>${v.ko}</button>`).join('');
  grid += `<div class="g-cell pop span${mc === 0 ? ' me' : ''}" data-ev="0,0" role="button" tabindex="0" aria-label="기록 0건: 인기 기반" style="grid-row:2 / 5;grid-column:2">인기${mc === 0 ? '<b class="dot-me">나</b>' : ''}</div>`;
  for (let r = 0; r < 3; r++) for (let c = 1; c < 5; c++) grid += cell(r, c);
  const view = U.view && U.view !== m ? `<button class="back" data-view="">지금 기준으로 보기</button>` : '';
  $('#method').className = 'method m-' + m;
  $('#method').innerHTML = `<div class="m-main"><div class="m-pill">${METHOD_KO[m]}</div><p class="m-why">${esc(reasonText(C))}</p>${view}</div>
    <div class="m-grid" role="group" aria-label="다시 온 날과 평가 수에 따른 추천 기법">${grid}</div>`;
  if (before && before !== m) { const el = $('#method'); el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); }
}

// ---------------------------------------------------------------- 내 기록
function starsHtml(v, i) {
  return [1, 2, 3, 4, 5].map(s => `<button class="st${s <= v ? ' lit' : ''}" data-hr="${i}" data-v="${s}" aria-label="${s}점">★</button>`).join('');
}
function renderHist() {
  const rows = S.hist.map((h, i) => ({ h, i })).sort((a, b) => b.h.date.localeCompare(a.h.date) || b.i - a.i);
  const fold = rows.length > 3 && !U.histOpen, vis = fold ? rows.slice(0, 2) : rows;
  const chips = vis.map(({ h, i }) => `<span class="hchip"><span class="hn" title="${esc(nm(h.r))} (${h.date})">${esc(nm(h.r))}</span><span class="stars">${starsHtml(h.rating, i)}</span><button class="x" data-hdel="${i}" aria-label="기록 지우기">×</button></span>`).join('');
  const more = rows.length > 3 ? `<button class="hchip more" data-hfold="1">${fold ? `+${rows.length - 2}개 더` : '접기'}</button>` : '';
  const add = U.adding
    ? `<span class="add-box"><input type="search" id="recipe-search" placeholder="요리 이름 (영어)" aria-label="먹어 본 요리 찾기"><ul id="search-results"></ul></span>`
    : '<button class="hchip add" id="add-btn">+ 먹어 본 요리</button>';
  $('#hist').innerHTML = `<span class="h-title">내 기록 <b>${S.hist.length}</b></span>${chips}${more}${add}`;
  if (U.adding) { const inp = $('#recipe-search'); inp.focus(); inp.addEventListener('input', () => searchRecipes(inp.value)); }
}
function searchRecipes(q) {
  q = q.trim().toLowerCase();
  const ul = $('#search-results');
  if (q.length < 2) { ul.innerHTML = ''; return; }
  const out = [];
  for (let j = 0; j < M.n && out.length < 8; j++) if (M.nameLC[j].includes(q)) out.push(j);
  ul.innerHTML = out.map(j => `<li><button data-pick="${j}">${esc(nm(j))}</button></li>`).join('') || '<li class="muted">찾는 요리가 없어요</li>';
}

// ---------------------------------------------------------------- 지금 만들 수 있는 요리
const clusterOf = (j) => META.clusters[String(M.R.cl[j])] || null;
const recIcon = (j) => { const c = clusterOf(j); return iconFile(c && c.icon ? c.icon : 'fork_and_knife_with_plate'); };
function ingChips(j) {
  const av = C.av, out = [], seen = new Set();
  for (let p = M.ingPtr[j]; p < M.ingPtr[j + 1]; p++) {
    const g = M.ingIdx[p], L = M.ingItems[g];
    let k, cls = '';
    if (av.ingOk[g]) {
      if (av.ingStapleOnly[g]) { k = L.find(x => M.staple[x]); cls = 'st'; }
      else {
        k = L.find(x => !M.staple[x] && S.fridge.has(M.items[x].id));
        if (k === undefined) { k = L.find(x => !M.staple[x] && av.have[x]); cls = 'buy'; }   // 고른 재료로 채움
      }
    } else { k = L.find(x => !M.staple[x]); if (k === undefined) k = L[0]; cls = 'miss'; }
    if (k === undefined) continue;
    const lab = itemShort(M.items[k]) + (cls === 'miss' ? ' 없음' : '');
    if (seen.has(lab)) continue;
    seen.add(lab);
    out.push({ cls, lab });
  }
  out.sort((a, b) => (b.cls === 'miss') - (a.cls === 'miss') || (b.cls === 'buy') - (a.cls === 'buy') || (a.cls === 'st') - (b.cls === 'st'));
  return out.map(o => `<span class="ing ${o.cls}">${esc(o.lab)}</span>`).join('');
}
const viewMethod = () => U.view || C.method;
const shown = () => C.ranks[viewMethod()].slice(0, SHOW);
function renderWant() {
  const chosen = U.want.map(id => M.items[M.itemIndex[id]]);
  const keys = C.keys.filter(e => !U.want.includes(M.items[e.it].id)).slice(0, Math.max(0, 6 - chosen.length));
  if (!chosen.length && !keys.length) { $('#want').innerHTML = ''; return; }
  const on = chosen.map(it => `<button class="wchip on" data-unwant="${it.id}" aria-pressed="true" title="${esc(it.ko)} 빼기">${itemIcon(it)}<span>${esc(itemShort(it))}</span><i aria-hidden="true">×</i></button>`).join('');
  const off = keys.map(e => { const it = M.items[e.it]; return `<button class="wchip" data-want="${it.id}" aria-pressed="false" title="${esc(it.ko)}: ${e.n}가지를 더 만들 수 있어요">${itemIcon(it)}<span>${esc(itemShort(it))}</span><b>+${e.n}</b></button>`; }).join('');
  $('#want').innerHTML = `<span class="w-lab">이 재료가 있으면</span>${on}${off}`;
}
function renderRecs() {
  renderWant();
  const plus = U.want.map(id => itemShort(M.items[M.itemIndex[id]])).join(', ');
  $('#recs-title').textContent = U.more
    ? (U.want.length ? `${plus}까지 넣고, 재료가 1~2개 모자란 요리도` : '재료가 1~2개 모자란 요리도 함께')
    : (U.want.length ? plus + '까지 있으면 만들 수 있는 요리' : '지금 만들 수 있는 요리');
  $('#more').setAttribute('aria-pressed', U.more ? 'true' : 'false');
  $('#more').classList.toggle('on', U.more);
  const list = shown();
  if (U.sel === null || !list.includes(U.sel)) U.sel = list.length ? list[0] : null;
  $('#hidden-menu').innerHTML = S.hidden.length
    ? `<button class="btn ghost small" id="hidden-btn" aria-expanded="false">숨긴 요리 ${S.hidden.length}</button><div class="pop-menu right" id="hidden-list" hidden>${S.hidden.map(j => `<div class="hid-row"><span>${esc(nm(j))}</span><button class="btn small" data-unhide="${j}">다시 보기</button></div>`).join('')}</div>`
    : '';
  if (!list.length) {
    $('#recs').innerHTML = U.more
      ? '<li class="empty">재료가 두 가지까지 모자란 요리도 없어요. 왼쪽에서 재료를 더 넣어 보세요.</li>'
      : '<li class="empty">냉장고 재료만으로 만들 수 있는 요리가 없어요. 위에서 재료를 고르거나 왼쪽에서 재료를 더 넣어 보세요.</li>';
    return;
  }
  const m = viewMethod();
  $('#recs').innerHTML = list.map((j, i) => {
    const R = M.R, miss = C.av.need[j], cl = clusterOf(j);
    const act = U.rate === j
      ? `<div class="rate" role="group" aria-label="별점">${[1, 2, 3, 4, 5].map(v => `<button class="star" data-star="${v}" data-j="${j}" aria-label="${v}점">★</button>`).join('')}<button class="btn ghost small" data-cancel="1">취소</button></div>`
      : `<button class="btn cook ${m}${U.hint && i === 0 ? ' hint' : ''}" data-cook="${j}">만들었어요</button><button class="btn ghost nope" data-hide="${j}">안 먹어요</button>`;
    return `<li class="rec${U.sel === j ? ' sel' : ''}" data-j="${j}">
      <img class="ic" src="${recIcon(j)}" alt="">
      <div class="body">
        <a class="name" href="${foodUrl(R.name[j], R.id[j])}" target="_blank" rel="noopener">${esc(nm(j))}</a>
        <div class="meta">${miss ? `<span class="short">${miss}개 모자람</span>` : ''}${cl ? `<span>${esc(cl.ko)}</span>` : ''}${R.min[j] ? `<span>${R.min[j]}분</span>` : ''}<span class="likes">4점 이상 ${R.pos[j].toLocaleString()}명</span></div>
        <div class="ings">${ingChips(j)}</div>
      </div>
      <div class="act">${act}</div>
    </li>`;
  }).join('');
}

// ---------------------------------------------------------------- 왜 이 요리? (기법별 설명)
function renderWhy() {
  const m = viewMethod();
  $('#why-tabs').innerHTML = METHODS.map(k => `<button role="tab" class="${k}${k === m ? ' on' : ''}" data-view="${k}" aria-selected="${k === m}"><span class="dot ${k}"></span>${METHOD_KO[k]}${k === C.method ? '<small>지금</small>' : ''}</button>`).join('');
  const el = $('#why');
  el.className = 'why-body w-' + m;
  if (m === 'pop') el.innerHTML = popView();
  else if (m === 'cb') el.innerHTML = cbView();
  else { el.innerHTML = alsView(); mountMap(); }
}
const shortRegion = (s) => s.split(' ').slice(0, 2).join(' ');
const occText = (o) => (/구직/.test(o) ? '구직 중' : o.length > 14 ? o.split(/[ ,]/)[0] : o);
function avatar(i, big = false) {
  const p = M.P.p[i];
  return `<span class="avatar${big ? ' big' : ''}" style="background:${GROUP_COL[M.P.g[i]] || '#e3e8ea'}">${esc(p[0][0])}</span>`;
}

function popView() {
  const j = U.sel;
  if (j === null) return '<p class="hint-text">만들 수 있는 요리가 생기면 여기에 보여요</p>';
  const list = C.ranks.pop.slice(0, 6);
  if (!list.includes(j)) list.splice(5, 1, j);
  const mx = Math.max(...list.map(k => M.R.pos[k]));
  const bars = list.map(k => `<button class="bar${k === j ? ' on' : ''}" data-sel="${k}"><span class="bl">${esc(nm(k))}</span><span class="bt"><i style="width:${(100 * M.R.pos[k] / mx).toFixed(1)}%"></i></span><span class="bv">${M.R.pos[k].toLocaleString()}명</span></button>`).join('');
  const lk = likersOf(j, M, 6);
  const people = lk.list.map(i => { const p = M.P.p[i]; return `<li title="${esc(p[5])}">${avatar(i)}<span><b>${esc(p[0])}</b> ${p[1]}세<br><small>${esc(shortRegion(p[3]))}</small></span></li>`; }).join('');
  return `<h3 class="why-title"><b>${M.R.pos[j].toLocaleString()}명</b>이 4점 이상 준 요리</h3>
    <p class="why-sub">${esc(nm(j))}</p>
    <div class="bars">${bars}</div>
    ${lk.list.length ? `<h4 class="why-h">이 요리를 좋아한 사람</h4><ul class="people-row">${people}</ul>` : ''}
    <p class="why-note">누가 와도 순서가 같아요. 내 취향은 아직 쓰지 않아요.</p>`;
}

function cbView() {
  if (!C.F.liked.length) return emptyWhy('cb', '별점 4점 이상을 준 요리가 생기면, 그 요리와 재료가 겹치는 요리를 찾아요');
  const j = U.sel;
  if (j === null) return '<p class="hint-text">만들 수 있는 요리가 생기면 여기에 보여요</p>';
  const terms = cbExplain(C.top, j, C.F.liked, M).slice(0, 5);
  if (!terms.length) return `<h3 class="why-title">겹치는 재료가 없어요</h3><p class="why-sub">${esc(nm(j))}</p><p class="why-note">내가 좋아한 요리와 재료·태그가 하나도 겹치지 않아요.</p>`;
  const srcW = new Map();
  for (const t of terms) for (const l of t.from) srcW.set(l, (srcW.get(l) || 0) + t.c);
  const src = [...srcW.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3).map(e => e[0]);
  const maxc = terms[0].c;
  const chips = terms.map((t, k) => `<span class="term${k === 0 ? ' top' : ''}" style="--w:${(0.55 + 0.45 * t.c / maxc).toFixed(2)}">${esc(M.termLabel[t.t])}</span>`).join('');
  const dish = (l, cls) => `<div class="dish ${cls}"><img src="${recIcon(l)}" alt=""><span>${esc(nm(l))}</span></div>`;
  return `<h3 class="why-title">내가 좋아한 요리와 <b>${esc(M.termLabel[terms[0].t])}</b>${terms.length > 1 ? ` 외 ${terms.length - 1}가지가 겹쳐요` : '이 겹쳐요'}</h3>
    <div class="flow">
      <div class="flow-lab">내가 좋아한 요리</div>
      <div class="flow-src">${src.map(l => dish(l, 'src')).join('')}</div>
      <div class="flow-arrow" aria-hidden="true"></div>
      <div class="flow-lab">겹치는 재료와 태그</div>
      <div class="flow-terms">${chips}</div>
      <div class="flow-arrow" aria-hidden="true"></div>
      <div class="flow-lab">추천한 요리</div>
      ${dish(j, 'dst')}
    </div>
    <p class="why-note">다른 사람의 기록은 쓰지 않아요. 많이 겹칠수록 위로 올라와요.</p>`;
}

function alsView() {
  const ppl = C.people;
  if (!ppl) return emptyWhy('als', '별점 4점 이상을 준 요리가 생기면, 나와 같은 요리를 좋아한 사람을 찾아요');
  if (U.person === null || !ppl.some(p => p.i === U.person)) U.person = ppl[0].i;
  const cur = ppl.find(p => p.i === U.person);
  const chips = ppl.map((q, r) => { const pr = M.P.p[q.i];
    return `<button class="nb${q.i === U.person ? ' on' : ''}" data-person="${q.i}" data-hl="${q.i}">${avatar(q.i)}<span><b>${esc(pr[0])}</b> ${pr[1]}세</span></button>`; }).join('');
  const p = M.P.p[cur.i];
  const reason = cur.shared.length
    ? `<h4 class="why-h">둘 다 좋아한 요리</h4><div class="dish-chips">${cur.shared.map(j => `<span>${esc(nm(j))}</span>`).join('')}</div>`
    : `<h4 class="why-h">함께 좋아한 사람이 많은 요리</h4><div class="dish-chips pair"><span>나: ${esc(nm(cur.pair[0]))}</span><span>이 사람: ${esc(nm(cur.pair[1]))}</span></div>`;
  // 내가 써 본 재료 = 냉장고 + 내 기록 요리의 재료
  const used = new Set();
  M.items.forEach((it, k) => { if (S.fridge.has(it.id)) used.add(k); });
  for (const h of S.hist) for (const k of recipeItems(h.r, M)) used.add(k);
  const hid = new Set(S.hidden);
  const theirs = M.P.liked[cur.i].filter(j => !C.F.seen.has(j) && !hid.has(j)).slice(0, 4);
  const rows = theirs.map(j => {
    const fresh = [...recipeItems(j, M)].filter(k => !used.has(k)).slice(0, 4);
    return `<li><img src="${recIcon(j)}" alt=""><div><a href="${foodUrl(M.R.name[j], M.R.id[j])}" target="_blank" rel="noopener">${esc(nm(j))}</a>
      ${fresh.length ? `<div class="fresh">${fresh.map(k => `<span>${esc(itemShort(M.items[k]))}</span>`).join('')}</div>` : '<div class="fresh none">지금 냉장고 재료로 가능</div>'}</div>
      <button class="x" data-hide="${j}" title="안 먹어요" aria-label="안 먹어요">×</button></li>`;
  }).join('');
  const total = M.P.p.length.toLocaleString('ko-KR');
  return `<h3 class="why-title">나와 입맛이 비슷한 사람</h3>
    <div class="pmap"><canvas id="pmap" role="img" aria-label="사람 ${total}명 가운데 내 위치와 입맛이 비슷한 사람"></canvas><div class="pmap-tip" hidden></div></div>
    <div class="pmap-key"><span><i class="k-me"></i>나</span><span><i class="k-nb"></i>비슷한 6명</span><span><i class="k-near"></i>입맛이 가까운 ${NEAR}명</span><span><i class="k-all"></i>전체 ${total}명</span></div>
    <div class="nbs">${chips}</div>
    <div class="person">
      <div class="p-head">${avatar(cur.i, true)}<div><b>${esc(p[0])}</b> <span>${p[1]}세 ${p[2] ? '여성' : '남성'}</span><div class="p-sub">${esc([p[3], p[4] ? occText(p[4]) : ''].filter(Boolean).join(' | '))}</div></div><span class="tag">가상 인물</span></div>
      ${p[5] ? `<p class="p-food">${esc(p[5])}</p>` : ''}
      ${reason}
      ${rows ? `<h4 class="why-h">이 사람이 좋아한 요리 <small>초록색은 처음 써 보는 재료</small></h4><ul class="their">${rows}</ul>` : ''}
    </div>`;
}

// ---------------------------------------------------------------- 사람 지도 (캔버스)
// 점 하나가 학습 사용자 한 명(가상 인물). 가까울수록 ALS 요인이 비슷하다. 마우스 근처는 어안 렌즈처럼 벌려 크게 보여 준다.
const PM = { me: null, from: null, t0: 0, born: 0, set: '', lens: 0, lensT: 0, mx: 0, my: 0, hover: -1, hl: -1, raf: 0, W: 0, H: 0 };
const REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function mountMap() {
  const cv = $('#pmap');
  if (!cv || !C.pmap || !M.P.xy) return;
  const box = cv.parentElement, W = Math.max(280, box.clientWidth), H = Math.round(Math.min(340, Math.max(240, W * 0.64)));
  const dpr = window.devicePixelRatio || 1;
  cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.height = H + 'px';
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const n = M.P.p.length, pad = 16, bx = new Float32Array(n), by = new Float32Array(n);
  for (let i = 0; i < n; i++) { bx[i] = pad + (W - 2 * pad) * M.P.xy[2 * i] / 9999; by[i] = pad + (H - 2 * pad) * M.P.xy[2 * i + 1] / 9999; }
  const near = new Uint8Array(n); for (const i of C.pmap.near) near[i] = 1;
  const nbs = C.people.map(q => q.i);
  const me = C.pmap.me, now = performance.now();
  const key = nbs.join(',');
  if (!PM.me || REDUCED) { PM.from = null; } else if (Math.hypot(PM.me[0] - me[0], PM.me[1] - me[1]) > 1e-6) { PM.from = PM.me.slice(); PM.t0 = now; }
  if (key !== PM.set) { PM.born = REDUCED ? 0 : now; PM.set = key; }
  PM.me = me.slice(); PM.W = W; PM.H = H; PM.hover = -1; PM.lens = 0; PM.lensT = 0;
  const tip = box.querySelector('.pmap-tip');
  const ease = (t) => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);
  const R = 92;
  function fish(x, y) {
    if (PM.lens < 0.002) return [x, y, 1];
    const dx = x - PM.mx, dy = y - PM.my, d = Math.hypot(dx, dy);
    if (d >= R || d < 1e-6) return [x, y, d < 1e-6 ? 1 + 1.6 * PM.lens : 1];
    const k = 3.2 * PM.lens, t = d / R, f = ((k + 1) * t / (k * t + 1)) / t, g = 1 - t;
    return [PM.mx + dx * f, PM.my + dy * f, 1 + 1.6 * PM.lens * g * g];
  }
  function draw() {
    PM.raf = 0;
    const t = performance.now();
    PM.lens += (PM.lensT - PM.lens) * 0.22;
    if (Math.abs(PM.lensT - PM.lens) < 0.004) PM.lens = PM.lensT;
    let mx = me[0], my = me[1];
    if (PM.from) { const e = ease((t - PM.t0) / 750); mx = PM.from[0] + (me[0] - PM.from[0]) * e; my = PM.from[1] + (me[1] - PM.from[1]) * e; if (e >= 1) PM.from = null; }
    const pop = PM.born ? ease((t - PM.born) / 520) : 1;
    ctx.clearRect(0, 0, W, H);
    let best = -1, bd = 10;
    // 전체 사람
    ctx.fillStyle = 'rgba(52, 72, 79, 0.28)'; ctx.beginPath();
    for (let i = 0; i < n; i++) {
      if (near[i]) continue;
      const [x, y, sc] = fish(bx[i], by[i]), r = 1.5 * sc;
      ctx.moveTo(x + r, y); ctx.arc(x, y, r, 0, 6.2832);
      if (PM.lens > 0.05) { const d = Math.hypot(x - PM.mx, y - PM.my); if (d < bd) { bd = d; best = i; } }
    }
    ctx.fill();
    // 입맛이 가까운 사람
    ctx.fillStyle = 'rgba(42, 91, 176, 0.55)'; ctx.beginPath();
    for (const i of C.pmap.near) {
      const [x, y, sc] = fish(bx[i], by[i]), r = 2.1 * sc;
      ctx.moveTo(x + r, y); ctx.arc(x, y, r, 0, 6.2832);
      if (PM.lens > 0.05) { const d = Math.hypot(x - PM.mx, y - PM.my); if (d < bd) { bd = d; best = i; } }
    }
    ctx.fill();
    const [mex, mey] = fish(pad + (W - 2 * pad) * mx, pad + (H - 2 * pad) * my);
    // 나와 비슷한 6명을 잇는 선
    nbs.forEach((i, r) => {
      const [x, y] = fish(bx[i], by[i]);
      ctx.strokeStyle = i === U.person ? 'rgba(42, 91, 176, 0.95)' : 'rgba(42, 91, 176, 0.45)';
      ctx.lineWidth = i === U.person ? 2.4 : 1.4;
      ctx.beginPath(); ctx.moveTo(mex, mey); ctx.lineTo(mex + (x - mex) * pop, mey + (y - mey) * pop); ctx.stroke();
    });
    nbs.forEach((i, r) => {
      const [x, y, sc] = fish(bx[i], by[i]);
      const on = i === U.person, hl = i === PM.hl, grow = PM.born ? ease((t - PM.born - r * 60) / 420) : 1;
      const rad = (on ? 7.5 : 6) * Math.max(1, sc * 0.8) * (0.2 + 0.8 * grow);
      ctx.beginPath(); ctx.arc(x, y, rad + (hl ? 3 : 0), 0, 6.2832);
      ctx.fillStyle = on ? '#2a5bb0' : '#7f9fd8'; ctx.fill();
      ctx.lineWidth = 2.4; ctx.strokeStyle = '#fff'; ctx.stroke();
      if (hl || on) { ctx.beginPath(); ctx.arc(x, y, rad + 4.5, 0, 6.2832); ctx.lineWidth = 1.6; ctx.strokeStyle = '#2a5bb0'; ctx.stroke(); }
      if (PM.lens > 0.05) { const d = Math.hypot(x - PM.mx, y - PM.my) - 4; if (d < bd) { bd = d; best = i; } }
    });
    // 나
    if (PM.from || PM.born && t - PM.born < 900) {
      const e = PM.from ? ease((t - PM.t0) / 750) : ease((t - PM.born) / 900);
      ctx.beginPath(); ctx.arc(mex, mey, 12 + 22 * e, 0, 6.2832); ctx.strokeStyle = `rgba(224, 59, 51, ${0.45 * (1 - e)})`; ctx.lineWidth = 3; ctx.stroke();
    }
    ctx.beginPath(); ctx.arc(mex, mey, 12.5, 0, 6.2832); ctx.fillStyle = '#e03b33'; ctx.fill();
    ctx.lineWidth = 3; ctx.strokeStyle = '#fff'; ctx.stroke();
    ctx.fillStyle = '#fff'; ctx.font = "800 12px 'Pretendard Variable', Pretendard, sans-serif"; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText('나', mex, mey + 0.5);
    // 마우스 아래 사람
    if (best !== PM.hover) { PM.hover = best; showTip(best); }
    if (best >= 0) { const [x, y] = fish(bx[best], by[best]); tip.style.left = Math.min(W - 150, Math.max(4, x + 10)) + 'px'; tip.style.top = Math.max(4, y - 44) + 'px'; }
    cv.style.cursor = best >= 0 && nbs.includes(best) ? 'pointer' : 'default';
    if (PM.from || Math.abs(PM.lensT - PM.lens) > 0.004 || (PM.born && t - PM.born < 1000)) PM.raf = requestAnimationFrame(draw);
  }
  function showTip(i) {
    if (i < 0) { tip.hidden = true; return; }
    const pr = M.P.p[i];
    tip.innerHTML = `<b>${esc(pr[0])}</b> ${pr[1]}세 <span>${esc(shortRegion(pr[3]))}</span>`;
    tip.hidden = false;
  }
  const ask = () => { if (!PM.raf) PM.raf = requestAnimationFrame(draw); };
  cv.onmousemove = (e) => { const r = cv.getBoundingClientRect(); PM.mx = e.clientX - r.left; PM.my = e.clientY - r.top; PM.lensT = 1; ask(); };
  cv.onmouseleave = () => { PM.lensT = 0; PM.hover = -1; tip.hidden = true; ask(); };
  cv.onclick = () => { if (PM.hover >= 0 && nbs.includes(PM.hover)) { U.person = PM.hover; renderWhy(); } };
  box.parentElement.querySelectorAll('[data-hl]').forEach(b => {
    b.onmouseenter = () => { PM.hl = +b.dataset.hl; ask(); };
    b.onmouseleave = () => { PM.hl = -1; ask(); };
  });
  cancelAnimationFrame(PM.raf); PM.raf = 0; draw();
}
function emptyWhy(m, text) {
  return `<div class="why-empty"><span class="dot ${m}"></span><p>${esc(text)}</p></div>`;
}

// ---------------------------------------------------------------- 표의 근거: 실험 결과
const fmtN = (v) => Number(v).toLocaleString('ko-KR');
// 평가 수 구간 x 다시 평가한 시점마다, 세 기법의 차이가 95% 신뢰구간에서 뚜렷하면 가장 높은 기법
function groupWinner(g) {
  if (g.cb_pop[1] > 0) return 'cb';
  if (g.als_pop[1] > 0) return 'als';
  if (g.cb_pop[2] < 0 && g.als_pop[2] < 0) return 'pop';
  return null;
}
// 트리의 갈래 하나를 "같은 날 · 9~15건" 같은 말로
function ruleText(bounds) {
  const parts = [];
  const g = bounds.gap_days;
  if (g) {
    const a = g[0] === -Infinity ? 0 : Math.ceil(g[0]), b = g[1] === Infinity ? null : Math.floor(g[1]);
    if (b === 0) parts.push('같은 날');
    else if (b === null) parts.push(a <= 1 ? '하루 이상 뒤' : `${fmtN(a)}일 이상 뒤`);
    else parts.push(a === 0 ? `${fmtN(b)}일 이내` : `${fmtN(a)}~${fmtN(b)}일 뒤`);
  }
  const n = bounds.n_train;
  if (n) {
    const lo = n[0] === -Infinity ? null : Math.ceil(n[0]), hi = n[1] === Infinity ? null : Math.floor(n[1]);
    parts.push(lo === null ? `${hi}건 이하` : hi === null ? `${lo}건 이상` : `${lo}~${hi}건`);
  }
  return parts.join(' · ');
}
function treeRules(node, bounds = {}) {
  if (node.leaf) return [{ text: ruleText(bounds), leaf: node.leaf }];
  const b = bounds[node.f] || [-Infinity, Infinity];
  const L = { ...bounds, [node.f]: [b[0], Math.min(b[1], node.t)] }, R = { ...bounds, [node.f]: [Math.max(b[0], node.t), b[1]] };
  return [...treeRules(node.l, L), ...treeRules(node.r, R)];
}
function evidenceHtml(key) {
  const X = META.gap_cross, mx = Math.max(...X.flatMap(g => METHODS.map(m => g[m])));
  let hb = null, hg = null;
  if (key !== 'all') {
    const [r, c] = key.split(',').map(Number);
    if (c > 0) { const n = COLS[c].n; hb = n <= 2 ? '1~2건' : n <= 9 ? '3~9건' : '10건 이상'; hg = r === 0 ? '같은 날' : '하루 이상 뒤'; }
  }
  const BK = [...new Set(X.map(g => g.b))], GP = [...new Set(X.map(g => g.gap))];
  const ROWLAB = { '같은 날': ['같은 날 다시 평가', '표의 같은 날'], '하루 이상 뒤': ['하루 이상 지나 다시 평가', '표의 1~1,129일 뒤, 1,130일 이상 뒤'] };
  const cell = (g) => {
    const w = groupWinner(g), on = g.b === hb && g.gap === hg;
    const bars = METHODS.map(m => `<div class="eb ${m}${m === w ? ' win' : ''}"><span class="el">${SHORT[m]}</span><span class="et"><i style="width:${(100 * g[m] / mx).toFixed(1)}%"></i></span><span class="ev-v">${g[m].toFixed(3)}</span></div>`).join('');
    return `<div class="eg${on ? ' on' : ''}${w ? ' w-' + w : ''}"><div class="eg-h"><b>${w ? METHOD_KO[w] : '뚜렷한 차이 없음'}</b><span><span class="eg-b">평가 ${g.b} · </span>${fmtN(g.users)}명</span></div>${bars}</div>`;
  };
  let grid = `<div class="ex-grid" style="grid-template-columns:auto repeat(${BK.length}, 1fr)"><div></div>` + BK.map(b => `<div class="ex-col">평가 ${b}</div>`).join('');
  for (const gp of GP) {
    const lab = ROWLAB[gp] || [gp, ''];
    grid += `<div class="ex-row"><b>${lab[0]}</b><small>${lab[1]}</small></div>` + BK.map(b => cell(X.find(g => g.b === b && g.gap === gp))).join('');
  }
  grid += '</div>';
  // 선택 기준의 효과: 모두에게 인기 기반을 쓸 때 대비 NDCG@10 변화(%)와 95% 신뢰구간
  const single = META.gap_eval.single[0];
  const CVROWS = [['tree_n_gap_w', '평가 수 + 다음 평가까지의 간격', true], ['tree_all_gap_w', '평가 기록 11가지 + 간격'], ['tree_gap_w', '간격만'],
                  ['tree_all_w', '평가 기록 11가지'], ['tree_n_train_w', '평가 수만']];
  const cv = CVROWS.map(([k, lab, me]) => {
    const c = META.gap_cv[k] || META.tree_cv.rows.find(r => r.k === k);
    return c ? { lab, me, d: c.diff.map(v => 100 * v / single) } : null;
  }).filter(Boolean);
  const lo = Math.min(0, ...cv.map(c => c.d[1])) - 1, hi = Math.max(0, ...cv.map(c => c.d[2])) + 1;
  const xp = (v) => (100 * (v - lo) / (hi - lo)).toFixed(2);
  const cvRows = cv.map(c => {
    const a = Math.min(0, c.d[0]), b = Math.max(0, c.d[0]);
    return `<div class="cv-row${c.me ? ' me' : ''}"><span class="cv-l">${c.lab}${c.me ? ' <em>이 표</em>' : ''}</span>
      <span class="cv-t"><i class="z" style="left:${xp(0)}%"></i><i class="bar ${c.d[0] >= 0 ? 'up' : 'down'}" style="left:${xp(a)}%;width:${(xp(b) - xp(a)).toFixed(2)}%"></i><i class="ci" style="left:${xp(c.d[1])}%;width:${(xp(c.d[2]) - xp(c.d[1])).toFixed(2)}%"></i></span>
      <span class="cv-v">${c.d[0] >= 0 ? '+' : ''}${c.d[0].toFixed(1)}%</span></div>`;
  }).join('');
  const meRel = cv.find(c => c.me);
  const rules = treeRules(META.tree_gap).map(r => `<span class="rule ${r.leaf}">${r.text} <b>${SHORT[r.leaf]}</b></span>`).join('');
  const first = BK[0], w1 = groupWinner(X.find(g => g.b === first && g.gap === GP[0])), w2 = groupWinner(X.find(g => g.b === first && g.gap === GP[1]));
  const title = w1 && w2 && w1 !== w2
    ? `평가가 ${first}이면, 같은 날 다시 올 때는 ${METHOD_KO[w1]}이, 하루 이상 지나서는 ${METHOD_KO[w2]}이 가장 정확했어요`
    : '평가 수와 다시 온 시점에 따라 세 기법의 정확도가 달랐어요';
  return `<h2 id="ev-title">${title}</h2>
    <p class="ev-sub">평가 사용자 ${fmtN(META.gap_eval.n_users)}명이 실제로 다음에 좋아한 요리를 추천 10개 안에 얼마나 앞에 놓았는지 (NDCG@10)</p>
    ${grid}
    <h3 class="ev-h">${meRel ? `이 표대로 고르면 모두에게 인기 기반을 쓸 때보다 ${meRel.d[0].toFixed(1)}% 더 정확했어요` : '기준을 바꿨을 때의 정확도'}</h3>
    <div class="cv">${cvRows}</div>
    <p class="ev-note">${META.gap_eval.folds}겹 교차검증 ${META.gap_eval.reps}회, 가는 선은 95% 신뢰구간. 간격은 마지막 평가일부터 다음 평가일까지 걸린 날 수예요. 간격 없이 평가 기록만 쓰면 오르지 않았어요.</p>
    <h3 class="ev-h">표의 칸을 나눈 규칙 (결정 트리)</h3>
    <div class="rules">${rules}</div>`;
}
function openEvidence(key) {
  $('#ev-body').innerHTML = evidenceHtml(key);
  $('#ev').hidden = false;
  document.body.classList.add('ev-open');
  const on = $('#ev .eg.on');
  if (on) on.scrollIntoView({ block: 'nearest' });
  $('#ev .ev-x').focus();
}
function closeEvidence() {
  if ($('#ev').hidden) return;
  $('#ev').hidden = true;
  document.body.classList.remove('ev-open');
}

// ---------------------------------------------------------------- 예시 사용자 메뉴
function renderPreset() {
  const cur = PRESETS.find(p => p.key === S.preset);
  $('#preset-name').textContent = cur ? (cur.key === 'empty' ? cur.name : '내 냉장고: ' + cur.name) : '예시 사용자';
  $('#preset-list').innerHTML = '<div class="pm-h">내 냉장고</div>' + PRESETS.map(p => (p.key === 'empty' ? '<div class="pm-h">직접 해 보기</div>' : '')
    + `<button role="menuitem" data-preset="${p.key}" class="${p.key === S.preset ? 'on' : ''}">${esc(p.name)}</button>`).join('');
}

let toastTimer = null;
function toast(html, ms = 4200) {
  const t = $('#toast'); t.innerHTML = html; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), ms);
}

// ---------------------------------------------------------------- 동작
function rate(j, v) {
  const before = C.method;
  S.hist.push({ r: j, rating: v, date: nowISO() });
  S.visit = 0; U.rate = null; U.hint = false; U.view = null; U.sel = null; U.person = null; S.preset = null;
  render();
  let msg = `<b>${esc(nm(j))}</b> ${'★'.repeat(v)}`;
  if (before !== C.method) msg += ` <span class="tm ${C.method}">추천 기법이 ${METHOD_KO[C.method]}으로 바뀌었어요</span>`;
  toast(msg);
}
function hide(j) {
  S.hidden.push(j); U.hint = false;
  if (U.sel === j) U.sel = null;
  const li = document.querySelector(`.rec[data-j="${j}"]`);
  const done = () => { render(); toast(`<b>${esc(nm(j))}</b> 숨김 <button class="btn small" data-undo="${j}">되돌리기</button>`, 5000); };
  if (li) { li.classList.add('leaving'); setTimeout(done, 220); } else done();
}
function bind() {
  document.addEventListener('click', (e) => {
    if (!$('#ev').hidden) {                                   // 실험 결과 창: 바깥이나 닫기를 누르면 닫는다
      if (!e.target.closest('.ev-box') || e.target.closest('[data-evclose]')) closeEvidence();
      return;
    }
    const t = e.target.closest('button, [data-person], [data-ev], li.rec');
    if (!t) { closeMenus(); return; }
    const d = t.dataset;
    if (d.ev) { openEvidence(d.ev); return; }
    if (d.want) { U.want.push(d.want); U.sel = null; render(); return; }
    if (d.unwant) { U.want = U.want.filter(id => id !== d.unwant); U.sel = null; render(); return; }
    if (d.add) { S.fridge.add(d.add); S.preset = null; render(); return; }
    if (d.del) { S.fridge.delete(d.del); S.preset = null; render(); return; }
    if (d.c) { U.cat = d.c; renderFridge(); return; }
    if (d.ftab) { U.ftab = d.ftab; renderFridge(); return; }
    if (d.cook) { U.rate = +d.cook; U.sel = +d.cook; U.hint = false; renderRecs(); renderWhy(); return; }
    if (d.cancel) { U.rate = null; renderRecs(); return; }
    if (d.more) { U.more = !U.more; U.sel = null; render(); return; }
    if (d.star) { rate(+d.j, +d.star); return; }
    if (d.hide) { hide(+d.hide); return; }
    if (d.undo) { S.hidden = S.hidden.filter(x => x !== +d.undo); render(); $('#toast').classList.remove('show'); return; }
    if (d.unhide) { S.hidden = S.hidden.filter(x => x !== +d.unhide); render(); return; }
    if (d.visit !== undefined && !t.disabled) { S.visit = +d.visit; U.view = null; U.sel = null; U.person = null; S.preset = null; render(); return; }
    if (d.view !== undefined) { U.view = d.view || null; U.sel = null; render(); return; }
    if (d.sel) { U.sel = +d.sel; renderRecs(); renderWhy(); return; }
    if (d.person) { U.person = +d.person; renderWhy(); return; }
    if (d.hr !== undefined) { S.hist[+d.hr].rating = +d.v; S.preset = null; render(); return; }
    if (d.hfold) { U.histOpen = !U.histOpen; renderHist(); return; }
    if (d.hdel !== undefined) { S.hist.splice(+d.hdel, 1); S.preset = null; U.sel = null; render(); return; }
    if (d.pick) { const j = +d.pick; U.adding = false; U.rate = null; rate(j, 5); return; }
    if (t.id === 'add-btn') { U.adding = true; renderHist(); return; }
    if (t.id === 'preset-btn') { toggleMenu('#preset-list', t); return; }
    if (t.id === 'hidden-btn') { toggleMenu('#hidden-list', t); return; }
    if (d.preset) { const p = PRESETS.find(x => x.key === d.preset); closeMenus(); applyPreset(p); toast(`<b>${esc(p.key === 'empty' ? p.name : '내 냉장고: ' + p.name)}</b>`); return; }
    if (t.matches('li.rec') && !e.target.closest('a')) { U.sel = +d.j; renderRecs(); renderWhy(); }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { closeEvidence(); closeMenus(); if (U.adding) { U.adding = false; renderHist(); } }
    const ev = e.target.closest && e.target.closest('[data-ev]');
    if (ev && ev.tagName !== 'BUTTON' && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openEvidence(ev.dataset.ev); }
    const g = e.target.closest && e.target.closest('[data-person]');
    if (g && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); U.person = +g.dataset.person; renderWhy(); }
  });
  $('#item-search').addEventListener('input', (e) => { U.q = e.target.value; renderFridge(); });
  let rz = null;
  window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(renderWhy, 150); });
}
function toggleMenu(sel, btn) {
  const m = $(sel), open = m.hidden;
  closeMenus();
  m.hidden = !open; btn.setAttribute('aria-expanded', String(open));
}
function closeMenus() {
  document.querySelectorAll('.pop-menu').forEach(m => { m.hidden = true; });
  document.querySelectorAll('[aria-expanded]').forEach(b => b.setAttribute('aria-expanded', 'false'));
}

// ---------------------------------------------------------------- 시작
(async function main() {
  try {
    await load();
    restore();
    bind();
    render();
    $('#loading').classList.add('hide');
    window.__demo = { S, U, M, META, compute, render, applyPreset, PRESETS, get C() { return C; } };   // 점검용
  } catch (err) {
    $('#loading').textContent = '데이터를 불러오지 못했어요: ' + err.message;
    console.error(err);
  }
})();
