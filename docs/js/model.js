// 추천 계산: 보고서의 PySpark 코드(recsys_common.py, 20_experiment.py, 30_tree.py)를 브라우저용으로 옮긴 것.
// 모든 값은 demo/build_data.py가 만든 docs/data 파일에서 읽는다.

export const METHODS = ['pop', 'cb', 'als'];
export const METHOD_KO = { pop: '인기 기반', cb: '콘텐츠 기반', als: '협업 필터링(ALS)' };
export const FEAT_KO = {
  n_train: ['평가 수', '평가 기록'], n_pos: ['4점 이상 평가 수', '평가 기록'], mean_rating: ['평균 별점(0점 제외)', '평가 기록'],
  avg_log_pop: ['평가한 레시피 인기도 log(1+평가 수) 평균', '평가 기록'], span_days: ['첫 평가~마지막 평가 일수', '평가 기록'],
  mean_review_len: ['리뷰 평균 글자 수', '리뷰 본문'], n_terms: ['프로필 항목 수', '레시피 텍스트'], conc: ['프로필 집중도', '레시피 텍스트'],
  n_topics: ['좋아한 음식 범주 수', '레시피 군집'], topic_entropy: ['음식 범주 엔트로피', '레시피 군집'], top_topic_share: ['가장 많이 좋아한 범주 비중', '레시피 군집'],
};

// 트리 마디와 설명 문장에 쓰는 짧은 이름과 단위
export const FEAT_SHORT = {
  n_train: ['평가 수', '건'], n_pos: ['4점 이상 평가', '건'], mean_rating: ['평균 별점', '점'], avg_log_pop: ['요리 인기도', ''],
  span_days: ['활동 기간', '일'], mean_review_len: ['리뷰 길이', '자'], n_terms: ['프로필 항목', '개'], conc: ['프로필 집중도', ''],
  n_topics: ['좋아한 범주 수', '개'], topic_entropy: ['범주 다양성', ''], top_topic_share: ['최다 범주 비중', ''],
};

const DAY = 86400000;

// ---------------------------------------------------------------- 데이터 준비
export function prepare(raw) {
  const R = raw.recipes, n = R.id.length, rank = raw.meta.als.rank;
  const M = { raw, n, rank, R };
  // 레시피별 재료 (Food.com 재료 문자열 번호)
  M.ingPtr = new Int32Array(n + 1);
  R.ing.forEach((L, j) => { M.ingPtr[j + 1] = M.ingPtr[j] + L.length; });
  M.ingIdx = Int32Array.from(R.ing.flat());
  M.ingItems = raw.ingredients.items;                       // 재료 문자열 -> 대응 식재료 번호 목록
  M.items = raw.items.list;
  M.itemIndex = Object.fromEntries(M.items.map((it, k) => [it.id, k]));
  M.staple = Uint8Array.from(M.items.map(it => (it.staple ? 1 : 0)));
  // 콘텐츠 기반: 레시피 벡터 = 재료·태그 유무 x IDF 를 길이 1로 정규화 (ItemTerms.matrix와 같다)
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
  // 단어 -> 레시피 역색인 (프로필 상위 항목만으로 점수를 빠르게 계산)
  const V = idf.length, cnt = new Int32Array(V + 1);
  for (const t of M.tIdx) cnt[t + 1]++;
  for (let t = 0; t < V; t++) cnt[t + 1] += cnt[t];
  M.invPtr = cnt; M.invRec = new Int32Array(M.tIdx.length); M.invW = new Float32Array(M.tIdx.length);
  const fill = Int32Array.from(cnt.subarray(0, V));
  for (let j = 0; j < n; j++) for (let p = M.tPtr[j]; p < M.tPtr[j + 1]; p++) {
    const t = M.tIdx[p], q = fill[t]++; M.invRec[q] = j; M.invW[q] = M.tW[p];
  }
  M.Y = raw.Y; M.YtY = raw.meta.als.YtY;
  M.logCnt = Float32Array.from(R.cnt, c => Math.log1p(c));
  M.nameLC = R.name.map(s => s.toLowerCase());
  M.Un = raw.Un; M.users = raw.users;
  return M;
}

// ---------------------------------------------------------------- 사용자 특성 (20_experiment.py 6단계와 같은 정의)
export function features(hist, M) {
  const f = { n_train: hist.length, n_pos: 0, mean_rating: 0, avg_log_pop: 0, span_days: 0, mean_review_len: 0,
              n_terms: 0, conc: 0, n_topics: 0, topic_entropy: 0, top_topic_share: 0 };
  const liked = [], seen = new Set();
  let rs = 0, rn = 0, lp = 0, rl = 0, tmin = Infinity, tmax = -Infinity;
  for (const h of hist) {
    seen.add(h.r);
    if (h.rating >= 4) { f.n_pos++; liked.push(h.r); }
    if (h.rating > 0) { rs += h.rating; rn++; }
    lp += M.logCnt[h.r];
    rl += (h.review || '').length;
    const t = Date.parse(h.date);
    if (!Number.isNaN(t)) { tmin = Math.min(tmin, t); tmax = Math.max(tmax, t); }
  }
  if (hist.length) {
    f.mean_rating = rn ? rs / rn : 0;
    f.avg_log_pop = lp / hist.length;
    f.span_days = Number.isFinite(tmin) ? Math.round((tmax - tmin) / DAY) : 0;
    f.mean_review_len = rl / hist.length;
  }
  // 콘텐츠 기반 프로필: 좋아한 레시피 벡터의 합
  const prof = new Map();
  for (const j of liked) for (let p = M.tPtr[j]; p < M.tPtr[j + 1]; p++) prof.set(M.tIdx[p], (prof.get(M.tIdx[p]) || 0) + M.tW[p]);
  let s1 = 0, s2 = 0;
  for (const w of prof.values()) { s1 += w; s2 += w * w; }
  f.n_terms = prof.size; f.conc = s1 > 0 ? s2 / (s1 * s1) : 0;
  // 좋아한 레시피의 군집 분포
  const tc = new Map();
  for (const j of liked) { const c = M.R.cl[j]; if (c >= 0) tc.set(c, (tc.get(c) || 0) + 1); }
  const tot = [...tc.values()].reduce((a, b) => a + b, 0);
  if (tot) {
    f.n_topics = tc.size;
    for (const v of tc.values()) { const p = v / tot; f.topic_entropy -= p * Math.log(p); f.top_topic_share = Math.max(f.top_topic_share, p); }
  }
  return { f, liked, seen, prof, topics: tc };
}

// 결정 트리 따라가기: 지나간 마디와 도착한 잎(기법) 반환
export function walkTree(node, f) {
  const path = [];
  while (!node.leaf) {
    const left = f[node.f] <= node.t;
    path.push({ node, left });
    node = left ? node.l : node.r;
  }
  return { leaf: node.leaf, path, node };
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
export function scoreAll(state, M) {
  const n = M.n, out = {};
  out.pop = Float32Array.from(M.R.pos);
  const cb = new Float32Array(n);
  for (const [t, w] of state.top) for (let q = M.invPtr[t]; q < M.invPtr[t + 1]; q++) cb[M.invRec[q]] += w * M.invW[q];
  out.cb = cb;
  const als = new Float32Array(n), x = state.x, k = M.rank;
  if (x) for (let j = 0; j < n; j++) { let s = 0; for (let a = 0; a < k; a++) s += x[a] * M.Y[j * k + a]; als[j] = s; }
  out.als = als;
  return out;
}

// ---------------------------------------------------------------- 냉장고로 만들 수 있는지
// 재료마다 대응 식재료 중 하나라도 있으면 갖춘 것. 기본 재료(staple)는 설정이 켜져 있으면 늘 있다.
export function availability(fridge, staplesOn, M) {
  const have = new Uint8Array(M.items.length);
  M.items.forEach((it, k) => { if ((fridge[it.id] || 0) > 0 || (staplesOn && M.staple[k])) have[k] = 1; });
  const nIng = M.ingItems.length, ingOk = new Uint8Array(nIng), ingStapleOnly = new Uint8Array(nIng);
  for (let g = 0; g < nIng; g++) {
    const L = M.ingItems[g];
    let ok = 0, nonStapleHave = 0;
    for (const k of L) if (have[k]) { ok = 1; if (!M.staple[k]) nonStapleHave = 1; }
    ingOk[g] = ok; ingStapleOnly[g] = ok && !nonStapleHave ? 1 : 0;
  }
  const missing = new Uint8Array(M.n), usesFridge = new Uint8Array(M.n);
  for (let j = 0; j < M.n; j++) {
    let miss = 0, uses = 0;
    for (let p = M.ingPtr[j]; p < M.ingPtr[j + 1]; p++) {
      const g = M.ingIdx[p];
      if (!ingOk[g]) miss++; else if (!ingStapleOnly[g]) uses = 1;
    }
    missing[j] = Math.min(miss, 255); usesFridge[j] = uses;
  }
  return { have, ingOk, ingStapleOnly, missing, usesFridge };
}

// 후보를 세 기법으로 각각 정렬해 순위를 매긴다 (점수가 같으면 인기 순서 = 데이터의 레시피 순서)
export function rankCandidates(cand, scores) {
  const ranks = {};
  for (const m of METHODS) {
    const s = scores[m];
    const ord = cand.slice().sort((a, b) => (s[b] - s[a]) || (a - b));
    const r = new Map(); ord.forEach((j, i) => r.set(j, i + 1));
    ranks[m] = { ord, r };
  }
  return ranks;
}

// ---------------------------------------------------------------- 비슷한 사용자 (요인 코사인 유사도)와 지도 좌표
export function neighbors(x, M, k = 5) {
  if (!x) return null;
  const r = M.rank, nrm = Math.hypot(...x);
  if (nrm < 1e-9) return null;
  const xn = x.map(v => v / nrm), m = M.users.id.length, sims = new Float32Array(m);
  for (let i = 0; i < m; i++) { let s = 0; for (let a = 0; a < r; a++) s += xn[a] * M.Un[i * r + a]; sims[i] = s; }
  const top = Array.from(sims.keys()).sort((a, b) => sims[b] - sims[a]).slice(0, k);
  const { mean, comps } = M.raw.meta.map;
  const xy = comps.map(c => c.reduce((s, cv, a) => s + cv * (xn[a] - mean[a]), 0));
  return { top, sims, xy };
}

// ---------------------------------------------------------------- 리뷰 어조 (15_review_text.py의 로지스틱 회귀)
export function reviewTone(text, lr) {
  const uni = (text || '').toLowerCase().split(/[^a-z]+/).filter(w => w.length >= 2);
  if (!uni.length) return null;
  const toks = uni.concat(uni.slice(1).map((w, i) => uni[i] + ' ' + w));
  let z = lr.b, hit = 0;
  for (const t of toks) { const w = lr.w[t]; if (w !== undefined) { z += w; hit++; } }
  if (!hit) return null;
  return 1 / (1 + Math.exp(-z));
}

// 평가 수 구간 (20_experiment.py와 같은 경계)
export function bucketOf(n) {
  if (n <= 0) return null;
  if (n === 1) return '1'; if (n === 2) return '2'; if (n <= 4) return '3-4'; if (n <= 9) return '5-9';
  if (n <= 19) return '10-19'; if (n <= 49) return '20-49'; return '50+';
}

export function foodUrl(name, id) {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  return `https://www.food.com/recipe/${slug}-${id}`;
}
