import { useEffect, useState } from 'react';
import { api } from '../../api';
import type { AIStatus } from '../../types';
import { AiMetaTag } from '../ui';
import { type SuggestResult } from './api';
import './schools.css';

export const pct = (x: number) => `${(x * 100).toFixed(x < 0.1 ? 1 : 0)}%`;
export const day = (iso: string) => iso.slice(0, 10);

/** Which engine an AI action will use right now (GET /api/ai/status). */
export function EngineLine({ useAi, setUseAi }: { useAi: boolean; setUseAi: (v: boolean) => void }) {
  const [st, setSt] = useState<AIStatus | null>(null);
  useEffect(() => { api.aiStatus().then(setSt).catch(() => {}); }, []);
  const live = !!st?.available;
  return (
    <div className="sch-ai-line">
      <label className="inline"><input type="checkbox" checked={useAi} disabled={!live} onChange={(e) => setUseAi(e.target.checked)} /> Use AI</label>
      {live && useAi
        ? <span className="ai" title="A language model judges the candidates the rules find">AI</span>
        : <span className="tag">rule-based</span>}
      <span>
        {live && useAi ? `${st!.provider} · ${st!.model}${st!.free ? ' (free, local)' : ' (costs money)'}; falls back to rules if it fails`
          : live ? 'Rules only: co-citation in your held texts.' : 'No AI provider connected: co-citation rules in your held texts are used. Connect Claude or a local model in Settings for AI.'}
      </span>
    </div>
  );
}

export function SuggestResultView({ r, onClose }: { r: SuggestResult; onClose: () => void }) {
  return (
    <div className="panel slim">
      <div className="row-inline">
        <b>{r.message}</b> <AiMetaTag meta={r.ai} />
        {r.skipped > 0 && <span className="muted">{r.skipped} already pending or present, skipped</span>}
        <span className="spacer" />
        {r.queued > 0 && <a href="#/queue">Review in the queue</a>}
        <button className="x" onClick={onClose} title="Dismiss">×</button>
      </div>
      {r.proposals.map((p) => (
        <div key={p.id} className="sch-sugg">
          <div>{p.summary} <span className="tag">{p.status === 'auto_applied' ? 'auto-applied' : p.status === 'pending' ? 'awaiting approval' : p.status}</span></div>
          {p.detail && <div className="sch-why">{p.detail.split('\n')[0]}</div>}
        </div>
      ))}
    </div>
  );
}

/** Bars, one per label. */
export function Bars({ data, color = 'var(--accent)', unit }: { data: { label: string; value: number }[]; color?: string; unit: string }) {
  const W = 640, H = 170, L = 34, B = 20, T = 8;
  const max = Math.max(1, ...data.map((d) => d.value));
  const bw = (W - L) / Math.max(1, data.length);
  return (
    <svg className="sch-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={unit}>
      <line x1={L} x2={W} y1={H - B} y2={H - B} stroke="var(--line2)" />
      <text x={2} y={T + 8}>{max}</text><text x={2} y={H - B}>0</text>
      {data.map((d, i) => {
        const h = ((H - B - T) * d.value) / max;
        return (
          <g key={d.label}>
            <rect x={L + i * bw + 2} y={H - B - h} width={Math.max(2, bw - 4)} height={h} fill={color} opacity={0.85}><title>{d.label}: {d.value} {unit}</title></rect>
            <text x={L + i * bw + bw / 2} y={H - 6} textAnchor="middle">{d.label}</text>
          </g>
        );
      })}
    </svg>
  );
}

/** A step line over time: points are (timestamp ms, value). */
export function Steps({ pts, color = 'var(--green)', unit }: { pts: { t: number; v: number }[]; color?: string; unit: string }) {
  const W = 640, H = 170, L = 34, B = 20, T = 8;
  if (!pts.length) return <div className="muted">No history yet.</div>;
  const t0 = pts[0].t, t1 = Math.max(pts[pts.length - 1].t, t0 + 1);
  const max = Math.max(1, ...pts.map((p) => p.v));
  const x = (t: number) => L + ((W - L - 8) * (t - t0)) / (t1 - t0);
  const y = (v: number) => H - B - ((H - B - T) * v) / max;
  let d = `M${x(pts[0].t)},${y(0)}`;
  let prev = 0;
  pts.forEach((p) => { d += ` L${x(p.t)},${y(prev)} L${x(p.t)},${y(p.v)}`; prev = p.v; });
  d += ` L${W - 8},${y(prev)}`;
  return (
    <svg className="sch-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={unit}>
      <line x1={L} x2={W} y1={H - B} y2={H - B} stroke="var(--line2)" />
      <text x={2} y={T + 8}>{max}</text><text x={2} y={H - B}>0</text>
      <path d={d} fill="none" stroke={color} strokeWidth={2} />
      {pts.map((p, i) => <circle key={i} cx={x(p.t)} cy={y(p.v)} r={3} fill={color}><title>{new Date(p.t).toISOString().slice(0, 10)}: {p.v} {unit}</title></circle>)}
      <text x={L} y={H - 6}>{new Date(t0).toISOString().slice(0, 10)}</text>
      <text x={W - 8} y={H - 6} textAnchor="end">{new Date(t1).toISOString().slice(0, 10)}</text>
    </svg>
  );
}

export function Dot({ color }: { color: string }) { return <i className="sch-dot" style={{ background: color }} />; }
