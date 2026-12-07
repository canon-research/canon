import { useEffect, useMemo, useRef, useState } from 'react';
import { forceCollide, forceSimulation, forceX, forceY } from 'd3-force';
import { scaleLinear, scaleSqrt } from 'd3-scale';
import { select } from 'd3-selection';
import { zoom, zoomIdentity, ZoomBehavior } from 'd3-zoom';
import type { UPerson, Universe } from './types';
import { LOC_LABEL, surname } from './types';
import { LOC_COLOR } from './PeopleTable';
import { AiTag } from './common';
import { depthColor, DepthBadge, usePeopleMap } from './features/engagement/depth';

const H = 800;
const FONT = '-apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';

interface Node { p: UPerson; tx: number; ty: number; x: number; y: number; r: number }
interface Label { n: Node; lines: string[]; sub?: string; x: number; y: number; anchor: 'start' | 'end' | 'middle'; w: number; h: number; ax: number; ay: number; ex: number; ey: number }

function dominant(rec: Record<string, number>): string {
  let best = '', bv = -1;
  for (const [k, v] of Object.entries(rec)) if (v > bv) { best = k; bv = v; }
  return best;
}

function layout(data: Universe, W: number, names: number, size: (p: UPerson) => number) {
  const cx = W / 2, cy = H / 2;
  const R = Math.min(W / 2 - 40, H / 2 - 44);
  const ps = data.persons;
  const years = ps.map((p) => p.first_year).filter((y): y is number => y != null);
  const y0 = years.length ? Math.min(...years) : 2000;
  const y1 = years.length ? Math.max(...years) : y0;
  const span = Math.max(1, y1 - y0 + 1);
  const A = Math.PI * 2 * 0.97;
  const ang = (y: number | null) => (((y ?? y0) - y0 + 0.5) / span) * A;
  const maxT = Math.max(1, ...ps.map((p) => p.texts));
  const hubR = R * 0.15;
  const rin = hubR + 34, rout = R - 22;
  const rad = (t: number) => (maxT <= 1 ? rout : rout - (rout - rin) * (Math.log(t) / Math.log(maxT)));
  const maxEv = Math.max(1, ...ps.map(size));
  const rs = scaleSqrt().domain([0, maxEv]).range([0, R * 0.085]);

  const nodes: Node[] = ps.map((p) => {
    const a = ang(p.first_year), r = rad(Math.max(1, p.texts));
    const tx = cx + r * Math.sin(a), ty = cy - r * Math.cos(a);
    return { p, tx, ty, x: tx, y: ty, r: Math.max(3.5, rs(size(p))) };
  });
  const sim = forceSimulation(nodes as any)
    .force('x', forceX<Node>((d) => d.tx).strength(0.18))
    .force('y', forceY<Node>((d) => d.ty).strength(0.18))
    .force('collide', forceCollide<Node>((d) => d.r + 1.5).iterations(3))
    .stop();
  for (let i = 0; i < 300; i++) sim.tick();

  // rings
  const ringCands = [1, 2, 3, 5, 10, 15, 20, 30, 50, 100];
  const rings: { t: number; r: number }[] = [];
  for (const t of ringCands) {
    if (t > maxT) break;
    const r = rad(t);
    if (rings.length && Math.abs(rings[rings.length - 1].r - r) < 26) continue;
    rings.push({ t, r });
  }

  // ticks
  const rawStep = span / 12;
  const step = [1, 2, 5, 10, 20].find((s) => s >= rawStep) || 20;
  const ticks: { year: number; x1: number; y1: number; x2: number; y2: number; lx: number; ly: number }[] = [];
  for (let y = Math.ceil(y0 / step) * step; y <= y1 + 1; y += step) {
    const a = ang(y) - (0.5 / span) * A; // start of year bin
    const s = Math.sin(a), c = Math.cos(a);
    ticks.push({ year: y, x1: cx + R * s, y1: cy - R * c, x2: cx + (R + 7) * s, y2: cy - (R + 7) * c, lx: cx + (R + 24) * s, ly: cy - (R + 24) * c });
  }

  // labels
  const order = [...nodes].sort((a, b) => size(b.p) - size(a.p)).slice(0, names);
  const placed: Label[] = [];
  const gapA = A + (Math.PI * 2 - A) / 2;
  const fixed = rings.map((r) => ({ x: cx + r.r * Math.sin(gapA) - 24, y: cy - r.r * Math.cos(gapA) - 9, w: 48, h: 16 }));
  const circlePen = (bx: number, by: number, bw: number, bh: number, skip?: Node) => {
    let pen = 0;
    for (const n of nodes) {
      if (n === skip) continue;
      const px = Math.max(bx, Math.min(n.x, bx + bw)), py = Math.max(by, Math.min(n.y, by + bh));
      const d = Math.hypot(px - n.x, py - n.y);
      if (d < n.r + 1) pen += 40 + (n.r + 1 - d) * 5;
    }
    const hx = Math.max(bx, Math.min(cx, bx + bw)), hy = Math.max(by, Math.min(cy, by + bh));
    if (Math.hypot(hx - cx, hy - cy) < hubR + 2) pen += 300;
    return pen;
  };
  order.forEach((n, idx) => {
    const big = idx < Math.min(12, names);
    const name = n.p.name;
    const sub = big ? `${n.p.events}× in ${n.p.texts} text${n.p.texts === 1 ? '' : 's'}${n.p.first_year ? ` · since ${n.p.first_year}` : ''}` : undefined;
    const w = Math.max(name.length * (big ? 7.1 : 6.3), sub ? sub.length * 5.7 : 0) + 4;
    const h = sub ? 31 : 15;
    const phi0 = Math.atan2(n.y - cy, n.x - cx);
    let best: Label | null = null, bestScore = Infinity;
    outer: for (const gap of [12, 28, 48, 72]) {
      for (const dd of [0, 0.4, -0.4, 0.8, -0.8, 1.3, -1.3, 1.9, -1.9, Math.PI]) {
        const phi = phi0 + dd;
        const c = Math.cos(phi), s = Math.sin(phi);
        const ax = n.x + c * (n.r + gap), ay = n.y + s * (n.r + gap);
        const anchor: Label['anchor'] = c > 0.35 ? 'start' : c < -0.35 ? 'end' : 'middle';
        const bx = anchor === 'start' ? ax + 2 : anchor === 'end' ? ax - w - 2 : ax - w / 2;
        const by = s < -0.35 ? ay - h : s > 0.35 ? ay : ay - h / 2;
        let score = gap * 0.15 + Math.abs(dd) * 4;
        for (const l of [...placed, ...fixed]) {
          const ox = Math.min(bx + w, l.x + l.w) - Math.max(bx, l.x), oy = Math.min(by + h, l.y + l.h) - Math.max(by, l.y);
          if (ox > 0 && oy > 0) score += 200 + ox * oy * 0.2;
        }
        score += circlePen(bx, by, w, h, n);
        if (bx < 4 || bx + w > W - 4 || by < 4 || by + h > H - 4) score += 150;
        // keep clear of the left-hand title block and bottom-left legend
        if (bx < 330 && by < 120) score += 400;
        if (bx < 380 && by + h > H - 150) score += 400;
        if (score < bestScore) {
          bestScore = score;
          best = { n, lines: [name], sub, x: bx, y: by, anchor, w, h, ax: anchor === 'start' ? bx : anchor === 'end' ? bx + w : bx + w / 2, ay: by, ex: n.x + Math.cos(phi) * n.r, ey: n.y + Math.sin(phi) * n.r };
          // text baseline anchor x
          best.ax = anchor === 'start' ? bx : anchor === 'end' ? bx + w : bx + w / 2;
          best.ay = ay;
          if (score < 1.5 * gap * 0.15 + 0.01) break outer;
        }
      }
      if (bestScore < 20) break;
    }
    if (best) placed.push(best);
  });

  return { gapA, cx, cy, R, hubR, nodes, rings, ticks, labels: placed, y0, y1, maxEv };
}

export default function UniverseChart({ data, onSelect, selectedId, rank = "events" }: { data: Universe | null; onSelect: (id: number) => void; selectedId: number | null; rank?: string }) {
  const wrap = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const gRef = useRef<SVGGElement>(null);
  const zb = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const [W, setW] = useState(1300);
  const [colour, setColour] = useState<'where' | 'depth'>('where');
  const [names, setNames] = useState(25);
  const [sizeBy, setSizeBy] = useState<'events' | 'importance'>('events');
  const eng = usePeopleMap(data?.thinker.id);
  const [tip, setTip] = useState<{ p: UPerson; x: number; y: number } | null>(null);

  useEffect(() => {
    if (!wrap.current) return;
    const ro = new ResizeObserver((es) => setW(Math.max(700, Math.floor(es[0].contentRect.width))));
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!svgRef.current || !gRef.current) return;
    const z = zoom<SVGSVGElement, unknown>().scaleExtent([0.5, 10]).on('zoom', (e) => { gRef.current!.setAttribute('transform', e.transform.toString()); });
    zb.current = z;
    select(svgRef.current).call(z).on('dblclick.zoom', null);
  }, []);

  const info = (p: UPerson) => eng?.people[String(p.id)];
  const sizeOf = useMemo(() => (p: UPerson) => (sizeBy === 'importance' ? eng?.people[String(p.id)]?.importance ?? 0 : p.events), [sizeBy, eng]);
  const L = useMemo(() => (data && data.persons.length ? layout(data, W, names, sizeOf) : null), [data, W, names, sizeOf]);

  const fit = () => svgRef.current && zb.current && select(svgRef.current).call(zb.current.transform, zoomIdentity);
  const by = (k: number) => svgRef.current && zb.current && select(svgRef.current).call(zb.current.scaleBy, k);

  const savePng = () => {
    const svg = svgRef.current; if (!svg) return;
    const c = svg.cloneNode(true) as SVGSVGElement;
    c.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    c.setAttribute('width', String(W)); c.setAttribute('height', String(H));
    const bg = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    bg.setAttribute('width', '100%'); bg.setAttribute('height', '100%'); bg.setAttribute('fill', '#16181d');
    c.insertBefore(bg, c.firstChild);
    const img = new Image();
    img.onload = () => {
      const cv = document.createElement('canvas'); cv.width = W * 2; cv.height = H * 2;
      const ctx = cv.getContext('2d')!; ctx.scale(2, 2); ctx.drawImage(img, 0, 0, W, H);
      cv.toBlob((b) => {
        if (!b) return;
        const a = document.createElement('a'); a.href = URL.createObjectURL(b);
        a.download = `canon-universe-${data?.thinker.name.replace(/\W+/g, '_') || 'chart'}.png`; a.click();
      });
    };
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(c));
  };

  const depthOf = (p: UPerson) => info(p)?.depth ?? p.deepest ?? 'not_assessed';
  const fillFor = (p: UPerson) => {
    if (colour === 'where') return LOC_COLOR[dominant(p.locations)] || '#6b7385';
    const c = depthColor(eng?.schema, depthOf(p));
    return c === 'transparent' ? 'rgba(110,168,254,0.07)' : c;
  };
  const strokeFor = (p: UPerson) => (colour === 'where' ? 'none' : depthOf(p) === 'not_assessed' ? '#8b93a1' : 'none');

  if (!data) return <p className="muted">Loading…</p>;
  if (!L) return <p className="muted">No persons match these settings.</p>;
  const sn = surname(data.thinker.name);
  const ref = [20, 50, 100].map((v) => Math.min(v, Math.max(2, Math.round(L.maxEv))));
  const rsLegend = scaleSqrt().domain([0, L.maxEv]).range([0, L.R * 0.085]);
  const legendRefs = Array.from(new Set(ref));
  void scaleLinear;

  return (
    <div className="universe" ref={wrap}>
      <div className="uni-tools">
        <span className="muted">Hover a circle for its card · click it for every citation · scroll to zoom, drag to move</span>
        <span className="spacer" />
        <label className="inline">Colour <select value={colour} onChange={(e) => setColour(e.target.value as 'where' | 'depth')}><option value="where">where cited</option><option value="depth">depth of engagement</option></select></label>
        <label className="inline">Size by <select value={sizeBy} onChange={(e) => setSizeBy(e.target.value as 'events' | 'importance')}><option value="events">citation events</option><option value="importance">engagement importance</option></select></label>
        <label className="inline">Names <select value={names} onChange={(e) => setNames(Number(e.target.value))}>{[10, 25, 40].map((n) => <option key={n}>{n}</option>)}</select></label>
        <button className="btn sm" onClick={() => by(1 / 1.4)}>−</button>
        <button className="btn sm" onClick={() => by(1.4)}>+</button>
        <button className="btn sm" onClick={fit}>Fit</button>
        <button className="btn sm" onClick={savePng}>Save PNG</button>
      </div>
      <div className="uni-canvas" onMouseLeave={() => setTip(null)}>
        <svg ref={svgRef} width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ fontFamily: FONT, display: 'block' }}>
          <g ref={gRef}>
            <circle cx={L.cx} cy={L.cy} r={L.R} fill="none" stroke="#2a2e37" strokeWidth={1} />
            {L.rings.map((r) => (
              <g key={r.t}>
                <circle cx={L.cx} cy={L.cy} r={r.r} fill="none" stroke="#323744" strokeWidth={1} strokeDasharray="2 4" />
              </g>
            ))}
            {L.ticks.map((t) => (
              <g key={t.year}>
                <line x1={t.x1} y1={t.y1} x2={t.x2} y2={t.y2} stroke="#4a5060" />
                <text x={t.lx} y={t.ly} textAnchor="middle" dominantBaseline="middle" fontSize={11.5} fill="#8b93a1">{t.year}</text>
              </g>
            ))}
            <circle cx={L.cx} cy={L.cy} r={L.hubR} fill="#1d212a" stroke="#2f3541" />
            <circle cx={L.cx} cy={L.cy} r={L.hubR - 12} fill="#22262f" stroke="#363c49" />
            <text x={L.cx} y={L.cy - 2} textAnchor="middle" fontSize={20} fontWeight={600} fill="#e6e8ec">{sn}</text>
            <text x={L.cx} y={L.cy + 18} textAnchor="middle" fontSize={12.5} fill="#8b93a1">{data.thinker.texts} texts</text>

            {L.rings.map((r) => (
              <text key={'rl' + r.t} x={L.cx + r.r * Math.sin(L.gapA)} y={L.cy - r.r * Math.cos(L.gapA) + 4} textAnchor="middle" fontSize={11} fill="#7d8594" stroke="#16181d" strokeWidth={4} paintOrder="stroke" style={{ pointerEvents: 'none' }}>{r.t} text{r.t === 1 ? '' : 's'}</text>
            ))}
            {L.labels.map((l) => (
              <line key={'ln' + l.n.p.id} x1={l.n.x + (l.ex - l.n.x)} y1={l.n.y + (l.ey - l.n.y)} x2={l.ax} y2={l.ay} stroke="#6b7385" strokeWidth={0.8} />
            ))}
            {L.nodes.map((n) => (
              <circle key={n.p.id} cx={n.x} cy={n.y} r={n.r} fill={fillFor(n.p)} fillOpacity={colour === 'where' ? 0.88 : 1} stroke={n.p.id === selectedId ? '#fff' : strokeFor(n.p)} strokeWidth={n.p.id === selectedId ? 2 : 1.2}
                style={{ cursor: 'pointer' }}
                onMouseMove={(e) => { const b = wrap.current!.getBoundingClientRect(); setTip({ p: n.p, x: e.clientX - b.left, y: e.clientY - b.top }); }}
                onMouseLeave={() => setTip(null)} onClick={() => { setTip(null); onSelect(n.p.id); }} />
            ))}
            {L.labels.map((l) => (
              <g key={'lb' + l.n.p.id} style={{ pointerEvents: 'none' }}>
                <circle cx={l.ex} cy={l.ey} r={1.8} fill="#e6e8ec" />
                <text x={l.ax} y={l.y + 12} textAnchor={l.anchor} fontSize={l.sub ? 13 : 12} fontWeight={l.sub ? 600 : 400} fill={l.sub ? '#eef0f4' : '#c4c9d4'} stroke="#16181d" strokeWidth={3} paintOrder="stroke">{l.lines[0]}</text>
                {l.sub && <text x={l.ax} y={l.y + 27} textAnchor={l.anchor} fontSize={11.5} fill="#8b93a1" stroke="#16181d" strokeWidth={3} paintOrder="stroke">{l.sub}</text>}
              </g>
            ))}
          </g>

          {/* fixed overlays (included in the PNG) */}
          <text x={20} y={34} fontSize={21} fontWeight={600} fill="#eef0f4">Whom {sn} cites</text>
          <text x={20} y={57} fontSize={13} fill="#8b93a1">{data.thinker.texts} texts, {L.y0}–{L.y1} · {data.totals.persons.toLocaleString()} people cited</text>
          <text x={20} y={76} fontSize={13} fill="#8b93a1">shown: the {data.totals.shown} leading by {rank === 'texts' ? 'number of texts' : 'events'}</text>

          <g transform={`translate(20, ${H - 128})`} fontSize={12.5} fill="#9aa2b1">
            {legendRefs.map((v, i) => {
              const x0 = legendRefs.slice(0, i).reduce((a, u) => a + rsLegend(u) * 2 + 36, 0);
              const r = rsLegend(v);
              return (
                <g key={v}>
                  <circle cx={x0 + r} cy={-r + 28} r={r} fill="none" stroke="#8b93a1" />
                  <text x={x0 + 2 * r + 5} y={32}>{v}</text>
                </g>
              );
            })}
            <text x={legendRefs.reduce((a, u) => a + rsLegend(u) * 2 + 36, 0) + 6} y={32}>{sizeBy === 'importance' ? 'engagement importance = depth weight × events (area)' : 'citation events (area of a circle)'}</text>
            {colour === 'depth' ? (
              <g transform="translate(0,52)">
                <text x={0} y={0}>colour = the deepest engagement with any one work of the person</text>
                <g transform="translate(0,16)">
                  <circle cx={6} cy={-4} r={5.5} fill="none" stroke="#8b93a1" /><text x={16} y={0}>not assessed</text>
                  {(eng?.schema.depths || []).filter((d) => d.key !== 'not_assessed').map((d, i) => (
                    <g key={d.key}><circle cx={140 + i * 92} cy={-4} r={5.5} fill={depthColor(eng?.schema, d.key)} /><text x={150 + i * 92} y={0}>{d.label.toLowerCase()}</text></g>
                  ))}
                </g>
              </g>
            ) : (
              <g transform="translate(0,52)">
                <text x={0} y={0}>colour = where the person is mostly cited</text>
                <g transform="translate(0,16)">
                  {Object.keys(LOC_COLOR).map((k, i) => (
                    <g key={k}><circle cx={6 + i * 104} cy={-4} r={5.5} fill={LOC_COLOR[k]} /><text x={16 + i * 104} y={0}>{LOC_LABEL[k]}</text></g>
                  ))}
                </g>
              </g>
            )}
            <text x={0} y={90}>nearer {sn} = cited in more of the texts (circles are nudged apart)</text>
            <text x={0} y={108}>clockwise from the top = the year {sn} first cited them</text>
          </g>
        </svg>
        {tip && (
          <div className="tooltip" style={{ left: Math.min(tip.x + 14, W - 260), top: tip.y + 14 }}>
            <b>{tip.p.name}</b>
            <div>{tip.p.events} events <AiTag /> · {tip.p.texts} text{tip.p.texts === 1 ? '' : 's'} · {tip.p.works_cited} work{tip.p.works_cited === 1 ? '' : 's'} cited</div>
            <div className="muted">first cited {tip.p.first_year ?? '—'}{tip.p.last_year && tip.p.last_year !== tip.p.first_year ? `, last ${tip.p.last_year}` : ''}</div>
            <div className="muted">{Object.entries(tip.p.locations).map(([k, v]) => `${LOC_LABEL[k] || k} ${v}`).join(' · ')}</div>
            <div className="muted" style={{ marginTop: 3 }}><DepthBadge schema={eng?.schema} depth={depthOf(tip.p)} label={info(tip.p)?.depth_label} info={null} method={info(tip.p)?.method} status={info(tip.p)?.status} />
              {info(tip.p)?.summary && <div>{info(tip.p)?.summary}</div>}</div>
          </div>
        )}
      </div>
      <p className="muted note">{data.totals.shown} of {data.totals.persons.toLocaleString()} persons under these settings · area = {sizeBy === 'importance' ? 'engagement importance (depth weight × events)' : 'citation events'}{eng && eng.assessed > 0 ? ` · colour by depth uses the "${eng.schema.name}" schema` : ' · engagement not assessed yet'}.</p>
    </div>
  );
}
