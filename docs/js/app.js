// 냉장고 레시피 추천 데모: 화면 상태와 렌더링
import { METHODS, METHOD_KO, FEAT_SHORT, prepare, features, walkTree, foldIn, profileTop, scoreAll, availability, rankCandidates,
         neighbors, reviewTone, bucketOf, foodUrl } from './model.js';
import { drawTree, drawBuckets, drawMap, drawBars, featureRows, resetMap } from './charts.js';

const $ = (s) => document.querySelector(s);
// Food.com 이름은 아포스트로피가 빠져 있다 ("Beth S Melt"). 화면에만 "Beth's Melt"로 되돌린다.
const nm = (j) => M.R.name[j].toLowerCase().replace(/([a-z]) s(?=\s|$)/g, "$1's").replace(/(^|\s)([a-z])/g, (m, a, b) => a + b.toUpperCase());
const esc = (s) => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const KEY = 'recipe-recsys-demo-v1';
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const addDays = (d, k) => { const t = new Date(d + 'T00:00:00Z'); t.setUTCDate(t.getUTCDate() + k); return t.toISOString().slice(0, 10); };
const r2 = (v) => Math.round(v * 100) / 100;

let M, META, ITEMS, PRESETS, LR;
const S = { fridge: {}, staples: true, hist: [], mode: 'auto', allow: 1, minutes: 0, tree: 'w', cat: 'all', q: '' };
let CUR = null;          // 마지막 계산 결과
let DLG = null;          // 열린 대화상자 정보

// ---------------------------------------------------------------- 불러오기
async function load() {
  const j = (f) => fetch('data/' + f).then(r => { if (!r.ok) throw new Error(f + ' ' + r.status); return r.json(); });
  const b = (f) => fetch('data/' + f).then(r => { if (!r.ok) throw new Error(f + ' ' + r.status); return r.arrayBuffer(); });
  const [meta, items, recipes, ingredients, cb, users, lr, presets, yb, ub] = await Promise.all([
    j('meta.json'), j('items.json'), j('recipes.json'), j('ingredients.json'), j('cb.json'), j('users.json'), j('review_lr.json'),
    j('presets.json'), b('item_factors.bin'), b('users.bin')]);
  META = meta; ITEMS = items; PRESETS = presets; LR = lr;
  M = prepare({ meta, items, recipes, ingredients, cb, users, Y: new Float32Array(yb), Un: new Float32Array(ub) });
}

function save() {
  try { localStorage.setItem(KEY, JSON.stringify({ fridge: S.fridge, staples: S.staples, hist: S.hist, mode: S.mode, allow: S.allow, minutes: S.minutes, tree: S.tree })); } catch (e) { /* 저장 불가 환경 */ }
}
function restore() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { saved = null; }
  if (saved) {
    Object.assign(S, saved);
    S.hist = (S.hist || []).filter(h => h.r >= 0 && h.r < M.n);
  } else {
    S.fridge = { ...ITEMS.fridge };
  }
}

// ---------------------------------------------------------------- 계산
function compute() {
  const F = features(S.hist, M);
  const tree = S.tree === 'w' ? META.tree_w : META.tree;
  const walk = walkTree(tree, F.f);
  const method = S.mode === 'auto' ? walk.leaf : S.mode;
  const top = profileTop(F.prof, META.cb.topt);
  const x = foldIn(F.liked, M);
  const scores = scoreAll({ top, x }, M);
  const av = availability(S.fridge, S.staples, M);
  const cand = [];
  for (let j = 0; j < M.n; j++) {
    if (F.seen.has(j) || av.missing[j] > S.allow || !av.usesFridge[j]) continue;
    if (S.minutes && (M.R.min[j] > S.minutes || M.R.min[j] <= 0)) continue;
    cand.push(j);
  }
  const ranks = rankCandidates(cand, scores);
  const nb = neighbors(x, M, 5);
  CUR = { F, tree, walk, method, top, x, scores, av, cand, ranks, nb };
  return CUR;
}

function render() {
  const C = compute();
  renderFridge(C);
  renderRecs(C);
  renderHist();
  renderSide(C);
  save();
}

// ---------------------------------------------------------------- 냉장고
function iconFile(name) { return 'icons/' + name.toLowerCase().replace(/[ -]/g, '_') + '.svg'; }
function itemIcon(it) {
  if (!it.icon) return `<span class="glyph">${esc(it.ko[0])}</span>`;
  return `<img src="${iconFile(it.icon)}" alt="" loading="lazy">`;
}
function fmtQty(it, q) {
  if (!q) return '';
  return `${it.unit === 'g' ? Math.round(q) : r2(q)}${it.unit}`;
}
function renderTabs() {
  const tabs = [['all', '전체'], ['have', '들어 있는 것'], ...Object.entries(ITEMS.cats)];
  $('#cat-tabs').innerHTML = tabs.map(([k, v]) => `<button data-c="${k}" class="${S.cat === k ? 'on' : ''}">${esc(v)}</button>`).join('');
}
let USED = new Set();      // 방금 요리에 쓴 식재료 (잠깐 강조)
function renderFridge() {
  const q = S.q.trim().toLowerCase();
  let list = M.items.map((it, k) => ({ it, k }));
  if (S.cat === 'have') list = list.filter(({ it }) => (S.fridge[it.id] || 0) > 0 || (it.staple && S.staples));
  else if (S.cat !== 'all') list = list.filter(({ it }) => it.cat === S.cat);
  if (q) list = list.filter(({ it }) => it.ko.toLowerCase().includes(q) || it.id.includes(q));
  // 들어 있는 식재료를 앞에 둔다
  // 방금 요리에 쓴 식재료를 맨 앞에, 그다음 들어 있는 식재료를 앞에 둔다
  list.sort((a, b) => (USED.has(b.it.id) - USED.has(a.it.id)) || ((S.fridge[b.it.id] > 0) - (S.fridge[a.it.id] > 0)) || a.k - b.k);
  $('#tiles').innerHTML = list.map(({ it }) => {
    const qv = S.fridge[it.id] || 0, st = it.staple && S.staples;
    const cls = ['tile', qv > 0 || st ? 'has' : '', st ? 'staple' : '', USED.has(it.id) ? 'used' : ''].join(' ');
    const minusBtn = st ? '' : `<button class="minus" data-minus="${it.id}" title="${esc(it.ko)} 줄이기" aria-label="${esc(it.ko)} 줄이기">−</button>`;
    const qty = st ? '늘 있음' : fmtQty(it, qv);
    return `<div class="${cls}" data-id="${it.id}" title="${esc(it.ko)}: 데모 레시피 ${it.n.toLocaleString()}개에 쓰임">
      ${minusBtn}${itemIcon(it)}
      <div class="nm">${esc(it.ko)}</div><div class="qty">${qty}</div></div>`;
  }).join('') || '<p class="sub">맞는 식재료가 없습니다.</p>';
  if (USED.size) document.querySelector('.col-fridge').scrollTo({ top: 0, behavior: 'smooth' });
  USED = new Set();
  const n = M.items.filter(it => (S.fridge[it.id] || 0) > 0).length;
  $('#fridge-count').textContent = `${n}종 들어 있음`;
}

// ---------------------------------------------------------------- 추천
function itemName(k) { return M.items[k].ko.split('(')[0]; }
function ingChips(j, av) {
  const out = [], seenLab = new Set();
  const push = (cls, lab, title) => { const key = cls + lab; if (seenLab.has(key)) return; seenLab.add(key); out.push(`<span class="ing ${cls}" title="${esc(title)}">${esc(lab)}</span>`); };
  for (let p = M.ingPtr[j]; p < M.ingPtr[j + 1]; p++) {
    const g = M.ingIdx[p], L = M.ingItems[g], s = M.raw.ingredients.s[g];
    if (av.ingOk[g]) {
      if (av.ingStapleOnly[g]) { push('st', itemName(L.find(k => M.staple[k])), s); continue; }
      const k = L.filter(k => !M.staple[k] && av.have[k]).sort((a, b) => (S.fridge[M.items[b].id] || 0) - (S.fridge[M.items[a].id] || 0))[0];
      push('', itemName(k), s);
    } else {
      push('miss', (L.length ? itemName(L[0]) : s) + ' 없음', '없는 재료: ' + s);
    }
  }
  return out.join('');
}
function clusterOf(j) { return META.clusters[String(M.R.cl[j])] || null; }
function recIcon(j) { const c = clusterOf(j); return iconFile(c && c.icon ? c.icon : 'fork_and_knife_with_plate'); }
function fmtNum(v) { return Number.isInteger(v) || Math.abs(v) >= 100 ? Math.round(v).toLocaleString() : Math.abs(v) >= 10 ? v.toFixed(1) : (+v.toFixed(3)).toString(); }
function leadText(C) {
  const m = C.method;
  let s = `<b class="${m}">${METHOD_KO[m]}</b> 점수가 높은 순서입니다. 냉장고 재료로 만들 수 있는 후보 ${C.cand.length.toLocaleString()}개에서 골랐습니다.`;
  if ((m === 'cb' || m === 'als') && C.F.f.n_pos === 0) s += ' 아직 4점 이상 평가가 없어 이 기법의 점수가 모두 0이라 인기 순서로 보입니다.';
  return s;
}
function renderRecs(C) {
  const top = C.ranks[C.method].ord.slice(0, 10);
  $('#rec-status').textContent = top.length ? `상위 ${top.length}개` : '';
  $('#rec-why').innerHTML = leadText(C);
  document.querySelectorAll('#mode button').forEach(b => b.classList.toggle('on', b.dataset.m === S.mode));
  if (!top.length) {
    $('#recs').innerHTML = '<li class="empty">냉장고 재료로 만들 수 있는 레시피가 없습니다. 식재료를 더 넣거나 부족한 재료를 늘려 보세요.</li>';
    return;
  }
  const noPref = C.F.f.n_pos === 0;
  $('#recs').innerHTML = top.map((j, i) => {
    const R = M.R, miss = C.av.missing[j], cl = clusterOf(j);
    const rk = METHODS.map(m => `<span class="rk ${m} ${m === C.method ? 'on' : ''}" title="${METHOD_KO[m]} 점수 ${fmtNum(C.scores[m][j])}"><span class="dot ${m}"></span>${{ pop: '인기', cb: '콘텐츠', als: 'ALS' }[m]} ${m !== 'pop' && noPref ? '-' : C.ranks[m].r.get(j).toLocaleString() + '위'}</span>`).join('');
    return `<li class="rec">
      <div class="pic"><img src="${recIcon(j)}" alt=""><span class="no">${i + 1}</span></div>
      <div class="name"><a href="${foodUrl(R.name[j], R.id[j])}" target="_blank" rel="noopener" title="Food.com에서 조리법 보기">${esc(nm(j))}</a>${cl ? `<span class="cat">${esc(cl.ko)}</span>` : ''}</div>
      <div class="acts"><button class="btn dark" data-cook="${j}">요리하기</button><button class="btn" data-rate="${j}">평가만</button></div>
      <div class="meta">${R.min[j] ? `<span>조리 ${R.min[j]}분</span>` : ''}<span>재료 ${R.ing[j].length}개</span>${miss ? `<span class="short">${miss}개 부족</span>` : ''}<span>평가 ${R.cnt[j].toLocaleString()}건</span></div>
      <div class="ings">${ingChips(j, C.av)}</div>
      <div class="ranks">${rk}</div>
    </li>`;
  }).join('');
}

// ---------------------------------------------------------------- 기록
let NEWROW = -1;
function renderHist() {
  const rows = S.hist.map((h, i) => ({ h, i })).sort((a, b) => (b.h.date || '').localeCompare(a.h.date || '') || b.i - a.i);
  $('#hist-count').textContent = `${S.hist.length}건`;
  if (!rows.length) { $('#hist').innerHTML = '<li class="empty">아직 기록이 없습니다. 추천 목록에서 요리하거나, 먹어 본 요리를 찾아 평가해 보세요.</li>'; return; }
  $('#hist').innerHTML = rows.map(({ h, i }) => {
    const p = reviewTone(h.review, LR);
    const tone = p === null ? '<span class="tone none" title="리뷰에 영어 단어가 있으면 긍정 확률을 계산합니다">-</span>'
      : `<span class="tone ${p >= 0.5 ? 'up' : 'down'}" title="리뷰 분류기가 계산한 긍정 확률">긍정 ${(p * 100).toFixed(0)}%</span>`;
    const opts = [5, 4, 3, 2, 1, 0].map(v => `<option value="${v}" ${v === h.rating ? 'selected' : ''}>${v ? '★'.repeat(v) : '별점 없음'}</option>`).join('');
    return `<li data-i="${i}" class="${i === NEWROW ? 'new' : ''}">
      <div class="hn"><b>${esc(nm(h.r))}</b><small>${h.src === 'cook' ? '요리함' : '평가만 함'}</small></div>
      <button class="x" data-del="${i}" title="기록 지우기" aria-label="기록 지우기">×</button>
      <div class="hf"><input type="date" data-f="date" value="${esc(h.date || '')}" aria-label="날짜">
        <select data-f="rating" aria-label="별점">${opts}</select>
        <input type="text" data-f="review" value="${esc(h.review || '')}" placeholder="리뷰" aria-label="리뷰">${tone}</div></li>`;
  }).join('');
  NEWROW = -1;
}

// ---------------------------------------------------------------- 추천 기법과 그래프
function routeHtml(C) {
  const steps = C.walk.path.map(p => {
    const [lab, unit] = FEAT_SHORT[p.node.f] || [p.node.f, ''];
    return `<span class="st">${esc(lab)} ${fmtNum(C.F.f[p.node.f])}${unit} ${p.left ? '≤' : '>'} ${fmtNum(p.node.t)}${unit}</span>`;
  });
  steps.push(`<span class="end ${C.walk.leaf}">${METHOD_KO[C.walk.leaf]}</span>`);
  return steps.join('<span class="ar">→</span>');
}
let TAB = 'nb';
function renderSide(C) {
  const m = C.method, auto = S.mode === 'auto';
  const treeName = S.tree === 'w' ? '가중 트리' : '가중치 없는 트리';
  $('#method-badge').innerHTML = `<span class="badge ${m}">${METHOD_KO[m]}</span><span class="sub">${auto ? `내 사용자 특성으로 ${treeName}가 고른 기법` : `직접 고른 기법입니다. ${treeName}는 ${METHOD_KO[C.walk.leaf]}을 고릅니다.`}</span>`;
  $('#route').innerHTML = routeHtml(C);
  document.querySelectorAll('#tree-kind button').forEach(b => b.classList.toggle('on', b.dataset.t === S.tree));
  drawTree($('#tree'), C.tree, C.walk, C.F.f);
  const key = S.tree === 'w' ? 'tree_all_w' : 'tree_all';
  const row = META.tree_cv.rows.find(r => r.k === key);
  $('#tree-note').innerHTML = `라벨을 만들 수 있는 사용자 ${META.tree_cv.n_usable.toLocaleString()}명으로 학습한 깊이 3 Decision Tree입니다. 교차검증에서 이 트리로 고른 기법의 NDCG@10은 ${row.ndcg[0].toFixed(4)}로, 모든 사용자에게 인기 기반을 쓸 때(${META.tree_cv.single[0].toFixed(4)})보다 ${(-row.rel * 100).toFixed(1)}% 낮았습니다${row.diff[1] <= 0 && row.diff[2] >= 0 ? '. 차이의 95% 신뢰구간은 0을 포함합니다' : '. 차이의 95% 신뢰구간이 0보다 아래입니다'}.`;
  const used = new Set(C.walk.path.map(p => p.node.f));
  $('#feat').innerHTML = featureRows(C.F.f, used).map(r => `<tr class="${r.used ? 'used' : ''}"><td>${esc(r.ko)}</td><td class="src">${esc(r.k)}</td><td class="v">${fmtNum(r.v)}</td></tr>`).join('');

  const b = bucketOf(C.F.f.n_train);
  drawBuckets($('#bucket'), META.buckets, b, C.F.f.n_train, m);
  const bb = META.buckets.find(x => x.b === b);
  $('#bucket-note').innerHTML = (bb
    ? `평가 ${b}건 구간 사용자 ${bb.users.toLocaleString()}명의 평균: 인기 기반 ${bb.pop.toFixed(4)}, 콘텐츠 기반 ${bb.cb.toFixed(4)}, 협업 필터링 ${bb.als.toFixed(4)}. `
    : '평가 기록이 없으면 인기 기반만 쓸 수 있습니다. ') + '평가가 1~2건이면 인기 기반이 뚜렷하게 앞서고, 기록이 쌓일수록 협업 필터링이 따라붙습니다.';

  document.querySelectorAll('#side-tabs button').forEach(t => t.classList.toggle('on', t.dataset.tab === TAB));
  $('#pane-nb').hidden = TAB !== 'nb'; $('#pane-dist').hidden = TAB !== 'dist';
  if (TAB === 'nb') {
    drawMap($('#map'), M.users, C.nb);
    if (C.nb) {
      $('#neighbors').innerHTML = C.nb.top.map(i => {
        const u = M.users, liked = u.liked[i].slice(0, 3).map(j => nm(j));
        return `<li><span class="who">사용자 ${u.id[i]}</span><span class="sim">유사도 ${C.nb.sims[i].toFixed(3)}</span>${liked.length ? `<span class="rn">평가 ${u.n[i]}건. 좋아한 요리: ${liked.map(esc).join(', ')}</span>` : ''}</li>`;
      }).join('');
    } else {
      $('#neighbors').innerHTML = '<li class="none">4점 이상 평가가 생기면 내 기록으로 ALS 사용자 요인을 계산해 가장 비슷한 학습 사용자 5명을 찾습니다.</li>';
    }
    $('#map-note').textContent = `회색 점은 학습 구간에서 4점 이상 평가가 5건 이상인 사용자 ${M.users.id.length.toLocaleString()}명의 ALS 요인(${M.rank}차원)을 PCA로 펼친 지도입니다. 내 요인은 평가할 때마다 브라우저에서 다시 풉니다.`;
  } else {
    const rc = [5, 4, 3, 2, 1, 0].map(v => ({ k: 'r' + v, label: v ? `${'★'.repeat(v)}` : '별점 없음', v: S.hist.filter(h => h.rating === v).length, color: v >= 4 ? '#2b8a55' : v === 0 ? '#9fb0b6' : '#dd8420' }));
    drawBars($('#dist-rating'), rc, { lw: 7, fmt: v => v + '건' });
    const tc = [...C.F.topics.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8)
      .map(([c, v]) => ({ k: 'c' + c, label: META.clusters[String(c)] ? META.clusters[String(c)].ko : '군집 ' + c, v, color: '#6f86b8' }));
    drawBars($('#dist-cluster'), tc, { lw: 11, fmt: v => v + '개', empty: '4점 이상 준 요리가 아직 없습니다' });
    const pt = profileTop(C.F.prof, 10).map(([t, w]) => ({ k: 't' + t, label: M.raw.cb.ko[t], v: w, color: '#2b8a55' }));
    drawBars($('#dist-terms'), pt, { lw: 12, empty: '4점 이상 준 요리가 아직 없습니다' });
  }
}

let toastTimer = null;
function toast(html) {
  const t = $('#toast'); t.innerHTML = html; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 4200);
}

// ---------------------------------------------------------------- 대화상자 (요리하고 평가 / 평가만)
function usePlan(j) {
  // 재료마다 냉장고에서 가장 많이 남은 대응 식재료를 하나 골라, 식재료별 기본 사용량(use)을 더한다
  const plan = new Map(), missing = [];
  const av = CUR.av;
  for (let p = M.ingPtr[j]; p < M.ingPtr[j + 1]; p++) {
    const g = M.ingIdx[p], L = M.ingItems[g];
    if (!av.ingOk[g]) { missing.push(M.raw.ingredients.s[g]); continue; }
    if (av.ingStapleOnly[g]) continue;
    const k = L.filter(k => !M.staple[k] && av.have[k]).sort((a, b) => (S.fridge[M.items[b].id] || 0) - (S.fridge[M.items[a].id] || 0))[0];
    const it = M.items[k];
    plan.set(it.id, Math.min(S.fridge[it.id] || 0, r2((plan.get(it.id) || 0) + it.use)));
  }
  return { plan, missing };
}
function openDialog(j, kind, editIndex = null) {
  const existing = editIndex !== null ? S.hist[editIndex] : null;
  DLG = { j, kind, editIndex };
  $('#dlg-title').textContent = nm(j);
  $('#dlg-sub').textContent = kind === 'cook' ? '요리에 쓴 양만큼 냉장고에서 뺍니다. 원본 데이터에 재료의 양이 없어서 식재료마다 정한 1회 사용량을 넣어 두었고, 고칠 수 있습니다.' : '먹어 본 요리를 평가합니다. 냉장고는 그대로입니다.';
  if (kind === 'cook') {
    const { plan, missing } = usePlan(j);
    DLG.plan = plan;
    $('#dlg-use').innerHTML = `<table class="use-list">${[...plan.entries()].map(([id, a]) => {
      const it = M.items[M.itemIndex[id]];
      return `<tr><td>${itemIcon(it)}${esc(it.ko)}</td><td><input type="number" min="0" step="any" data-use="${id}" value="${a}" aria-label="${esc(it.ko)} 사용량"> ${esc(it.unit)}</td><td class="sub">남은 양 ${fmtQty(it, S.fridge[id] || 0)}</td></tr>`;
    }).join('')}</table>${missing.length ? `<p class="sub">없는 재료: ${missing.map(esc).join(', ')}</p>` : ''}`;
  } else {
    $('#dlg-use').innerHTML = '';
  }
  const last = S.hist.reduce((d, h) => (h.date && h.date > d ? h.date : d), '');
  $('#dlg-date').value = existing ? existing.date : (last ? addDays(last, 7) : today());
  $('#dlg-review').value = existing ? existing.review : '';
  const rv = existing ? existing.rating : 5;
  document.querySelectorAll('#dlg-stars input').forEach(r => { r.checked = +r.value === rv; });
  syncStars();
  updateTone();
  $('#dlg').showModal();
}
function syncStars() {
  const v = +(document.querySelector('#dlg-stars input:checked') || { value: 5 }).value;
  document.querySelectorAll('#dlg-stars label.st').forEach((l, k) => l.classList.toggle('lit', v > 0 && k < v));
  document.querySelector('#dlg-stars label.zero').classList.toggle('lit', v === 0);
}
function updateTone() {
  const p = reviewTone($('#dlg-review').value, LR);
  $('#dlg-tone').innerHTML = p === null ? '영어 단어가 있으면 긍정 확률을 계산합니다' : `리뷰 분류기 긍정 확률 <b>${(p * 100).toFixed(1)}%</b>`;
}
function closeDialog(ok) {
  if (!ok || !DLG) { DLG = null; return; }
  const rating = +document.querySelector('#dlg-stars input:checked').value;
  const entry = { r: DLG.j, rating, review: $('#dlg-review').value.trim(), date: $('#dlg-date').value || today(), src: DLG.kind };
  const usedTxt = [];
  if (DLG.kind === 'cook') {
    document.querySelectorAll('#dlg-use input[data-use]').forEach(inp => {
      const id = inp.dataset.use, a = Math.max(0, +inp.value || 0);
      if (a > 0) { USED.add(id); const it = M.items[M.itemIndex[id]]; usedTxt.push(`${it.ko} ${fmtQty(it, a)}`); }
      S.fridge[id] = Math.max(0, r2((S.fridge[id] || 0) - a));
      if (S.fridge[id] === 0) delete S.fridge[id];
    });
  }
  const before = CUR ? CUR.method : null;
  const dup = S.hist.findIndex(h => h.r === DLG.j);
  if (DLG.editIndex !== null) { S.hist[DLG.editIndex] = { ...S.hist[DLG.editIndex], ...entry, src: S.hist[DLG.editIndex].src }; NEWROW = DLG.editIndex; }
  else if (dup >= 0) { S.hist[dup] = entry; NEWROW = dup; }
  else { S.hist.push(entry); NEWROW = S.hist.length - 1; }
  const name = nm(DLG.j);
  DLG = null;
  render();
  const after = CUR.method;
  let msg = `<b>${esc(name)}</b> 기록 완료. 평가 ${S.hist.length}건이 되었습니다.`;
  if (usedTxt.length) msg += ` 냉장고에서 ${usedTxt.map(esc).join(', ')}을 뺐습니다.`;
  if (S.mode === 'auto' && before && before !== after) msg += ` 추천 기법이 <b>${METHOD_KO[after]}</b>(으)로 바뀌었습니다.`;
  toast(msg);
}

// ---------------------------------------------------------------- 레시피 검색 (평가 추가)
function searchRecipes(q) {
  q = q.trim().toLowerCase();
  if (q.length < 2) { $('#search-results').innerHTML = ''; return; }
  const out = [];
  for (let j = 0; j < M.n && out.length < 15; j++) if (M.nameLC[j].includes(q)) out.push(j);
  $('#search-results').innerHTML = out.map(j => `<li data-pick="${j}">${esc(nm(j))} <span>평가 ${M.R.cnt[j].toLocaleString()}건, ${M.R.min[j] || '?'}분</span></li>`).join('')
    || '<li class="muted">찾는 레시피가 없습니다</li>';
}

// ---------------------------------------------------------------- 이 데모는
function aboutHtml() {
  const s = META.source, c = META.counts, a = META.als;
  return `<ul>
  <li>보고서와 같은 학습 구간(평가 ${s.n_train.toLocaleString()}건)과 같은 설정으로 클러스터에서 모델을 다시 만들어 내보냈습니다. 다시 만든 ALS의 추천 목록은 보고서 본실험 결과와 표본 300명에서 ${(s.checks.recs_als.overlap * 100).toFixed(0)}% 일치합니다.</li>
  <li><b>인기 기반</b>: 학습 구간에서 4점 이상 평가를 많이 받은 순서.</li>
  <li><b>콘텐츠 기반</b>: 좋아한(4점 이상) 레시피의 재료·태그 TF-IDF 벡터를 더해 프로필을 만들고, 상위 ${META.cb.topt}개 항목으로 레시피 벡터와 내적합니다.</li>
  <li><b>협업 필터링</b>: Spark MLlib ALS(rank ${a.rank}, alpha ${a.alpha}, reg ${a.reg})의 레시피 요인을 고정하고, 내 평가로 사용자 요인을 브라우저에서 바로 풉니다. Spark가 사용자 요인을 갱신하는 식과 같으며, 표본 500명에서 Spark 요인과의 최대 차이는 ${s.checks.foldin.max_abs_diff.toExponential(1)}입니다.</li>
  <li><b>선택 기준</b>: 사용자 특성 11개로 기법을 고르는 깊이 3 Decision Tree(보고서 그림 18). 교차검증에서 인기 기반 단일 적용을 넘지 못했다는 보고서의 결론도 함께 보여 줍니다.</li>
  <li><b>리뷰 어조</b>: 리뷰 본문 분류기(로지스틱 회귀, 같은 설정으로 다시 학습, 검증 AUC ${META.review.auc_demo.toFixed(4)})가 영어 리뷰의 긍정 확률을 계산합니다. 별점 없이 리뷰만 남기면 Food.com의 0점과 같이 선호 신호로 쓰지 않습니다.</li>
  <li><b>재료</b>: Food.com 재료 문자열을 한국 마트 식재료 ${M.items.length}개에 대응시켰습니다(재료 등장 ${(c.coverage * 100).toFixed(1)}% 대응). 데모 레시피는 학습 구간에서 ${c.min_cnt}건 이상 평가받고 재료가 모두 대응되는 ${c.recipes.toLocaleString()}개입니다.</li>
  <li>원본 데이터에 재료의 양이 없어 요리 1회에 쓰는 양은 식재료마다 정한 기본값이며, 요리할 때 바꿀 수 있습니다.</li>
  </ul>`;
}

// ---------------------------------------------------------------- 이벤트
function bind() {
  renderTabs();
  $('#cat-tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; S.cat = b.dataset.c; renderTabs(); renderFridge(); });
  $('#item-search').addEventListener('input', e => { S.q = e.target.value; renderFridge(); });
  $('#tiles').addEventListener('click', e => {
    const minus = e.target.closest('[data-minus]');
    if (minus) {
      const it = M.items[M.itemIndex[minus.dataset.minus]];
      S.fridge[it.id] = Math.max(0, r2((S.fridge[it.id] || 0) - it.step));
      if (!S.fridge[it.id]) delete S.fridge[it.id];
      render(); return;
    }
    const t = e.target.closest('.tile'); if (!t) return;
    const it = M.items[M.itemIndex[t.dataset.id]];
    if (it.staple && S.staples) return;
    S.fridge[it.id] = r2((S.fridge[it.id] || 0) + it.step);
    render();
  });
  $('#staples').addEventListener('change', e => { S.staples = e.target.checked; render(); });
  $('#fridge-example').addEventListener('click', () => { S.fridge = { ...ITEMS.fridge }; render(); });
  $('#fridge-pantry').addEventListener('click', () => { for (const id of ITEMS.pantry) if (!(S.fridge[id] > 0)) S.fridge[id] = M.items[M.itemIndex[id]].step; render(); });
  $('#fridge-clear').addEventListener('click', () => { S.fridge = {}; render(); });
  $('#mode').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; S.mode = b.dataset.m; render(); });
  $('#tree-kind').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; S.tree = b.dataset.t; render(); });
  $('#allow').addEventListener('change', e => { S.allow = +e.target.value; render(); });
  $('#minutes').addEventListener('change', e => { S.minutes = +e.target.value; render(); });
  $('#recs').addEventListener('click', e => {
    const c = e.target.closest('[data-cook]'), r = e.target.closest('[data-rate]');
    if (c) openDialog(+c.dataset.cook, 'cook'); else if (r) openDialog(+r.dataset.rate, 'rate');
  });
  $('#hist').addEventListener('change', e => {
    const tr = e.target.closest('[data-i]'); if (!tr) return;
    const h = S.hist[+tr.dataset.i], f = e.target.dataset.f;
    if (f === 'rating') h.rating = +e.target.value; else if (f === 'date') h.date = e.target.value; else if (f === 'review') h.review = e.target.value;
    render();
  });
  $('#hist').addEventListener('click', e => { const d = e.target.closest('[data-del]'); if (!d) return; S.hist.splice(+d.dataset.del, 1); render(); });
  $('#hist-clear').addEventListener('click', () => { S.hist = []; render(); });
  let tmr = null;
  $('#recipe-search').addEventListener('input', e => { clearTimeout(tmr); tmr = setTimeout(() => searchRecipes(e.target.value), 120); });
  $('#search-results').addEventListener('click', e => {
    const li = e.target.closest('[data-pick]'); if (!li) return;
    const j = +li.dataset.pick, ix = S.hist.findIndex(h => h.r === j);
    $('#search-results').innerHTML = ''; $('#recipe-search').value = '';
    openDialog(j, 'rate', ix >= 0 ? ix : null);
  });
  $('#dlg-review').addEventListener('input', updateTone);
  $('#dlg-stars').addEventListener('change', syncStars);
  $('#side-tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; TAB = b.dataset.tab; renderSide(CUR); });
  document.querySelectorAll('[data-ex]').forEach(b => b.addEventListener('click', () => { $('#dlg-review').value = b.dataset.ex; updateTone(); }));
  $('#dlg').addEventListener('close', () => closeDialog($('#dlg').returnValue === 'ok'));
  $('#preset').innerHTML = '<option value="">불러오기</option>' + PRESETS.map((p, i) => `<option value="${i}">${esc(p.name)}</option>`).join('');
  $('#preset').addEventListener('change', e => {
    if (e.target.value === '') return;
    const p = PRESETS[+e.target.value];
    S.hist = p.h.map(h => ({ ...h }));
    e.target.value = '';
    render();
    toast(`예시 사용자 <b>${esc(p.name)}</b>의 기록 ${p.h.length}건을 불러왔습니다. ${esc(p.desc)}.`);
  });
  $('#btn-about').addEventListener('click', () => { $('#about-body').innerHTML = aboutHtml(); $('#about').showModal(); });
  let rz = null;
  window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { resetMap(); renderSide(CUR); }, 200); });
}

// ---------------------------------------------------------------- 시작
(async function main() {
  try {
    await load();
    restore();
    $('#staples').checked = S.staples;
    $('#allow').value = String(S.allow);
    $('#minutes').value = String(S.minutes);
    bind();
    render();
    $('#loading').classList.add('hide');
    window.__demo = { S, M, META, compute, render };          // 점검용
  } catch (err) {
    $('#loading').textContent = '데이터를 불러오지 못했습니다: ' + err.message;
    console.error(err);
  }
})();
