// 추천 계산: 보고서의 PySpark 코드(recsys_common.py, 20_experiment.py, 36_tree_recency.py)를 브라우저용으로 옮긴 것.
// 모든 값은 demo/build_data.py, demo/build_people.py가 만든 docs/data 파일에서 읽는다.

export const METHODS = ['pop', 'cb', 'als'];
export const METHOD_KO = { pop: '인기 기반', cb: '콘텐츠 기반', als: '협업 필터링' };
const DAY = 86400000;

// ---------------------------------------------------------------- 데이터 준비
export function prepare(raw) {
  const R = raw.recipes, n = R.id.length, rank = raw.meta.als.rank;
  const M = { raw, n, rank, R };
  M.ingPtr = new Int32Array(n + 1);
  R.ing.forEach((L, j) => { M.ingPtr[j + 1] = M.ingPtr[j] + L.length; });
  M.ingIdx = Int32Array.from(R.ing.flat());
  M.ingItems = raw.ingredients.items;                        // 재료 문자열 -> 대응 식재료 번호 목록
  M.items = raw.items.list;
  M.itemIndex = Object.fromEntries(M.items.map((it, k) => [it.id, k]));
  M.staple = Uint8Array.from(M.items.map(it => (it.staple ? 1 : 0)));
  // 콘텐츠 기반: 레시피 벡터 = 재료·태그 유무 x IDF 를 길이 1로 정규화
  const idf = raw.cb.idf;
  M.tPtr = new Int32Array(n + 1);
  R.t.forEach((L, j) => { M.tPtr[j + 1] = M.tPtr[j] + L.length; });
  M.tIdx = Int32Array.from(R.t.flat());
  M.tW = new Float32Array(M.tIdx.length);
  for (let j = 0; j < n; j++) {
    let s = 0;
    for (let p = M.tPtr[j]; p < M.tPtr[j + 1]; p++) s += idf[M.tIdx[p]] ** 2;
    const nr = Math.sqrt(s) || 1;
    for (let p = M.tPtr[j]; p < M.tPtr[j + 1]; p++) M.tW[p] = idf[M.tIdx[p]] / nr;
  }
  const V = idf.length, cnt = new Int32Array(V + 1);
  for (const t of M.tIdx) cnt[t + 1]++;
  for (let t = 0; t < V; t++) cnt[t + 1] += cnt[t];
  M.invPtr = cnt; M.invRec = new Int32Array(M.tIdx.length); M.invW = new Float32Array(M.tIdx.length);
  const fill = Int32Array.from(cnt.subarray(0, V));
  for (let j = 0; j < n; j++) for (let p = M.tPtr[j]; p < M.tPtr[j + 1]; p++) {
    const t = M.tIdx[p], q = fill[t]++; M.invRec[q] = j; M.invW[q] = M.tW[p];
  }
  M.termLabel = raw.cb.ko.map(s => String(s).replace(/\s*\(.*\)\s*$/, ''));
  M.Y = raw.Y; M.YtY = raw.meta.als.YtY;
  M.nameLC = R.name.map(s => s.toLowerCase());
  // 비슷한 사람 후보 (가상 인물과 짝지은 학습 사용자)
  M.P = raw.people; M.PU = raw.PU;
  M.likers = new Map();
  M.P.liked.forEach((L, i) => { for (const j of L) { if (!M.likers.has(j)) M.likers.set(j, []); M.likers.get(j).push(i); } });
  return M;
}

// ---------------------------------------------------------------- 내 기록에서 계산하는 값
export function features(hist, nowISO, M) {
  const liked = [], seen = new Set();
  let last = null;
  for (const h of hist) {
    seen.add(h.r);
    if (h.rating >= 4) liked.push(h.r);
    if (!last || h.date > last) last = h.date;
  }
  const gap = last ? Math.round((Date.parse(nowISO) - Date.parse(last)) / DAY) : null;
  // 콘텐츠 기반 프로필: 좋아한(4점 이상) 레시피 벡터의 합
  const prof = new Map();
  for (const j of liked) for (let p = M.tPtr[j]; p < M.tPtr[j + 1]; p++) prof.set(M.tIdx[p], (prof.get(M.tIdx[p]) || 0) + M.tW[p]);
  return { n: hist.length, liked, seen, last, gap, prof };
}

// 다음 평가까지의 간격(마지막 평가일부터 다음 평가일까지의 날 수)을 추가한 선택 기준 (평가 수 + 간격, 가중 트리). 기록이 없으면 인기 기반만 쓸 수 있다.
export function chooseMethod(tree, f) {
  if (!f.n) return { leaf: 'pop', path: [] };
  const x = { n_train: f.n, gap_days: f.gap };
  const path = [];
  let node = tree;
  while (!node.leaf) { const left = x[node.f] <= node.t; path.push({ f: node.f, t: node.t, left }); node = left ? node.l : node.r; }
  return { leaf: node.leaf, path };
}

// ---------------------------------------------------------------- 협업 필터링: 새 사용자의 요인 (Spark ALS 암묵적 피드백의 사용자 갱신식)
// (YᵀY + alpha Σ y yᵀ + reg·n I) x = (1 + alpha) Σ y,  y: 4점 이상 준 레시피의 요인, n: 그 수
export function foldIn(liked, M) {
  const k = M.rank, { alpha, reg } = M.raw.meta.als, n = liked.length;
  if (!n) return null;
  const A = M.YtY.map(r => r.slice()), b = new Float64Array(k);
  for (const j of liked) {
    const y = M.Y.subarray(j * k, j * k + k);
    for (let a = 0; a < k; a++) { b[a] += (1 + alpha) * y[a]; for (let c = 0; c < k; c++) A[a][c] += alpha * y[a] * y[c]; }
  }
  for (let a = 0; a < k; a++) A[a][a] += reg * n;
  return cholSolve(A, b);
}
function cholSolve(A, b) {
  const n = b.length, L = Array.from({ length: n }, () => new Float64Array(n));
  for (let i = 0; i < n; i++) for (let j = 0; j <= i; j++) {
    let s = A[i][j];
    for (let p = 0; p < j; p++) s -= L[i][p] * L[j][p];
    L[i][j] = i === j ? Math.sqrt(Math.max(s, 1e-12)) : s / L[j][j];
  }
  const z = new Float64Array(n), x = new Float64Array(n);
  for (let i = 0; i < n; i++) { let s = b[i]; for (let p = 0; p < i; p++) s -= L[i][p] * z[p]; z[i] = s / L[i][i]; }
  for (let i = n - 1; i >= 0; i--) { let s = z[i]; for (let p = i + 1; p < n; p++) s -= L[p][i] * x[p]; x[i] = s / L[i][i]; }
  return x;
}

// ---------------------------------------------------------------- 세 기법의 점수
export function profileTop(prof, topt) {
  return [...prof.entries()].sort((a, b) => b[1] - a[1] || a[0] - b[0]).slice(0, topt);
}
export function scoreAll(top, x, M) {
  const n = M.n, out = {};
  out.pop = Float32Array.from(M.R.pos);
  const cb = new Float32Array(n);
  for (const [t, w] of top) for (let q = M.invPtr[t]; q < M.invPtr[t + 1]; q++) cb[M.invRec[q]] += w * M.invW[q];
  out.cb = cb;
  const als = new Float32Array(n), k = M.rank;
  if (x) for (let j = 0; j < n; j++) { let s = 0; for (let a = 0; a < k; a++) s += x[a] * M.Y[j * k + a]; als[j] = s; }
  out.als = als;
  return out;
}

// ---------------------------------------------------------------- 냉장고로 만들 수 있는지
// 재료마다 대응 식재료 중 하나라도 있으면 갖춘 것. 소금·후추·설탕·식용유·물은 늘 있다고 본다.
export function availability(fridge, M) {
  const have = new Uint8Array(M.items.length);
  M.items.forEach((it, k) => { if (fridge.has(it.id) || M.staple[k]) have[k] = 1; });
  const nIng = M.ingItems.length, ingOk = new Uint8Array(nIng), ingStapleOnly = new Uint8Array(nIng);
  for (let g = 0; g < nIng; g++) {
    let ok = 0, nonStaple = 0;
    for (const k of M.ingItems[g]) if (have[k]) { ok = 1; if (!M.staple[k]) nonStaple = 1; }
    ingOk[g] = ok; ingStapleOnly[g] = ok && !nonStaple ? 1 : 0;
  }
  const missing = new Uint8Array(M.n), need = new Uint8Array(M.n), usesFridge = new Uint8Array(M.n), missG = new Int32Array(M.n).fill(-1);
  const mgs = [], buy = new Set();
  // 없는 재료를 채우려면 살 식재료: 재료 문자열마다 대응 식재료 가운데 기본양념이 아닌 첫 번째 (화면의 '없음' 표시와 같음)
  const rep = (g) => { const L = M.ingItems[g]; const k = L.find(x => !M.staple[x]); return k === undefined ? L[0] : k; };
  for (let j = 0; j < M.n; j++) {
    let uses = 0;
    mgs.length = 0;
    for (let p = M.ingPtr[j]; p < M.ingPtr[j + 1]; p++) {
      const g = M.ingIdx[p];
      if (!ingOk[g]) { if (!mgs.includes(g)) mgs.push(g); } else if (!ingStapleOnly[g]) uses = 1;
    }
    missing[j] = Math.min(mgs.length, 255); usesFridge[j] = uses;   // 없는 재료 가짓수
    buy.clear(); for (const g of mgs) buy.add(rep(g));
    need[j] = Math.min(buy.size, 255);                               // 더 사야 할 식재료 수
    if (mgs.length === 1) missG[j] = mgs[0];                         // 하나만 없는 요리의 그 재료
  }
  return { have, ingOk, ingStapleOnly, missing, need, usesFridge, missG };
}

// 하나만 없는 요리를 채워 줄 식재료: 지금 목록(위에서 show개)에 새로 들어올 요리가 많은 순, 같으면 더 만들 수 있는 요리가 많은 순
export function keyItems(av, skip, scores, ranked, M, show = 8, k = 8) {
  const s = scores, last = ranked.length >= show ? ranked[show - 1] : -1;
  const enters = (j) => last < 0 || s[j] > s[last] || (s[j] === s[last] && j < last);
  const by = new Map();
  for (let j = 0; j < M.n; j++) {
    if (av.missG[j] < 0 || skip(j)) continue;
    for (const it of new Set(M.ingItems[av.missG[j]])) {
      if (M.staple[it]) continue;
      let e = by.get(it); if (!e) { e = { it, n: 0, top: 0, best: -1 }; by.set(it, e); }
      e.n++; if (enters(j)) e.top++;
      if (e.best < 0 || s[j] > s[e.best] || (s[j] === s[e.best] && j < e.best)) e.best = j;
    }
  }
  return [...by.values()].sort((a, b) => b.top - a.top || b.n - a.n || a.it - b.it).slice(0, k);
}

// 후보를 세 기법으로 각각 정렬한다 (점수가 같으면 인기 순서 = 데이터의 레시피 순서)
export function rankCandidates(cand, scores) {
  const ranks = {};
  for (const m of METHODS) {
    const s = scores[m];
    ranks[m] = cand.slice().sort((a, b) => (s[b] - s[a]) || (a - b));
  }
  return ranks;
}

// 레시피에 들어가는 식재료 (재료 문자열마다 대표 식재료 하나, 소금 같은 기본 재료 제외)
export function recipeItems(j, M) {
  const out = new Set();
  for (let p = M.ingPtr[j]; p < M.ingPtr[j + 1]; p++) {
    const L = M.ingItems[M.ingIdx[p]];
    const k = L.find(x => !M.staple[x]);
    if (k !== undefined) out.add(k);
  }
  return out;
}

// ---------------------------------------------------------------- 비슷한 사람과 사람 지도
// 사람 지도(people.json의 xy)는 학습 사용자 6,000명의 ALS 사용자 요인을 코사인 거리의 t-SNE로 펼친 것이다.
// 나와 ALS 요인의 코사인 유사도가 큰 NEAR명을 '입맛이 가까운 사람'으로 추리고, 그 안에서
// 같은 요리를 좋아했는지(덜 알려진 요리일수록 무겁게)와 코사인 유사도를 더한 점수로 6명을 고른다.
// 지도에서 내 자리는 코사인 유사도가 가장 큰 PLACE_K명의 자리를 유사도로 가중 평균한 곳이다.
export const NEAR = 300, PLACE_K = 10;
export function nearest(x, M) {
  if (!x) return null;
  const r = M.rank, nrm = Math.hypot(...x);
  if (nrm < 1e-12) return null;
  const m = M.P.p.length, cos = new Float64Array(m);
  for (let i = 0; i < m; i++) { let s = 0; for (let a = 0; a < r; a++) s += x[a] * M.PU[i * r + a]; cos[i] = s / nrm; }
  const order = Array.from(cos.keys()).sort((a, b) => cos[b] - cos[a] || a - b);
  return { cos, order };
}
export function similarPeople(liked, x, M, k = 6, nb = nearest(x, M)) {
  if (!liked.length || !nb) return null;
  const r = M.rank, P = M.P;
  const w = new Map(liked.map(j => [j, Math.log(1 + 3000 / Math.max(1, M.R.pos[j]))]));
  const sh = new Map();
  for (const [j, wj] of w) for (const i of (M.likers.get(j) || [])) sh.set(i, (sh.get(i) || 0) + wj);
  const score = (i) => (sh.get(i) || 0) + nb.cos[i];
  const cand = nb.order.slice(0, Math.min(NEAR, nb.order.length));
  const top = cand.slice().sort((a, b) => score(b) - score(a) || a - b).slice(0, k);
  const unit = (j) => { const y = M.Y.subarray(j * r, j * r + r); const q = Math.hypot(...y) || 1; return Array.from(y, v => v / q); };
  return top.map(i => {
    const theirs = P.liked[i];
    const shared = liked.filter(j => theirs.includes(j)).sort((a, b) => w.get(b) - w.get(a));
    let pair = null;
    if (!shared.length) {           // 같은 요리가 없으면, 함께 좋아한 사람이 가장 많이 겹치는(요인이 가장 가까운) 두 요리
      let best = -2;
      for (const a of liked) { const ua = unit(a); for (const b of theirs) { const ub = unit(b); const c = ua.reduce((s, v, t) => s + v * ub[t], 0); if (c > best) { best = c; pair = [a, b]; } } }
    }
    return { i, score: score(i), cos: nb.cos[i], shared, pair };
  });
}
export function mapPlace(nb, M, k = PLACE_K) {
  if (!nb || !M.P.xy) return null;
  let sx = 0, sy = 0, sw = 0;
  for (const i of nb.order.slice(0, k)) {
    const wi = Math.max(nb.cos[i], 0.01);
    sx += wi * M.P.xy[2 * i]; sy += wi * M.P.xy[2 * i + 1]; sw += wi;
  }
  return [sx / sw / 9999, sy / sw / 9999];
}

// 인기 기반: 이 요리를 4점 이상 준 사람 (비슷한 사람 후보 가운데)
export function likersOf(j, M, k = 6) {
  const L = (M.likers.get(j) || []).slice();
  L.sort((a, b) => ((a * 2654435761) >>> 0) % 9973 - ((b * 2654435761) >>> 0) % 9973);
  return { list: L.slice(0, k), total: L.length };
}

// 콘텐츠 기반: 내 프로필과 이 레시피가 함께 가진 재료·태그와 그 기여도
export function cbExplain(top, j, liked, M) {
  const pw = new Map(top);
  const terms = [];
  for (let p = M.tPtr[j]; p < M.tPtr[j + 1]; p++) {
    const t = M.tIdx[p];
    if (pw.has(t)) terms.push({ t, c: pw.get(t) * M.tW[p] });
  }
  terms.sort((a, b) => b.c - a.c);
  const has = (l, t) => { for (let p = M.tPtr[l]; p < M.tPtr[l + 1]; p++) if (M.tIdx[p] === t) return true; return false; };
  for (const x of terms) x.from = liked.filter(l => has(l, x.t));
  return terms;
}

export function foodUrl(name, id) {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  return `https://www.food.com/recipe/${slug}-${id}`;
}
