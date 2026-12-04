// D3로 그리는 오른쪽 그래프들. 상태가 바뀔 때마다 다시 호출된다.
/* global d3 */
import { METHOD_KO, FEAT_KO } from './model.js';

const COL = { pop: '#d9822b', cb: '#2e8b57', als: '#2f6db5', me: '#d7263d' };
const fmt = (v) => (Number.isInteger(v) || Math.abs(v) >= 100 ? d3.format(',.0f')(v) : Math.abs(v) >= 10 ? d3.format('.1f')(v) : d3.format('.3~f')(v));

function svgIn(el, w, h) {
  const root = d3.select(el);
  let svg = root.select('svg');
  if (svg.empty()) svg = root.append('svg');
  svg.attr('viewBox', `0 0 ${w} ${h}`);
  return svg;
}

// ---------------------------------------------------------------- 결정 트리와 지나간 길
export function drawTree(el, tree, walk, f) {
  const W = 430, levels = depth(tree), H = 52 + levels * 64;
  const svg = svgIn(el, W, H);
  const onPath = new Set(walk.path.map(p => p.node));
  const choose = new Map(walk.path.map(p => [p.node, p.left]));
  const nodes = [], links = [];
  (function lay(nd, x0, x1, lv, parent, side) {
    const x = (x0 + x1) / 2, y = 22 + lv * 64;
    const me = { nd, x, y, lv };
    nodes.push(me);
    if (parent) links.push({ a: parent, b: me, side, on: onPath.has(parent.nd) && choose.get(parent.nd) === (side === 'l') });
    if (!nd.leaf) { lay(nd.l, x0, x, lv + 1, me, 'l'); lay(nd.r, x, x1, lv + 1, me, 'r'); }
  })(tree, 0, W, 0, null, null);

  svg.selectAll('g.lk').data(links).join(enter => {
    const g = enter.append('g').attr('class', 'lk');
    g.append('path'); g.append('text');
    return g;
  }).each(function (d) {
    const g = d3.select(this);
    g.select('path').attr('d', `M${d.a.x},${d.a.y + 14} C${d.a.x},${d.a.y + 40} ${d.b.x},${d.b.y - 34} ${d.b.x},${d.b.y - 13}`)
      .attr('fill', 'none').attr('stroke', d.on ? '#1f2328' : '#d5d9de').attr('stroke-width', d.on ? 2.4 : 1.2);
    g.select('text').attr('x', (d.a.x + d.b.x) / 2 + (d.side === 'l' ? -6 : 6)).attr('y', (d.a.y + d.b.y) / 2 + 2)
      .attr('text-anchor', d.side === 'l' ? 'end' : 'start').attr('font-size', 10).attr('fill', d.on ? '#1f2328' : '#9aa1a9')
      .text(d.side === 'l' ? '예' : '아니오');
  });

  const g = svg.selectAll('g.nd').data(nodes).join(enter => {
    const e = enter.append('g').attr('class', 'nd');
    e.append('rect'); e.append('text').attr('class', 't1'); e.append('text').attr('class', 't2');
    return e;
  });
  g.each(function (d) {
    const s = d3.select(this), leaf = !!d.nd.leaf, here = leaf ? d.nd === walk.node : onPath.has(d.nd);
    const slot = W / 2 ** d.lv - 6, w = Math.min(leaf ? 60 : 130, slot), h = leaf ? 24 : 30;
    s.select('rect').attr('x', d.x - w / 2).attr('y', d.y - h / 2).attr('width', w).attr('height', h).attr('rx', 7)
      .attr('fill', leaf ? (here ? COL[d.nd.leaf] : '#fff') : (here ? '#f1f3f5' : '#fff'))
      .attr('stroke', leaf ? COL[d.nd.leaf] : (here ? '#1f2328' : '#d5d9de')).attr('stroke-width', here ? 2 : 1);
    if (leaf) {
      s.select('.t1').attr('x', d.x).attr('y', d.y + 4).attr('text-anchor', 'middle').attr('font-size', 11.5).attr('font-weight', 700)
        .attr('fill', here ? '#fff' : COL[d.nd.leaf]).text({ pop: '인기', cb: '콘텐츠', als: 'ALS' }[d.nd.leaf]);
      s.select('.t2').text('');
    } else {
      const fs = w < 120 ? 9.5 : 11;
      s.select('.t1').attr('x', d.x).attr('y', d.y - 2).attr('text-anchor', 'middle').attr('font-size', fs).attr('font-weight', 600)
        .attr('fill', '#1f2328').text(`${d.nd.f} ≤ ${fmt(d.nd.t)}`);
      s.select('.t2').attr('x', d.x).attr('y', d.y + 11).attr('text-anchor', 'middle').attr('font-size', fs - 1)
        .attr('fill', here ? '#1f2328' : '#9aa1a9').text(`나: ${fmt(f[d.nd.f])}`);
    }
  });
}
function depth(n) { return n.leaf ? 0 : 1 + Math.max(depth(n.l), depth(n.r)); }

// ---------------------------------------------------------------- 평가 수 구간별 NDCG@10 (보고서 표 17)과 내 위치
export function drawBuckets(el, buckets, myBucket, nTrain, active) {
  const W = 430, H = 250, m = { l: 46, r: 12, t: 36, b: 40 };
  const svg = svgIn(el, W, H);
  const xs = ['0', ...buckets.map(b => b.b)];
  const x = d3.scalePoint().domain(xs).range([m.l, W - m.r]).padding(0.4);
  const ymax = d3.max(buckets, b => Math.max(b.pop, b.cb, b.als)) * 1.15;
  const y = d3.scaleLinear().domain([0, ymax]).range([H - m.b, m.t]);
  svg.selectAll('g.ax').data([0, 1]).join('g').attr('class', 'ax').each(function (i) {
    const g = d3.select(this);
    if (i === 0) g.attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).tickSizeOuter(0)).call(a => a.selectAll('text').attr('font-size', 11));
    else g.attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(d3.format('.3f'))).call(a => a.selectAll('text').attr('font-size', 10));
  });
  svg.selectAll('text.xl').data([0]).join('text').attr('class', 'xl').attr('x', (m.l + W - m.r) / 2).attr('y', H - 6)
    .attr('text-anchor', 'middle').attr('font-size', 11).attr('fill', '#667085').text('평가 수 구간 (학습 구간의 평가 건수)');
  // 내 위치
  const mx = x(myBucket || '0');
  const mk = svg.selectAll('g.me').data([0]).join(e => { const g = e.append('g').attr('class', 'me'); g.append('rect'); g.append('text'); return g; });
  mk.select('rect').transition().duration(450).attr('x', mx - 17).attr('y', m.t - 14).attr('width', 34).attr('height', H - m.b - m.t + 14)
    .attr('fill', '#d7263d').attr('opacity', 0.10).attr('rx', 6);
  mk.select('text').transition().duration(450).attr('x', mx).attr('y', m.t - 3).attr('text-anchor', 'middle').attr('font-size', 11)
    .attr('font-weight', 700).attr('fill', '#d7263d').text(`나 (${nTrain}건)`);
  // 세 기법의 선
  const series = ['pop', 'cb', 'als'].map(k => ({ k, pts: buckets.map(b => [x(b.b), y(b[k])]) }));
  svg.selectAll('path.ln').data(series).join('path').attr('class', 'ln').attr('fill', 'none').attr('stroke', d => COL[d.k])
    .attr('stroke-width', d => (d.k === active ? 3 : 1.6)).attr('opacity', d => (d.k === active ? 1 : 0.65))
    .attr('d', d => d3.line()(d.pts));
  svg.selectAll('g.pts').data(series).join('g').attr('class', 'pts').each(function (s) {
    d3.select(this).selectAll('circle').data(s.pts).join('circle').attr('cx', p => p[0]).attr('cy', p => p[1]).attr('r', s.k === active ? 3.6 : 2.6)
      .attr('fill', COL[s.k]);
  });
  const lg = svg.selectAll('g.lg').data(series).join(e => { const g = e.append('g').attr('class', 'lg'); g.append('rect'); g.append('text'); return g; });
  lg.attr('transform', (d, i) => `translate(${m.l + 4 + i * 122},10)`);
  lg.select('rect').attr('width', 12).attr('height', 4).attr('y', -4).attr('fill', d => COL[d.k]);
  lg.select('text').attr('x', 16).attr('y', 1).attr('font-size', 11).attr('fill', '#344054').text(d => METHOD_KO[d.k]);
}

// ---------------------------------------------------------------- ALS 요인 지도 (PCA 2차원)
let mapCache = null;
export function drawMap(el, users, nb) {
  const W = el.clientWidth || 430, H = Math.round(W * 0.68), pad = 14;
  const xs = users.xy.map(p => p[0]), ys = users.xy.map(p => p[1]);
  const x = d3.scaleLinear().domain(d3.extent(xs)).nice().range([pad, W - pad]);
  const y = d3.scaleLinear().domain(d3.extent(ys)).nice().range([H - pad, pad]);
  el.style.height = H + 'px';
  if (!mapCache || mapCache.W !== W) {
    el.innerHTML = '';
    const dpr = window.devicePixelRatio || 1;
    const cv = document.createElement('canvas'); cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + 'px'; cv.style.height = H + 'px';
    el.appendChild(cv);
    const ctx = cv.getContext('2d'); ctx.scale(dpr, dpr); ctx.fillStyle = 'rgba(120,130,145,0.16)';
    for (const p of users.xy) { ctx.fillRect(x(p[0]) - 1, y(p[1]) - 1, 2, 2); }
    d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).style('position', 'absolute').style('left', 0).style('top', 0).style('width', W + 'px');
    mapCache = { W };
  }
  const svg = d3.select(el).select('svg');
  const meXY = nb ? [x(nb.xy[0]), y(nb.xy[1])] : null;
  const ns = nb ? nb.top.map((i, r) => ({ i, r, p: [x(users.xy[i][0]), y(users.xy[i][1])] })) : [];
  svg.selectAll('line.nl').data(meXY ? ns : []).join('line').attr('class', 'nl').attr('stroke', '#2f6db5').attr('stroke-width', 1).attr('opacity', 0.6)
    .attr('x1', meXY ? meXY[0] : 0).attr('y1', meXY ? meXY[1] : 0).attr('x2', d => d.p[0]).attr('y2', d => d.p[1]);
  svg.selectAll('circle.nb').data(ns).join('circle').attr('class', 'nb').attr('r', 5).attr('fill', '#2f6db5').attr('stroke', '#fff')
    .transition().duration(450).attr('cx', d => d.p[0]).attr('cy', d => d.p[1]);
  // 이웃은 대개 '나' 바로 옆에 몰려 있어 지도에는 점만 찍고, 번호와 유사도는 아래 목록에 적는다
  svg.selectAll('text.nbt').remove();
  const me = svg.selectAll('g.mep').data(meXY ? [meXY] : []).join(e => { const g = e.append('g').attr('class', 'mep'); g.append('circle'); g.append('text'); return g; });
  me.select('circle').attr('r', 7).attr('fill', COL.me).attr('stroke', '#fff').attr('stroke-width', 2);
  me.select('text').attr('x', -11).attr('y', 4).attr('text-anchor', 'end').attr('font-size', 11).attr('font-weight', 700).attr('fill', COL.me)
    .attr('stroke', '#fff').attr('stroke-width', 3).attr('paint-order', 'stroke').text('나');
  me.raise();
  me.transition().duration(500).attr('transform', d => `translate(${d[0]},${d[1]})`);
}
export function resetMap() { mapCache = null; }

// ---------------------------------------------------------------- 가로 막대
export function drawBars(el, rows, opt = {}) {
  const W = 430, bh = opt.bh || 18, H = Math.max(26, rows.length * bh + 8), lw = opt.lw || 170;
  const svg = svgIn(el, W, H);
  const mx = d3.max(rows, r => r.v) || 1;
  const x = d3.scaleLinear().domain([0, mx]).range([0, W - lw - 46]);
  if (!rows.length) {
    svg.selectAll('*').remove();
    svg.append('text').attr('class', 'empty').attr('x', 0).attr('y', 17).attr('font-size', 12).attr('fill', '#667085').text(opt.empty || '아직 없음');
    return;
  }
  svg.selectAll('text.empty').remove();
  const g = svg.selectAll('g.br').data(rows, r => r.k).join(e => {
    const n = e.append('g').attr('class', 'br');
    n.append('text').attr('class', 'lb'); n.append('rect'); n.append('text').attr('class', 'vl');
    n.attr('transform', (d, i) => `translate(0,${4 + i * bh})`);
    return n;
  });
  g.transition().duration(350).attr('transform', (d, i) => `translate(0,${4 + i * bh})`);
  g.select('.lb').attr('x', lw - 6).attr('y', bh / 2 + 3).attr('text-anchor', 'end').attr('font-size', 11).attr('fill', '#344054')
    .text(d => (d.label.length > 26 ? d.label.slice(0, 25) + '…' : d.label)).append('title').text(d => d.label);
  g.select('rect').attr('x', lw).attr('y', 2).attr('height', bh - 5).attr('rx', 3).attr('fill', d => d.color || opt.color || '#98a2b3')
    .transition().duration(350).attr('width', d => Math.max(1, x(d.v)));
  g.select('.vl').attr('y', bh / 2 + 3).attr('font-size', 10.5).attr('fill', '#667085')
    .transition().duration(350).attr('x', d => lw + Math.max(1, x(d.v)) + 4).text(d => (opt.fmt ? opt.fmt(d.v) : fmt(d.v)));
}

export function featureRows(f, usedFeats) {
  return Object.keys(FEAT_KO).map(k => ({ k, ko: FEAT_KO[k][0], src: FEAT_KO[k][1], v: f[k], used: usedFeats.has(k) }));
}
