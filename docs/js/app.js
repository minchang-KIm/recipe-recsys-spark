// 냉장고 레시피 추천 데모: 화면 상태와 렌더링
import { METHODS, METHOD_KO, prepare, features, walkTree, foldIn, profileTop, scoreAll, availability, rankCandidates,
         neighbors, reviewTone, bucketOf, foodUrl } from './model.js';
import { drawTree, drawBuckets, drawMap, drawBars, featureRows, resetMap } from './charts.js';

const $ = (s) => document.querySelector(s);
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

// ---------------------------------------------------------------- 왼쪽: 냉장고
function itemIcon(it) {
  if (!it.icon) return `<span class="glyph">${esc(it.ko[0])}</span>`;
  const f = it.icon.toLowerCase().replace(/[ -]/g, '_');
  return `<img src="icons/${f}.svg" alt="" loading="lazy">`;
}
function fmtQty(it, q) {
  if (!q) return '';
  return `${it.unit === 'g' ? Math.round(q) : r2(q)}${it.unit}`;
}
function renderTabs() {
  const tabs = [['all', '전체'], ['have', '있는 것'], ...Object.entries(ITEMS.cats)];
  $('#cat-tabs').innerHTML = tabs.map(([k, v]) => `<button data-c="${k}" class="${S.cat === k ? 'on' : ''}">${esc(v)}</button>`).join('');
}
function renderFridge() {
  const q = S.q.trim().toLowerCase();
  let list = M.items.map((it, k) => ({ it, k }));
  if (S.cat === 'have') list = list.filter(({ it }) => (S.fridge[it.id] || 0) > 0 || (it.staple && S.staples));
  else if (S.cat !== 'all') list = list.filter(({ it }) => it.cat === S.cat);
  if (q) list = list.filter(({ it }) => it.ko.toLowerCase().includes(q) || it.id.includes(q));
  $('#tiles').innerHTML = list.map(({ it }) => {
    const qv = S.fridge[it.id] || 0, st = it.staple && S.staples;
    const cls = ['tile', qv > 0 || st ? 'has' : '', st ? 'staple' : ''].join(' ');
    const minusBtn = st ? '' : `<button class="minus" data-minus="${it.id}" title="줄이기">−</button>`;
    const qty = st ? '늘 있음' : fmtQty(it, qv);
    return `<div class="${cls}" data-id="${it.id}" title="${esc(it.ko)} · 데모 레시피 ${it.n.toLocaleString()}개에 쓰임">
      ${minusBtn}${itemIcon(it)}
      <div class="nm">${esc(it.ko)}</div><div class="qty">${qty}</div></div>`;
  }).join('') || '<p class="muted">맞는 식재료가 없습니다.</p>';
  const n = M.items.filter(it => (S.fridge[it.id] || 0) > 0).length;
  $('#fridge-count').textContent = `${n}종 보관 중`;
}

// ---------------------------------------------------------------- 가운데: 추천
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
      push('miss', L.length ? itemName(L[0]) : s, '없음: ' + s);
    }
  }
  return out.join('');
}
function whyText(C) {
  const m = C.method, auto = S.mode === 'auto';
  const steps = C.walk.path.map(p => `${p.node.f} ${fmtNum(C.F.f[p.node.f])} ${p.left ? '≤' : '>'} ${fmtNum(p.node.t)}`).join(' → ');
  let s = `지금 추천: <b class="${m}">${METHOD_KO[m]}</b> · `;
  s += auto ? `${S.tree === 'w' ? '가중 트리' : '가중치 없는 트리'}가 배정 (${steps})` : '직접 고른 기법';
  if ((m === 'cb' || m === 'als') && C.F.f.n_pos === 0) s += '<br>4점 이상 평가가 아직 없어 이 기법의 점수가 모두 0입니다. 같은 점수끼리는 인기 순서로 정렬됩니다.';
  return s;
}
function fmtNum(v) { return Number.isInteger(v) || Math.abs(v) >= 100 ? Math.round(v).toLocaleString() : Math.abs(v) >= 10 ? v.toFixed(1) : (+v.toFixed(3)).toString(); }
function renderRecs(C) {
  const top = C.ranks[C.method].ord.slice(0, 10);
  $('#rec-status').textContent = `후보 ${C.cand.length.toLocaleString()}개 중 상위 ${top.length}개`;
  $('#rec-why').innerHTML = whyText(C);
  document.querySelectorAll('#mode button').forEach(b => b.classList.toggle('on', b.dataset.m === S.mode));
  if (!top.length) {
    $('#recs').innerHTML = '<li class="empty">냉장고 재료로 만들 수 있는 레시피가 없습니다. 재료를 더 넣거나 \'부족한 재료\'를 늘려 보세요.</li>';
    return;
  }
  $('#recs').innerHTML = top.map((j, i) => {
    const R = M.R, miss = C.av.missing[j];
    const noPref = C.F.f.n_pos === 0;
    const rk = METHODS.map(m => `<span class="${m} ${m === C.method ? 'on' : ''}" title="${METHOD_KO[m]} 점수 ${fmtNum(C.scores[m][j])}">${{ pop: '인기', cb: '콘텐츠', als: 'ALS' }[m]} ${m !== 'pop' && noPref ? '-' : C.ranks[m].r.get(j) + '위'}</span>`).join('');
    const cl = META.clusters[String(R.cl[j])];
    return `<li class="rec">
      <span class="no">${i + 1}</span>
      <div class="title"><a href="${foodUrl(R.name[j], R.id[j])}" target="_blank" rel="noopener" title="Food.com에서 조리법 보기">${esc(R.name[j])}</a></div>
      <div class="acts"><button class="primary" data-cook="${j}">요리하고 평가</button><button data-rate="${j}">평가만</button></div>
      <div class="meta">${R.min[j] ? R.min[j] + '분 · ' : ''}재료 ${R.ing[j].length}개${miss ? ` · <b style="color:var(--miss)">부족 ${miss}개</b>` : ''} · 평가 ${R.cnt[j].toLocaleString()}건(4점 이상 ${R.pos[j].toLocaleString()}) ${cl ? '· ' + esc(cl.ko) : ''}</div>
      <div class="ings">${ingChips(j, C.av)}</div>
      <div class="ranks">${rk}</div>
    </li>`;
  }).join('');
}

// ---------------------------------------------------------------- 기록
function renderHist() {
  const rows = S.hist.map((h, i) => ({ h, i })).sort((a, b) => (b.h.date || '').localeCompare(a.h.date || '') || b.i - a.i);
  $('#hist-count').textContent = `${S.hist.length}건`;
  if (!rows.length) { $('#hist').innerHTML = '<tr><td colspan="6" class="muted">아직 기록이 없습니다. 추천 목록에서 요리하거나, 레시피를 찾아 평가해 보세요.</td></tr>'; return; }
  $('#hist').innerHTML = rows.map(({ h, i }) => {
    const p = reviewTone(h.review, LR);
    const tone = p === null ? '<span class="muted">-</span>' : `<span title="긍정 확률">${(p * 100).toFixed(0)}%</span>`;
    const opts = [5, 4, 3, 2, 1, 0].map(v => `<option value="${v}" ${v === h.rating ? 'selected' : ''}>${v ? v + '점' : '별점 없음'}</option>`).join('');
    return `<tr data-i="${i}">
      <td><input type="date" data-f="date" value="${esc(h.date || '')}"></td>
      <td class="nm" title="${h.src === 'cook' ? '요리함' : '평가만 함'}">${esc(M.R.name[h.r])}</td>
      <td><select data-f="rating">${opts}</select></td>
      <td><input type="text" data-f="review" value="${esc(h.review || '')}" placeholder="리뷰"></td>
      <td>${tone}</td>
      <td><button class="x" data-del="${i}" title="기록 삭제">×</button></td></tr>`;
  }).join('');
}

// ---------------------------------------------------------------- 오른쪽: 그래프
function renderSide(C) {
  const m = C.method;
  $('#method-badge').innerHTML = `<span class="badge ${m}">${METHOD_KO[m]}</span><span class="muted">${S.mode === 'auto' ? '선택 기준이 배정한 기법' : '직접 고른 기법 (트리 배정: ' + METHOD_KO[C.walk.leaf] + ')'}</span>`;
  document.querySelectorAll('#tree-kind button').forEach(b => b.classList.toggle('on', b.dataset.t === S.tree));
  drawTree($('#tree'), C.tree, C.walk, C.F.f);
  const key = S.tree === 'w' ? 'tree_all_w' : 'tree_all';
  const row = META.tree_cv.rows.find(r => r.k === key);
  $('#tree-note').innerHTML = `라벨이 있는 사용자 ${META.tree_cv.n_usable.toLocaleString()}명으로 학습한 깊이 3 트리(특성 11개). 5묶음 교차검증에서 이 방식의 NDCG@10은 ${row.ndcg[0].toFixed(4)}로, 모든 사용자에게 인기 기반을 쓸 때(${META.tree_cv.single[0].toFixed(4)})보다 ${(-row.rel * 100).toFixed(1)}% 낮았습니다${row.diff[1] <= 0 && row.diff[2] >= 0 ? '(차이의 95% 신뢰구간이 0을 포함)' : '(차이의 95% 신뢰구간이 0 아래)'}.`;
  const used = new Set(C.walk.path.map(p => p.node.f));
  $('#feat').innerHTML = featureRows(C.F.f, used).map(r => `<tr class="${r.used ? 'used' : ''}"><td>${esc(r.k)}</td><td class="src">${esc(r.ko)}</td><td class="v">${fmtNum(r.v)}</td></tr>`).join('');

  const b = bucketOf(C.F.f.n_train);
  drawBuckets($('#bucket'), META.buckets, b, C.F.f.n_train, m);
  const bb = META.buckets.find(x => x.b === b);
  $('#bucket-note').innerHTML = (bb
    ? `내 평가 수 구간 <b>${b}</b>에서 보고서의 평가 사용자 ${bb.users.toLocaleString()}명 평균 NDCG@10: 인기 ${bb.pop.toFixed(4)}, 콘텐츠 ${bb.cb.toFixed(4)}, ALS ${bb.als.toFixed(4)}. `
    : '평가 기록이 없으면 인기 기반만 쓸 수 있습니다. ') + '평가 1~2건은 인기 기반이 뚜렷하게 높았고, 10건 이상은 ALS 평균이 조금 높았지만 차이의 신뢰구간이 0을 포함했습니다(보고서 2-6-3).';

  drawMap($('#map'), M.users, C.nb);
  if (C.nb) {
    $('#neighbors').innerHTML = C.nb.top.map(i => {
      const u = M.users, liked = u.liked[i].slice(0, 3).map(j => M.R.name[j]);
      return `<li><b>사용자 ${u.id[i]}</b> · 평가 ${u.n[i]}건 · 유사도 ${C.nb.sims[i].toFixed(3)}${liked.length ? `<br><span class="rn">좋아한 요리: ${liked.map(esc).join(', ')}</span>` : ''}</li>`;
    }).join('');
  } else {
    $('#neighbors').innerHTML = '<li class="muted" style="list-style:none">4점 이상 평가가 생기면 내 ALS 요인을 계산해 비슷한 사용자를 찾습니다.</li>';
  }
  $('#map-note').textContent = `회색 점: 학습 구간에서 4점 이상 평가가 5건 이상인 사용자 ${M.users.id.length.toLocaleString()}명의 ALS 요인(${M.rank}차원)을 PCA로 펼친 지도(두 축 설명 비율 ${(META.map.explained[0] * 100).toFixed(0)}%+${(META.map.explained[1] * 100).toFixed(0)}%). 빨간 점: 내 기록으로 브라우저에서 구한 요인, 파란 점: 코사인 유사도 상위 5명.`;

  const rc = [5, 4, 3, 2, 1, 0].map(v => ({ k: 'r' + v, label: v ? `${v}점` : '별점 없음(0점)', v: S.hist.filter(h => h.rating === v).length, color: v >= 4 ? '#2e8b57' : v === 0 ? '#98a2b3' : '#d9822b' }));
  drawBars($('#dist-rating'), rc, { lw: 110, bh: 17, fmt: v => v + '건' });
  const tc = [...C.F.topics.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8)
    .map(([c, v]) => ({ k: 'c' + c, label: META.clusters[String(c)] ? META.clusters[String(c)].ko : '군집 ' + c, v, color: '#6d7fcc' }));
  drawBars($('#dist-cluster'), tc, { lw: 170, fmt: v => v + '개', empty: '4점 이상 준 요리가 아직 없습니다' });
  const pt = profileTop(C.F.prof, 10).map(([t, w]) => ({ k: 't' + t, label: M.raw.cb.ko[t], v: w, color: '#2e8b57' }));
  drawBars($('#dist-terms'), pt, { lw: 200, empty: '4점 이상 준 요리가 아직 없습니다' });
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
  $('#dlg-title').textContent = M.R.name[j];
  $('#dlg-sub').textContent = kind === 'cook' ? '요리에 쓴 만큼 냉장고에서 뺍니다. 원본 데이터에는 재료의 양이 없어서, 식재료마다 정한 1회 사용량을 기본값으로 넣었습니다.' : '먹어 보지 않은 요리도 평가할 수 있습니다. 냉장고 재료는 그대로입니다.';
  if (kind === 'cook') {
    const { plan, missing } = usePlan(j);
    DLG.plan = plan;
    $('#dlg-use').innerHTML = `<table class="use-list">${[...plan.entries()].map(([id, a]) => {
      const it = M.items[M.itemIndex[id]];
      return `<tr><td>${esc(it.ko)}</td><td><input type="number" min="0" step="any" data-use="${id}" value="${a}"> ${esc(it.unit)}</td><td class="muted">남은 양 ${fmtQty(it, S.fridge[id] || 0)}</td></tr>`;
    }).join('')}</table>${missing.length ? `<p class="muted">없는 재료: ${missing.map(esc).join(', ')}</p>` : ''}`;
  } else {
    $('#dlg-use').innerHTML = '';
  }
  const last = S.hist.reduce((d, h) => (h.date && h.date > d ? h.date : d), '');
  $('#dlg-date').value = existing ? existing.date : (last ? addDays(last, 7) : today());
  $('#dlg-review').value = existing ? existing.review : '';
  const rv = existing ? existing.rating : 5;
  document.querySelectorAll('#dlg-stars input').forEach(r => { r.checked = +r.value === rv; });
  updateTone();
  $('#dlg').showModal();
}
function updateTone() {
  const p = reviewTone($('#dlg-review').value, LR);
  $('#dlg-tone').innerHTML = p === null ? '영어 단어가 있으면 긍정 확률을 계산합니다' : `리뷰 분류기 긍정 확률 <b>${(p * 100).toFixed(1)}%</b>`;
}
function closeDialog(ok) {
  if (!ok || !DLG) { DLG = null; return; }
  const rating = +document.querySelector('#dlg-stars input:checked').value;
  const entry = { r: DLG.j, rating, review: $('#dlg-review').value.trim(), date: $('#dlg-date').value || today(), src: DLG.kind };
  if (DLG.kind === 'cook') {
    document.querySelectorAll('#dlg-use input[data-use]').forEach(inp => {
      const id = inp.dataset.use, a = Math.max(0, +inp.value || 0);
      S.fridge[id] = Math.max(0, r2((S.fridge[id] || 0) - a));
      if (S.fridge[id] === 0) delete S.fridge[id];
    });
  }
  const dup = S.hist.findIndex(h => h.r === DLG.j);
  if (DLG.editIndex !== null) S.hist[DLG.editIndex] = { ...S.hist[DLG.editIndex], ...entry, src: S.hist[DLG.editIndex].src };
  else if (dup >= 0) S.hist[dup] = entry;
  else S.hist.push(entry);
  DLG = null;
  render();
}

// ---------------------------------------------------------------- 레시피 검색 (평가 추가)
function searchRecipes(q) {
  q = q.trim().toLowerCase();
  if (q.length < 2) { $('#search-results').innerHTML = ''; return; }
  const out = [];
  for (let j = 0; j < M.n && out.length < 15; j++) if (M.nameLC[j].includes(q)) out.push(j);
  $('#search-results').innerHTML = out.map(j => `<li data-pick="${j}">${esc(M.R.name[j])} <span>평가 ${M.R.cnt[j].toLocaleString()}건 · ${M.R.min[j] || '?'}분</span></li>`).join('')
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
    const tr = e.target.closest('tr[data-i]'); if (!tr) return;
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
  document.querySelectorAll('[data-ex]').forEach(b => b.addEventListener('click', () => { $('#dlg-review').value = b.dataset.ex; updateTone(); }));
  $('#dlg').addEventListener('close', () => closeDialog($('#dlg').returnValue === 'ok'));
  $('#preset').innerHTML = '<option value="">선택</option>' + PRESETS.map((p, i) => `<option value="${i}">${esc(p.name)}</option>`).join('');
  $('#preset').addEventListener('change', e => {
    if (e.target.value === '') return;
    const p = PRESETS[+e.target.value];
    S.hist = p.h.map(h => ({ ...h }));
    e.target.value = '';
    render();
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
