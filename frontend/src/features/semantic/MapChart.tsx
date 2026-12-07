import { useState } from 'react';
import { colorOf } from './api';
import type { MapPoint } from './types';

/** 2-D map of works or passages (principal components of their vectors), coloured by thinker or cluster. */
export default function MapChart({ points, colorBy, thinkerIndex, active, onPick }: {
  points: MapPoint[]; colorBy: 'cluster' | 'thinker'; thinkerIndex: Record<number, number>; active: number | null; onPick: (cluster: number) => void;
}) {
  const [hover, setHover] = useState<MapPoint | null>(null);
  const W = 560, H = 420, pad = 24;
  const sx = (x: number) => pad + ((x + 1) / 2) * (W - 2 * pad);
  const sy = (y: number) => H - pad - ((y + 1) / 2) * (H - 2 * pad);
  const r = points.length > 400 ? 3 : points.length > 100 ? 4 : 6;
  return (
    <div style={{ position: 'relative' }}>
      <svg className="sem-map" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Two-dimensional map of similarity">
        <line x1={pad} x2={W - pad} y1={H / 2} y2={H / 2} stroke="var(--line)" /><line y1={pad} y2={H - pad} x1={W / 2} x2={W / 2} stroke="var(--line)" />
        {points.map((p) => (
          <circle key={p.id} cx={sx(p.x)} cy={sy(p.y)} r={hover?.id === p.id ? r + 2 : r}
            fill={colorOf(colorBy === 'cluster' ? p.cluster : thinkerIndex[p.thinker_id] ?? 0)}
            opacity={active == null || active === p.cluster ? 0.9 : 0.25} stroke="var(--bg)" strokeWidth={1}
            onMouseEnter={() => setHover(p)} onMouseLeave={() => setHover(null)} onClick={() => onPick(p.cluster)} />
        ))}
        <text x={W - pad} y={H - 6} textAnchor="end" fontSize="10" fill="var(--muted)">principal component 1 →</text>
        <text x={8} y={pad} fontSize="10" fill="var(--muted)">↑ component 2</text>
      </svg>
      {hover && <div className="muted small" style={{ position: 'absolute', left: 10, top: 8, background: 'var(--bg)', padding: '2px 6px', borderRadius: 4 }}>
        {hover.label}{hover.year ? ` (${hover.year})` : ''}{hover.page ? `, p. ${hover.page}` : ''}
      </div>}
    </div>
  );
}
