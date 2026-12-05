// D3로 그리는 오른쪽 그래프들. 상태가 바뀔 때마다 다시 호출된다.
// 그래프 좌표 1단위 = 화면 1px이 되도록 viewBox를 컨테이너 너비에 맞추고, 글자 크기는 문서 기본 글자 크기(rem)에 비례시킨다.
/* global d3 */
import { METHOD_KO, FEAT_KO, FEAT_SHORT } from './model.js';

export const COL = { pop: '#dd8420', cb: '#2b8a55', als: '#2a5fb0', me: '#e0413a', ink: '#1e2a32', steel: '#5b6870', mist: '#8d999f', line: '#cfd9d8' };
const SHORT = { pop: '인기 기반', cb: '콘텐츠 기반', als: '협업 필터링' };
const rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
export const fmt = (v) => (Number.isInteger(v) || Math.abs(v) >= 100 ? d3.format(',.0f')(v) : Math.abs(v) >= 10 ? d3.format('.1f')(v) : d3.format('.3~f')(v));
export const fmtFeat = (k, v) => fmt(v) + (FEAT_SHORT[k] ? FEAT_SHORT[k][1] : '');

function svgIn(el, w, h) {
  const root = d3.select(el);
  let svg = root.select('svg');
  if (svg.empty()) svg = root.append('svg');
  svg.attr('viewBox', `0 0 ${w} ${h}`).attr('width', w).attr('height', h);
  return svg;
}
const widthOf = (el, d) => Math.max(280, Math.round(el.clientWidth || d));

// ---------------------------------------------------------------- 결정 트리와 지나간 길
export function drawTree(el, tree, walk, f) {
  const R = rem(), W = widthOf(el, 600), levels = depth(tree);
  const rowH = 5.1 * R, nodeH = 2.75 * R, leafH = 2.05 * R, top = nodeH / 2 + 2;
  const H = Math.round(top + levels * rowH + leafH / 2 + 4);
  const svg = svgIn(el, W, H);
  const onPath = new Set(walk.path.map(p => p.node));
  const choose = new Map(walk.path.map(p => [p.node, p.left]));
  const end = walk.node.leaf, endCol = COL[end];
  const nodes = [], links = [];
  (function lay(nd, x0, x1, lv, parent, side) {
    const x = (x0 + x1) / 2, y = top + lv * rowH;
    const me = { nd, x, y, lv, slot: x1 - x0 };
    nodes.push(me);
    if (parent) links.push({ a: parent, b: me, side, on: onPath.has(parent.nd) && choose.get(parent.nd) === (side === 'l') });
    if (!nd.leaf) { lay(nd.l, x0, x, lv + 1, me, 'l'); lay(nd.r, x, x1, lv + 1, me, 'r'); }
  })(tree, 0, W, 0, null, null);

  // 연결선: 내가 지나간 길은 배정된 기법 색의 굵은 선
  const lk = svg.selectAll('g.lk').data(links).join(e => { const g = e.append('g').attr('class', 'lk'); g.append('path'); g.append('text'); return g; });
  lk.sort((a, b) => a.on - b.on);
  lk.each(function (d) {
    const g = d3.select(this), y0 = d.a.y + nodeH / 2, y1 = d.b.y - (d.b.nd.leaf ? leafH : nodeH) / 2;
    g.select('path').attr('d', `M${d.a.x},${y0} C${d.a.x},${(y0 + y1) / 2} ${d.b.x},${(y0 + y1) / 2} ${d.b.x},${y1}`)
      .attr('fill', 'none').attr('stroke-linecap', 'round')
      .transition().duration(400).attr('stroke', d.on ? endCol : COL.line).attr('stroke-width', d.on ? 0.42 * R : 0.12 * R);
    g.select('text').attr('x', d.b.x + (d.side === 'l' ? -0.45 * R : 0.45 * R)).attr('y', y1 - 0.35 * R)
      .attr('text-anchor', d.side === 'l' ? 'end' : 'start').attr('font-size', 0.78 * R).attr('font-weight', 700)
      .attr('fill', d.on ? COL.ink : COL.mist).text(d.side === 'l' ? '예' : '아니오');
  });

  const g = svg.selectAll('g.nd').data(nodes).join(e => {
    const n = e.append('g').attr('class', 'nd');
    n.append('rect'); n.append('text').attr('class', 't1'); n.append('text').attr('class', 't2');
    return n;
  });
  g.raise();
  g.each(function (d) {
    const s = d3.select(this), leaf = !!d.nd.leaf, here = leaf ? d.nd === walk.node : onPath.has(d.nd);
    if (leaf) {
      const w = Math.min(d.slot - 8, 6.6 * R);
      s.select('rect').attr('x', d.x - w / 2).attr('y', d.y - leafH / 2).attr('width', w).attr('height', leafH).attr('rx', leafH / 2)
        .attr('fill', here ? COL[d.nd.leaf] : '#fff').attr('stroke', COL[d.nd.leaf]).attr('stroke-width', here ? 0 : 0.11 * R);
      s.select('.t1').attr('x', d.x).attr('y', d.y + 0.33 * R).attr('text-anchor', 'middle').attr('font-size', (w < 5.5 * R ? 0.8 : 0.9) * R).attr('font-weight', 800)
        .attr('fill', here ? '#fff' : COL[d.nd.leaf]).text(w < 5.5 * R ? { pop: '인기', cb: '콘텐츠', als: 'ALS' }[d.nd.leaf] : SHORT[d.nd.leaf]);
      s.select('.t2').text('');
      return;
    }
    const [lab, unit] = FEAT_SHORT[d.nd.f] || [d.nd.f, ''];
    const w = Math.min(d.slot - 10, 12.5 * R);
    const fs = w < 9.5 * R ? 0.8 * R : 0.9 * R;
    s.select('rect').attr('x', d.x - w / 2).attr('y', d.y - nodeH / 2).attr('width', w).attr('height', nodeH).attr('rx', 0.6 * R)
      .attr('fill', here ? '#fff' : '#f6f9f9').attr('stroke', here ? COL.ink : COL.line).attr('stroke-width', here ? 0.14 * R : 0.09 * R);
    s.select('.t1').attr('x', d.x).attr('y', d.y - 0.18 * R).attr('text-anchor', 'middle').attr('font-size', fs).attr('font-weight', 700)
      .attr('fill', here ? COL.ink : COL.steel).text(`${lab} ≤ ${fmt(d.nd.t)}${unit}`);
    s.select('.t2').attr('x', d.x).attr('y', d.y + 0.95 * R).attr('text-anchor', 'middle').attr('font-size', fs * 0.95).attr('font-weight', here ? 800 : 600)
      .attr('fill', here ? COL.me : COL.mist).text(`나 ${fmt(f[d.nd.f])}${unit}`);
  });
}
function depth(n) { return n.leaf ? 0 : 1 + Math.max(depth(n.l), depth(n.r)); }

// ---------------------------------------------------------------- 평가 수 구간별 NDCG@10 (보고서 표 17)과 내 위치
export function drawBuckets(el, buckets, myBucket, nTrain, active) {
  const R = rem(), W = widthOf(el, 600), H = Math.round(Math.max(15 * R, W * 0.5));
  const m = { l: 3.6 * R, r: 1 * R, t: 3.4 * R, b: 3.1 * R };
  const svg = svgIn(el, W, H);
  const xs = ['0', ...buckets.map(b => b.b)];
  const x = d3.scalePoint().domain(xs).range([m.l, W - m.r]).padding(0.45);
  const ymax = d3.max(buckets, b => Math.max(b.pop, b.cb, b.als)) * 1.12;
  const y = d3.scaleLinear().domain([0, ymax]).range([H - m.b, m.t]);
  svg.selectAll('g.grid').data([0]).join('g').attr('class', 'grid').call(g => g.selectAll('line').data(y.ticks(4)).join('line')
    .attr('x1', m.l).attr('x2', W - m.r).attr('y1', d => y(d)).attr('y2', d => y(d)).attr('stroke', '#e3ebea').attr('stroke-width', 1));
  svg.selectAll('g.ax').data([0, 1]).join('g').attr('class', 'ax').each(function (i) {
    const g = d3.select(this);
    if (i === 0) g.attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).tickSizeOuter(0).tickSize(0).tickPadding(0.5 * R));
    else g.attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(4).tickSize(0).tickPadding(0.4 * R).tickFormat(d3.format('.3f')));
    g.select('.domain').attr('stroke', i === 0 ? COL.line : 'none');
    g.selectAll('text').attr('font-size', 0.82 * R).attr('fill', COL.steel).attr('font-weight', 600);
  });
  svg.selectAll('text.xl').data([0]).join('text').attr('class', 'xl').attr('x', (m.l + W - m.r) / 2).attr('y', H - 0.3 * R)
    .attr('text-anchor', 'middle').attr('font-size', 0.82 * R).attr('fill', COL.steel).text('학습 구간의 평가 수 (건)');
  svg.selectAll('text.yl').data([0]).join('text').attr('class', 'yl').attr('x', m.l - 0.4 * R).attr('y', m.t - 1.05 * R)
    .attr('text-anchor', 'start').attr('font-size', 0.82 * R).attr('fill', COL.steel).text('NDCG@10 (평가 사용자 평균)');
  // 내 위치
  const mx = x(myBucket || '0'), bw = x.step() * 0.8;
  const mk = svg.selectAll('g.me').data([0]).join(e => { const g = e.append('g').attr('class', 'me'); g.append('rect'); g.append('text'); return g; });
  mk.lower(); svg.select('g.grid').lower();
  mk.select('rect').transition().duration(550).attr('x', mx - bw / 2).attr('y', m.t - 0.3 * R).attr('width', bw).attr('height', H - m.b - m.t + 0.3 * R)
    .attr('fill', COL.me).attr('opacity', 0.11).attr('rx', 0.5 * R);
  mk.select('text').transition().duration(550).attr('x', Math.min(W - m.r - 2.6 * R, Math.max(m.l + 2.6 * R, mx))).attr('y', m.t + 0.75 * R).attr('text-anchor', 'middle')
    .attr('font-size', 0.95 * R).attr('font-weight', 800).attr('fill', COL.me).text(`나 ${nTrain}건`);
  // 세 기법의 선
  const series = ['pop', 'cb', 'als'].map(k => ({ k, pts: buckets.map(b => [x(b.b), y(b[k])]) }));
  svg.selectAll('path.ln').data(series).join('path').attr('class', 'ln').attr('fill', 'none').attr('stroke', d => COL[d.k])
    .attr('stroke-linejoin', 'round').attr('stroke-width', d => (d.k === active ? 0.3 * R : 0.17 * R)).attr('opacity', d => (d.k === active ? 1 : 0.55))
    .attr('d', d => d3.line()(d.pts));
  svg.selectAll('g.pts').data(series).join('g').attr('class', 'pts').each(function (s) {
    d3.select(this).selectAll('circle').data(s.pts).join('circle').attr('cx', p => p[0]).attr('cy', p => p[1])
      .attr('r', s.k === active ? 0.34 * R : 0.22 * R).attr('fill', COL[s.k]).attr('opacity', s.k === active ? 1 : 0.7);
  });
  // 범례 (위쪽 오른편)
  const lg = svg.selectAll('g.lg').data(series).join(e => { const g = e.append('g').attr('class', 'lg'); g.append('rect'); g.append('text'); return g; });
  const lx = [0, 5.4 * R, 11.3 * R];
  lg.attr('transform', (d, i) => `translate(${W - m.r - 17.6 * R + lx[i]},${0.75 * R})`);
  lg.select('rect').attr('width', 1.1 * R).attr('height', 0.32 * R).attr('y', -0.3 * R).attr('rx', 0.16 * R).attr('fill', d => COL[d.k]);
  lg.select('text').attr('x', 1.4 * R).attr('y', 0.05 * R).attr('font-size', 0.82 * R).attr('font-weight', d => (d.k === active ? 800 : 600))
    .attr('fill', d => (d.k === active ? COL.ink : COL.steel)).text(d => SHORT[d.k]);
}

// ---------------------------------------------------------------- ALS 요인 지도 (PCA 2차원)
let mapCache = null;
export function drawMap(el, users, nb) {
  const R = rem(), W = widthOf(el, 600), H = Math.round(W * 0.6), pad = 0.9 * R;
  const xs = users.xy.map(p => p[0]), ys = users.xy.map(p => p[1]);
  const x = d3.scaleLinear().domain(d3.extent(xs)).nice().range([pad, W - pad]);
  const y = d3.scaleLinear().domain(d3.extent(ys)).nice().range([H - pad, pad]);
  el.style.height = H + 'px';
  if (!mapCache || mapCache.W !== W || mapCache.R !== R) {
    el.innerHTML = '';
    const dpr = window.devicePixelRatio || 1;
    const cv = document.createElement('canvas'); cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + 'px'; cv.style.height = H + 'px';
    el.appendChild(cv);
    const ctx = cv.getContext('2d'); ctx.scale(dpr, dpr); ctx.fillStyle = 'rgba(91,104,112,0.22)';
    for (const p of users.xy) { ctx.beginPath(); ctx.arc(x(p[0]), y(p[1]), 1.5, 0, 6.2832); ctx.fill(); }
    d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).style('position', 'absolute').style('left', 0).style('top', 0).style('width', W + 'px');
    mapCache = { W, R };
  }
  const svg = d3.select(el).select('svg');
  const meXY = nb ? [x(nb.xy[0]), y(nb.xy[1])] : null;
  const ns = nb ? nb.top.map((i, r) => ({ i, r, p: [x(users.xy[i][0]), y(users.xy[i][1])] })) : [];
  svg.selectAll('line.nl').data(meXY ? ns : []).join('line').attr('class', 'nl').attr('stroke', COL.als).attr('stroke-width', 0.1 * R).attr('opacity', 0.55)
    .attr('x1', meXY ? meXY[0] : 0).attr('y1', meXY ? meXY[1] : 0).attr('x2', d => d.p[0]).attr('y2', d => d.p[1]);
  svg.selectAll('circle.nb').data(ns).join('circle').attr('class', 'nb').attr('r', 0.42 * R).attr('fill', COL.als).attr('stroke', '#fff').attr('stroke-width', 0.12 * R)
    .transition().duration(550).attr('cx', d => d.p[0]).attr('cy', d => d.p[1]);
  const me = svg.selectAll('g.mep').data(meXY ? [meXY] : []).join(e => { const g = e.append('g').attr('class', 'mep'); g.append('circle'); g.append('text'); return g; });
  me.select('circle').attr('r', 0.62 * R).attr('fill', COL.me).attr('stroke', '#fff').attr('stroke-width', 0.17 * R);
  me.select('text').attr('x', 0).attr('y', -0.95 * R).attr('text-anchor', 'middle').attr('font-size', 0.95 * R).attr('font-weight', 800).attr('fill', COL.me)
    .attr('stroke', '#fff').attr('stroke-width', 0.25 * R).attr('paint-order', 'stroke').text('나');
  me.raise();
  me.transition().duration(550).attr('transform', d => `translate(${d[0]},${d[1]})`);
  svg.selectAll('text.empty').data(meXY ? [] : [0]).join('text').attr('class', 'empty').attr('x', W / 2).attr('y', H / 2).attr('text-anchor', 'middle')
    .attr('font-size', 0.95 * R).attr('font-weight', 700).attr('fill', COL.steel).text('4점 이상 평가가 생기면 내 위치가 찍힙니다');
}
export function resetMap() { mapCache = null; }

// ---------------------------------------------------------------- 가로 막대
export function drawBars(el, rows, opt = {}) {
  const R = rem(), W = widthOf(el, 600), bh = (opt.bh || 1.75) * R, lw = (opt.lw || 10) * R;
  const H = Math.max(2 * R, rows.length * bh + 0.4 * R);
  const svg = svgIn(el, W, H);
  const mx = d3.max(rows, r => r.v) || 1;
  const x = d3.scaleLinear().domain([0, mx]).range([0, W - lw - 4 * R]);
  if (!rows.length) {
    svg.selectAll('*').remove();
    svg.append('text').attr('class', 'empty').attr('x', 0).attr('y', 1.2 * R).attr('font-size', 0.9 * R).attr('fill', COL.steel).text(opt.empty || '아직 없음');
    return;
  }
  svg.selectAll('text.empty').remove();
  const g = svg.selectAll('g.br').data(rows, r => r.k).join(e => {
    const n = e.append('g').attr('class', 'br');
    n.append('text').attr('class', 'lb'); n.append('rect'); n.append('text').attr('class', 'vl');
    n.attr('transform', (d, i) => `translate(0,${i * bh})`);
    return n;
  });
  g.transition().duration(350).attr('transform', (d, i) => `translate(0,${i * bh})`);
  g.select('.lb').attr('x', lw - 0.5 * R).attr('y', bh / 2 + 0.3 * R).attr('text-anchor', 'end').attr('font-size', 0.86 * R).attr('font-weight', 600).attr('fill', COL.ink)
    .text(d => (d.label.length > 22 ? d.label.slice(0, 21) + '…' : d.label));
  g.select('rect').attr('x', lw).attr('y', 0.2 * R).attr('height', bh - 0.55 * R).attr('rx', 0.25 * R).attr('fill', d => d.color || opt.color || '#9fb0b6')
    .transition().duration(350).attr('width', d => Math.max(2, x(d.v)));
  g.select('.vl').attr('y', bh / 2 + 0.3 * R).attr('font-size', 0.82 * R).attr('font-weight', 700).attr('fill', COL.steel)
    .transition().duration(350).attr('x', d => lw + Math.max(2, x(d.v)) + 0.4 * R).text(d => (opt.fmt ? opt.fmt(d.v) : fmt(d.v)));
}

export function featureRows(f, usedFeats) {
  return Object.keys(FEAT_KO).map(k => ({ k, ko: FEAT_KO[k][0], src: FEAT_KO[k][1], v: f[k], used: usedFeats.has(k) }));
}
export { METHOD_KO };
