import { useMemo } from 'react';

type Row = Record<string, unknown>;
const cell = (v: unknown) => (v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v));
const isRows = (v: unknown): v is Row[] => Array.isArray(v) && v.length > 0 && typeof v[0] === 'object' && v[0] !== null;

function Bubbles({ persons }: { persons: Row[] }) {
  const W = 900, H = 420, m = { l: 54, r: 20, t: 30, b: 40 };
  const g = useMemo(() => {
    const xs = persons.map((p, i) => Number(p.first_year ?? i)), ys = persons.map((p) => Number(p.events || 0)), ts = persons.map((p) => Number(p.texts || 1));
    const x0 = Math.min(...xs), x1 = Math.max(...xs, x0 + 1), y1 = Math.max(...ys, 1), t1 = Math.max(...ts, 1);
    return persons.map((p, i) => ({
      name: String(p.name), events: ys[i], texts: ts[i],
      cx: m.l + ((xs[i] - x0) / (x1 - x0)) * (W - m.l - m.r), cy: H - m.b - (ys[i] / y1) * (H - m.t - m.b), r: 5 + 20 * Math.sqrt(ts[i] / t1),
    }));
  }, [persons]);
  return (
    <svg className="collab-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Bubble chart: first year cited against citation events; bubble area is the number of texts">
      <line x1={m.l} y1={H - m.b} x2={W - m.r} y2={H - m.b} stroke="#456" /><line x1={m.l} y1={m.t} x2={m.l} y2={H - m.b} stroke="#456" />
      <text x={W / 2} y={H - 8} fill="#9ab" textAnchor="middle">first year cited</text>
      <text x={14} y={H / 2} fill="#9ab" textAnchor="middle" transform={`rotate(-90 14 ${H / 2})`}>citation events</text>
      {g.map((b, i) => (
        <g key={i}>
          <title>{`${b.name}: ${b.events} events in ${b.texts} texts`}</title>
          <circle cx={b.cx} cy={b.cy} r={b.r} fill="#6ea8fe" fillOpacity={0.45} stroke="#6ea8fe" />
          {i < 14 && <text x={b.cx + b.r + 3} y={b.cy + 4} fill="#dde" fontSize={11}>{b.name}</text>}
        </g>
      ))}
    </svg>
  );
}

function Table({ rows, title }: { rows: Row[]; title: string }) {
  const cols: string[] = [];
  rows.forEach((r) => Object.keys(r).forEach((k) => { if (!cols.includes(k) && typeof r[k] !== 'object') cols.push(k); }));
  return (
    <div className="panel">
      <h3>{title} <span className="muted">({rows.length} rows)</span></h3>
      <div style={{ overflow: 'auto', maxHeight: 460 }}>
        <table className="table"><thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c}>{cell(r[c])}</td>)}</tr>)}</tbody></table>
      </div>
    </div>
  );
}

/** Read-only rendering of whatever JSON was shared: persons become a bubble chart, arrays of objects become tables. */
export default function SnapshotView({ snapshot }: { snapshot: unknown }) {
  const obj = snapshot && typeof snapshot === 'object' && !Array.isArray(snapshot) ? (snapshot as Row) : null;
  const persons = obj && isRows(obj.persons) ? obj.persons : null;
  const tables: [string, Row[]][] = obj ? Object.entries(obj).filter(([k, v]) => k !== 'persons' && isRows(v)) as [string, Row[]][] : isRows(snapshot) ? [['rows', snapshot]] : [];
  const flat = obj ? Object.entries(obj).filter(([, v]) => v == null || typeof v !== 'object') : [];
  if (!persons && !tables.length && !flat.length) return <pre className="panel">{JSON.stringify(snapshot, null, 2)}</pre>;
  return (
    <div>
      {flat.length > 0 && <div className="panel slim">{flat.map(([k, v]) => <div key={k}><span className="muted">{k}:</span> {cell(v)}</div>)}</div>}
      {persons && <><Bubbles persons={persons} /><Table rows={persons} title="People" /></>}
      {tables.map(([k, rows]) => <Table key={k} rows={rows} title={k} />)}
    </div>
  );
}
