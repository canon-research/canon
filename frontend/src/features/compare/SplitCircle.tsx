import { useEffect, useMemo, useRef, useState } from 'react';
import { forceCollide, forceSimulation, forceX, forceY } from 'd3-force';
import { scaleLinear, scaleSqrt } from 'd3-scale';
import { depthColor } from '../engagement/depth';
import type { Comparison, SharedRow } from './types';

const H = 640;
const FONT = '-apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
const HUB = 46;
const TICKS = [[-1, '10×'], [-Math.log10(3), '3×'], [0, 'equal'], [Math.log10(3), '3×'], [1, '10×']] as const;

interface Node { row: SharedRow; tx: number; x: number; y: number; r: number }
interface Lab { n: Node; name?: string; counts: string; x: number; y: number; anchor: 'start' | 'end' | 'middle'; w: number; h: number }

const sur = (n: string) => n.split(',')[0].trim();
const nodeFill = (c: Comparison, depth: string) => { const k = depthColor(c.schema, depth); return k === 'transparent' ? 'rgba(110,168,254,0.07)' : k; };

function layout(cmp: Comparison, rows: SharedRow[], W: number, labelled: number) {
  const cy = H / 2 - 20;
  const xl = 70 + HUB + 50, xr = W - 70 - HUB - 50;
  const LIM = Math.min(1.3, Math.max(0.7, 1.2 * Math.max(0, ...rows.map((r) => Math.abs(r.log_ratio ?? 0)))));
  const x = scaleLinear().domain([LIM, -LIM]).range([xl, xr]).clamp(true); // positive ratio = the first thinker cites more = nearer its hub
  const maxMin = Math.max(1, ...rows.map((r) => r.min));
  const rad = scaleSqrt().domain([0, maxMin]).range([0, Math.min(44, (xr - xl) / 10)]);
  const nodes: Node[] = rows.map((r, i) => {
    const tx = x(r.log_ratio ?? 0);
    return { row: r, tx, x: tx, y: cy + (i % 2 ? 1 : -1) * Math.min(i, 40) * 4, r: Math.max(4.5, rad(r.min)) };
  });
  const sim = forceSimulation(nodes as never[])
    .force('x', forceX<Node>((d) => d.tx).strength(0.9))
    .force('y', forceY<Node>(cy).strength(0.07))
    .force('collide', forceCollide<Node>((d) => d.r + 1.5).iterations(3)).stop();
  for (let i = 0; i < 320; i++) sim.tick();
  const placed: Lab[] = [];
  const order = [...nodes].sort((a, b) => b.row.min - a.row.min || b.row.sum - a.row.sum).slice(0, labelled);
  for (const n of order) {
    const counts = n.row.per_thinker.map((p) => p.events).join(' | ');
    const name = sur(n.row.name);
    const w = Math.max(name.length * 6.6, counts.length * 6.2) + 4, h = 29;
    const cands: [number, number, Lab['anchor']][] = [[n.x, n.y - n.r - h - 2, 'middle'], [n.x, n.y + n.r + 3, 'middle'], [n.x + n.r + 4, n.y - h / 2, 'start'], [n.x - n.r - 4, n.y - h / 2, 'end']];
    let best: Lab | null = null, bs = Infinity;
    for (const [lx, ly, anchor] of cands) {
      const bx = anchor === 'start' ? lx : anchor === 'end' ? lx - w : lx - w / 2;
      let s = 0;
      for (const o of placed) { const ox = Math.min(bx + w, o.x + o.w) - Math.max(bx, o.x), oy = Math.min(ly + h, o.y + o.h) - Math.max(ly, o.y); if (ox > 0 && oy > 0) s += 100 + ox * oy; }
      for (const m of nodes) { if (m === n) continue; const px = Math.max(bx, Math.min(m.x, bx + w)), py = Math.max(ly, Math.min(m.y, ly + h)); if (Math.hypot(px - m.x, py - m.y) < m.r) s += 60; }
      if (bx < 4 || bx + w > W - 4 || ly < 24 || ly + h > H - 70) s += 150;
      if (s < bs) { bs = s; best = { n, name, counts, x: bx, y: ly, anchor, w, h }; }
      if (s === 0) break;
    }
    if (best) placed.push(best);
  }
  return { nodes, labels: placed, x, xl, xr, cy, LIM };
}

export default function SplitCircle({ cmp, names, limit, view, selected, onSelect }: {
  cmp: Comparison; names: string[]; limit: number; view: 'detail' | 'overview'; selected: number | null; onSelect: (pid: number) => void;
}) {
  const wrap = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(1100);
  const [tip, setTip] = useState<{ row: SharedRow; x: number; y: number } | null>(null);
  useEffect(() => {
    if (!wrap.current) return;
    const ro = new ResizeObserver((es) => setW(Math.max(760, Math.floor(es[0].contentRect.width))));
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);
  const rows = useMemo(() => cmp.shared.slice(0, view === 'detail' ? Math.min(limit, 60) : Math.max(limit, 200)), [cmp, limit, view]);
  const L = useMemo(() => layout(cmp, rows, W, view === 'detail' ? 26 : 6), [cmp, rows, W, view]);
  const [a, b] = cmp.ids;
  const mut = (f: number, t: number) => cmp.mutual.find((m) => m.from === f && m.to === t);
  const self = (id: number) => cmp.self_citations.find((s) => s.thinker_id === id)?.events ?? 0;
  const hubs = [{ id: a, name: names[0], other: names[1], cx: 70 + HUB, anchor: 'middle' as const }, { id: b, name: names[1], other: names[0], cx: W - 70 - HUB, anchor: 'middle' as const }];
  const levels = cmp.schema.depths.filter((d) => d.key !== 'not_assessed');

  return (
    <div className="uni-canvas split" ref={wrap} onMouseLeave={() => setTip(null)}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ fontFamily: FONT, display: 'block' }}>
        <text x={20} y={30} fontSize={20} fontWeight={600} fill="#eef0f4">{names[0]} ∩ {names[1]}</text>
        <text x={20} y={50} fontSize={12.5} fill="#8b93a1">{cmp.totals.shared} people cited by both · {rows.length} shown · area = the smaller of the two counts · x = who cites more</text>
        {TICKS.filter(([v]) => Math.abs(v) <= L.LIM + 1e-9).map(([v, lab], i) => (
          <g key={i}>
            <line x1={L.x(v)} x2={L.x(v)} y1={80} y2={H - 74} stroke={v === 0 ? '#4a5060' : '#2a2e37'} strokeDasharray={v === 0 ? undefined : '2 5'} />
            <text x={L.x(v)} y={H - 60} textAnchor="middle" fontSize={12} fill="#8b93a1">{lab}</text>
          </g>
        ))}
        <text x={L.xl} y={H - 40} fontSize={12} fill="#9aa2b1">← {names[0]} cites more</text>
        <text x={L.xr} y={H - 40} fontSize={12} fill="#9aa2b1" textAnchor="end">{names[1]} cites more →</text>

        {hubs.map((h, i) => {
          const m = mut(h.id, i === 0 ? b : a);
          return (
            <g key={h.id}>
              <circle cx={h.cx} cy={L.cy} r={HUB} fill="#1d212a" stroke="#363c49" />
              <text x={h.cx} y={L.cy + 5} textAnchor="middle" fontSize={15} fontWeight={600} fill="#e6e8ec">{h.name}</text>
              <text x={h.cx} y={L.cy + HUB + 18} textAnchor="middle" fontSize={12} fill="#c4c9d4">{h.name} cites {h.other}</text>
              <text x={h.cx} y={L.cy + HUB + 34} textAnchor="middle" fontSize={12} fill="#8b93a1">{m && m.events ? `${m.events}× in ${m.texts} text${m.texts === 1 ? '' : 's'}` : 'never'}</text>
              <text x={h.cx} y={L.cy + HUB + 54} textAnchor="middle" fontSize={11} fill="#6f7787">own work left out: {self(h.id)}×</text>
            </g>
          );
        })}

        {L.nodes.map((n) => {
          const [pa, pb] = n.row.per_thinker;
          const r = n.r;
          const sel = n.row.person_id === selected;
          const props = {
            style: { cursor: 'pointer' }, onClick: () => { setTip(null); onSelect(n.row.person_id); },
            onMouseMove: (e: React.MouseEvent) => { const bb = wrap.current!.getBoundingClientRect(); setTip({ row: n.row, x: e.clientX - bb.left, y: e.clientY - bb.top }); },
          };
          return (
            <g key={n.row.person_id} {...props}>
              <path d={`M${n.x},${n.y - r} A${r},${r} 0 0 0 ${n.x},${n.y + r} Z`} fill={nodeFill(cmp, pa.depth)} stroke={pa.depth === 'not_assessed' ? '#8b93a1' : 'none'} strokeDasharray={pa.depth === 'not_assessed' ? '2 2' : undefined} />
              <path d={`M${n.x},${n.y - r} A${r},${r} 0 0 1 ${n.x},${n.y + r} Z`} fill={nodeFill(cmp, pb.depth)} stroke={pb.depth === 'not_assessed' ? '#8b93a1' : 'none'} strokeDasharray={pb.depth === 'not_assessed' ? '2 2' : undefined} />
              <line x1={n.x} x2={n.x} y1={n.y - r} y2={n.y + r} stroke="#16181d" strokeWidth={1.2} />
              <circle cx={n.x} cy={n.y} r={r} fill="none" stroke={sel ? '#fff' : '#16181d'} strokeWidth={sel ? 2 : 1} />
            </g>
          );
        })}
        {L.labels.map((l) => (
          <g key={'l' + l.n.row.person_id} style={{ pointerEvents: 'none' }} textAnchor={l.anchor}>
            <text x={l.anchor === 'start' ? l.x : l.anchor === 'end' ? l.x + l.w : l.x + l.w / 2} y={l.y + 12} fontSize={12.5} fontWeight={600} fill="#eef0f4" stroke="#16181d" strokeWidth={3} paintOrder="stroke">{l.name}</text>
            <text x={l.anchor === 'start' ? l.x : l.anchor === 'end' ? l.x + l.w : l.x + l.w / 2} y={l.y + 26} fontSize={11.5} fill="#9aa2b1" stroke="#16181d" strokeWidth={3} paintOrder="stroke">{l.counts}</text>
          </g>
        ))}

        <g transform={`translate(20, ${H - 10})`} fontSize={11.5} fill="#9aa2b1">
          <text x={0} y={0}>left half = {names[0]}'s deepest engagement, right half = {names[1]}'s:</text>
          {levels.map((d, i) => <g key={d.key}><circle cx={300 + i * 96} cy={-4} r={5} fill={depthColor(cmp.schema, d.key)} /><text x={310 + i * 96} y={0}>{d.label.toLowerCase()}</text></g>)}
          <g><circle cx={300 + levels.length * 96} cy={-4} r={5} fill="none" stroke="#8b93a1" strokeDasharray="2 2" /><text x={310 + levels.length * 96} y={0}>not assessed</text></g>
        </g>
      </svg>
      {tip && (
        <div className="tooltip" style={{ left: Math.min(tip.x + 14, W - 270), top: tip.y + 14 }}>
          <b>{tip.row.name}</b>
          {tip.row.per_thinker.map((p, i) => <div key={p.thinker_id}>{names[i]}: {p.events} events in {p.texts} text{p.texts === 1 ? '' : 's'} · <span className="muted">{p.depth_label.toLowerCase()}</span></div>)}
          <div className="muted">Min {tip.row.min} · Sum {tip.row.sum}{tip.row.held ? ' · held thinker' : ''}</div>
        </div>
      )}
    </div>
  );
}
